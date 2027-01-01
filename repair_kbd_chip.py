"""Clears the one flipped bit at 0x9611 by rewriting its 1 KiB block (0x9400-0x97FF).

  python repair_kbd_chip.py test    simulated chip only, no hardware
  python repair_kbd_chip.py write   the real repair

Blocks outside 0x2000-0x1DFFF (bootloader, upgrade mode) are refused in code.
"""
import ctypes as C, hashlib, sys, time
import importlib.util, pathlib
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rk", HERE / "read_kbd_chip.py")
rk = importlib.util.module_from_spec(spec); spec.loader.exec_module(rk)

DUMP_SHA = "5c347fbe1146c8c74e5e602fdf1fa2472f546ef8724561b8a27121b47c62f5aa"
SECTOR, BASE, ADDR, BIT, HALF = 0x400, 0x9400, 0x9611, 0x20, 0x20000

class Lost(Exception): pass

class RealChip:
    def __init__(self): self.h = None; self.reopen(5)
    def reopen(self, wait=90):
        if self.h: rk.k.CloseHandle(self.h); self.h = None
        end = time.time() + wait
        while time.time() < end:
            ok = [d for d in rk.find() if d[6] >= 62]
            if len(ok) == 1:
                self.flen = ok[0][6]; self.h = rk.open_path(ok[0][0], 0xC0000000)
                if self.h: return
            time.sleep(0.5)
        sys.exit("controller in upgrade mode not found")
    def send(self, p):
        b = C.create_string_buffer(b"\0" + bytes(p), self.flen)
        if not rk.hid.HidD_SetFeature(self.h, b, self.flen): raise Lost("send")
    def get(self):
        b = C.create_string_buffer(self.flen)
        if not rk.hid.HidD_GetFeature(self.h, b, self.flen): raise Lost("get")
        return b.raw[1:]
    def sleep(self, s): time.sleep(s)

def a3(a): return [a & 255, a >> 8 & 255, a >> 16 & 255]

def read(c, lo, n):
    out = b""
    while len(out) < n:
        a = lo + len(out); want = bytes([0xD1] + a3(a))
        for _ in range(4):
            try:
                c.send(list(want) + [56]); c.sleep(0.004); r = c.get()
                if r[:4] == want: out += r[5:61]; break
            except Lost: pass
            c.sleep(0.05)
        else: raise Lost(f"read {a:#x}")
    return out[:n]

def guard(s):
    if s % SECTOR or not 0x2000 <= s < 0x1E000: raise SystemExit(f"refusing block {s:#x}")

def stage(c, data):
    """fills the chip's RAM buffer and compares the chip's own sum of it; flash is not touched"""
    for off in range(0, SECTOR, 57):
        part = data[off:off + 57]
        c.send([0xC1, off & 255, off >> 8, len(part)] + list(part)); c.sleep(0.005)
    c.send([0xD0]); c.sleep(0.01); r = c.get()
    return (r[1] | r[2] << 8) == sum(data) & 0xFFFF

def write_sector(c, s, data):
    guard(s)
    for attempt in range(1, 7):
        try:
            cur = read(c, s, SECTOR)
            if cur == data: return True
            if not stage(c, data): print("  staging sum wrong, flash not touched, try", attempt); continue
            if cur != b"\xff" * SECTOR:  # an already blank block must not be erased: that could wipe its neighbours again
                c.send([0xC2] + a3(s) + [1, 0]); c.sleep(0.05)
            for _ in range(40):
                if read(c, s, SECTOR) == b"\xff" * SECTOR: break
                c.sleep(0.04)
            else: print("  erase not confirmed, try", attempt); continue
            if not stage(c, data): print("  staging sum wrong after erase, try", attempt); continue
            c.send([0xC3] + a3(s) + [0, 4]); c.sleep(0.005)
            c.send([0xC0]); c.sleep(0.06); c.get()
            if read(c, s, SECTOR) == data: return True
            print("  read-back differs, try", attempt)
        except Lost as e:
            print("  controller dropped off:", e, "- reconnecting"); c.reopen()
    return False

def repair(c, old, new, log=print):
    log("1. comparing the block on the chip with the backup")
    for _ in range(3):
        try:
            cur = read(c, BASE, SECTOR); head = read(c, 0, 0x2400); break
        except Lost: c.reopen()
    else: return "stopped: cannot read; nothing written"
    if cur == new[BASE:BASE + SECTOR]: log("   block is already correct")
    elif cur != old[BASE:BASE + SECTOR] or head != old[:0x2400]: return "stopped: chip differs from backup; nothing written"
    log("2. test run in the chip's RAM (flash untouched)")
    try: ok = stage(c, new[BASE:BASE + SECTOR])
    except Lost: ok = False
    if not ok: return "stopped: RAM test failed; nothing written"
    log("3. rewriting block 0x9400")
    if not write_sector(c, BASE, new[BASE:BASE + SECTOR]): return "FAILED: block not written; controller should stay in upgrade mode"
    log("4. checking the whole chip")
    bad = None
    for _ in range(4):
        try: img = b"".join(read(c, a, 0x1000) for a in range(0, HALF, 0x1000)); break
        except Lost: c.reopen()
    else: return "written, but full check could not finish"
    bad = [s for s in range(0, HALF, SECTOR) if img[s:s + SECTOR] != new[s:s + SECTOR]]
    for s in bad:
        log(f"   block {s:#x} differs, restoring"); 
        if not 0x2000 <= s < 0x1E000 or not write_sector(c, s, new[s:s + SECTOR]): return f"FAILED at block {s:#x}: do not power off"
    return "OK"

