"""Read-only dumper for an ITE controller in Upgrade Mode (048D:89DB).

  python read_kbd_chip.py info    ask Windows about the interface; sends nothing to the chip
  python read_kbd_chip.py dump    read the 256 KiB flash twice and save it

The only command this file can send is 0xD1 (read). It contains no erase,
stage, program or reset command.
"""
import ctypes as C, hashlib, sys, time
from ctypes import wintypes as W

VID, PID = 0x048D, 0x89DB
SIZE, BLOCK = 0x40000, 56
hid = C.WinDLL("hid"); sa = C.WinDLL("setupapi", use_last_error=True)
k = C.WinDLL("kernel32", use_last_error=True)
BAD = C.c_void_p(-1).value

class GUID(C.Structure):
    _fields_ = [("a", C.c_ulong), ("b", C.c_ushort), ("c", C.c_ushort), ("d", C.c_ubyte * 8)]
class IFD(C.Structure):
    _fields_ = [("cb", W.DWORD), ("g", GUID), ("f", W.DWORD), ("r", C.c_void_p)]
class ATTR(C.Structure):
    _fields_ = [("cb", C.c_ulong), ("vid", C.c_ushort), ("pid", C.c_ushort), ("ver", C.c_ushort)]
class CAPS(C.Structure):
    _fields_ = [("usage", C.c_ushort), ("page", C.c_ushort), ("inp", C.c_ushort),
                ("out", C.c_ushort), ("feat", C.c_ushort), ("rest", C.c_ushort * 27)]

k.CreateFileW.restype = C.c_void_p
k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
k.CloseHandle.argtypes = [C.c_void_p]
sa.SetupDiGetClassDevsW.restype = C.c_void_p
sa.SetupDiGetClassDevsW.argtypes = [C.c_void_p, W.LPCWSTR, C.c_void_p, W.DWORD]
sa.SetupDiEnumDeviceInterfaces.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p]
sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p]
sa.SetupDiDestroyDeviceInfoList.argtypes = [C.c_void_p]
hid.HidD_GetAttributes.argtypes = [C.c_void_p, C.c_void_p]
hid.HidD_GetPreparsedData.argtypes = [C.c_void_p, C.c_void_p]
hid.HidD_FreePreparsedData.argtypes = [C.c_void_p]
hid.HidP_GetCaps.argtypes = [C.c_void_p, C.c_void_p]
for f in (hid.HidD_SetFeature, hid.HidD_GetFeature):
    f.argtypes = [C.c_void_p, C.c_void_p, C.c_ulong]; f.restype = C.c_ubyte
hid.HidD_GetAttributes.restype = hid.HidD_GetPreparsedData.restype = C.c_ubyte

def open_path(path, access):
    h = k.CreateFileW(path, access, 3, None, 3, 0, None)
    return None if h in (None, BAD) else h

def find():
    g = GUID(); hid.HidD_GetHidGuid(C.byref(g))
    s = sa.SetupDiGetClassDevsW(C.byref(g), None, None, 0x12)
    found, i = [], 0
    while True:
        d = IFD(); d.cb = C.sizeof(IFD)
        if not sa.SetupDiEnumDeviceInterfaces(s, None, C.byref(g), i, C.byref(d)):
            break
        i += 1
        need = W.DWORD()
        sa.SetupDiGetDeviceInterfaceDetailW(s, C.byref(d), None, 0, C.byref(need), None)
        if not need.value:
            continue
        b = C.create_string_buffer(need.value + 2)
        C.cast(b, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
        if not sa.SetupDiGetDeviceInterfaceDetailW(s, C.byref(d), b, need, None, None):
            continue
        path = C.wstring_at(C.addressof(b) + 4)
        h = open_path(path, 0)
        if not h:
            continue
        a = ATTR(); a.cb = C.sizeof(ATTR)
        if hid.HidD_GetAttributes(h, C.byref(a)) and (a.vid, a.pid) == (VID, PID):
            pp, c = C.c_void_p(), CAPS()
            if hid.HidD_GetPreparsedData(h, C.byref(pp)):
                hid.HidP_GetCaps(pp, C.byref(c)); hid.HidD_FreePreparsedData(pp)
            found.append((path, a.ver, c.page, c.usage, c.inp, c.out, c.feat))
        k.CloseHandle(h)
    sa.SetupDiDestroyDeviceInfoList(s)
    return found

def read_block(h, flen, addr):
    want = bytes([0xD1, addr & 255, addr >> 8 & 255, addr >> 16 & 255])
    for _ in range(3):
        req = C.create_string_buffer(b"\0" + want + bytes([BLOCK]), flen)
        if hid.HidD_SetFeature(h, req, flen):
            time.sleep(0.004)
            r = C.create_string_buffer(flen)
            if hid.HidD_GetFeature(h, r, flen) and r.raw[1:5] == want:
                return r.raw[6:6 + BLOCK]
        time.sleep(0.05)
    sys.exit(f"read failed or unexpected reply at {addr:#x}; stopping")

def dump(path, flen):
    h = open_path(path, 0xC0000000)
    if not h:
        sys.exit(f"cannot open device (error {C.get_last_error()})")
    try:
        passes = []
        for n in (1, 2):
            img = b"".join(read_block(h, flen, a) for a in range(0, SIZE, BLOCK))[:SIZE]
            passes.append(img)
            name = f"kbd-dump-pass{n}.bin"
            with open(name, "xb") as f:
                f.write(img)
            print(name, hashlib.sha256(img).hexdigest())
        print("passes match" if passes[0] == passes[1] else "PASSES DIFFER")
    finally:
        k.CloseHandle(h)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) == 2 else ""
    if mode not in ("info", "dump"):
        sys.exit(__doc__)
    devs = find()
    for d in devs:
        print("rev %04x usage %04x:%04x in/out/feature report bytes %d/%d/%d" % d[1:])
    if not devs:
        sys.exit("048D:89DB not found")
    if mode == "dump":
        ok = [d for d in devs if d[6] >= BLOCK + 6]
        if len(ok) != 1:
            sys.exit("no single interface with large enough feature reports; nothing sent")
        dump(ok[0][0], ok[0][6])