class Sim:
    def __init__(s, img, erase=SECTOR, drop=(), badsum=False):
        s.m = bytearray(img); s.b = bytearray(SECTOR); s.n = 0; s.erase = erase; s.drop = set(drop); s.badsum = badsum; s.r = b""; s.at = None; s.writes = 0
    def sleep(s, _): pass
    def reopen(s, wait=0): s.b = bytearray(SECTOR); s.at = None
    def send(s, p):
        s.n += 1
        if s.n in s.drop: raise Lost("sim")
        p = bytes(p); op = p[0]; a = int.from_bytes(p[1:4], "little")
        if op == 0xD1: s.r = p[:5] + bytes(s.m[(a + i) % HALF] for i in range(56)) + b"\0\0"
        elif op == 0xC1: o = p[1] | p[2] << 8; s.b[o:o + p[3]] = p[4:4 + p[3]]
        elif op == 0xD0: v = (sum(s.b) + s.badsum) & 0xFFFF; s.r = bytes([0xD0, v & 255, v >> 8]) + bytes(60)
        elif op == 0xC2: e = a // s.erase * s.erase; s.m[e:e + s.erase] = b"\xff" * s.erase; s.writes += 1
        elif op == 0xC3: s.at = a
        elif op == 0xC0:
            if s.at is not None:
                for i in range(SECTOR): s.m[s.at + i] &= s.b[i]
            s.r = bytes(63)
        else: raise AssertionError(hex(op))
    def get(s): return s.r

def images():
    old = (HERE / "kbd-dump-pass1.bin").read_bytes()
    if hashlib.sha256(old).hexdigest() != DUMP_SHA: sys.exit("backup file changed; stopping")
    old = old[:HALF]; new = bytearray(old); new[ADDR] &= ~BIT; new = bytes(new)
    if (sum(new[0x2002:0x1E000]) + 0x1FE + int.from_bytes(new[0x2000:0x2002], "big")) & 0xFFFF: sys.exit("checksum wrong")
    if [i for i in range(HALF) if old[i] != new[i]] != [ADDR]: sys.exit("unexpected change")
    return old, new

def test(old, new):
    q = lambda *_: None
    def check(name, ok): print("PASS" if ok else "FAIL", name); return ok
    res = []
    s = Sim(old); res.append(check("normal repair", repair(s, old, new, q) == "OK" and s.m == new and s.writes == 1)); total = s.n
    s = Sim(old, erase=0x1000); res.append(check("chip erases 4 KiB at once: neighbours restored", repair(s, old, new, q) == "OK" and s.m == new))
    s = Sim(old, erase=0x8000); res.append(check("chip erases 32 KiB at once: neighbours restored", repair(s, old, new, q) == "OK" and s.m == new))
    s = Sim(old, badsum=True); res.append(check("bad staging sum: nothing written", "nothing written" in repair(s, old, new, q) and s.m == old and not s.writes))
    w = bytearray(old); w[0x9500] ^= 1; s = Sim(w); res.append(check("chip differs from backup: nothing written", "nothing written" in repair(s, old, new, q) and s.m == w and not s.writes))
    import io, contextlib
    lo = total - 2400; okc = n = 0
    with contextlib.redirect_stdout(io.StringIO()):
        for k in range(165, 330, 1):
            s = Sim(old, drop=range(k, k + 5)); r = repair(s, old, new, q); n += 1
            okc += (r == "OK" and s.m == new) or ("nothing written" in r and s.m == old)
    res.append(check(f"connection lost at each of {n} points around the write", okc == n))
    for b in (0, 0x1C00, 0x1E000, 0x9401):
        try: guard(b); res.append(check(f"guard {b:#x}", False))
        except SystemExit: res.append(check(f"guard refuses {b:#x}", True))
    return all(res)

if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) == 2 else ""
    if m not in ("test", "write"): sys.exit(__doc__)
    old, new = images()
    if m == "test": sys.exit(0 if test(old, new) else 1)
    r = repair(RealChip(), old, new); print("RESULT:", r); sys.exit(0 if r == "OK" else 1)
