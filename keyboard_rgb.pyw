"""Reactive 4-zone lighting for the Legion Slim 5 16IRH8 (048D:C984).

Double-click to open the window. Key presses are turned into a zone number (0-3) at once;
which key it was is never stored, logged or sent anywhere.
  python keyboard_rgb.pyw tray   start hidden in the system tray (used at sign-in)
  python keyboard_rgb.pyw test   logic checks, no hardware
  python keyboard_rgb.pyw demo   8 second light show on the real keyboard
"""
import colorsys, ctypes as C, json, math, pathlib, queue, sys, threading, time
from ctypes import wintypes as W
import importlib.util

HERE = pathlib.Path(__file__).resolve().parent
_s = importlib.util.spec_from_file_location("rk", HERE / "read_kbd_chip.py")
rk = importlib.util.module_from_spec(_s); _s.loader.exec_module(rk)
rk.PID = 0xC984
CONFIG = HERE / "keyboard_rgb.json"
DEFAULT = {"mode": "Reactive", "base": ["#180030"] * 4, "flash": "#00ffff", "fade": 0.5, "speed": 1.0, "bright": 2}
MODES = {  # name: what it does
    "Static": "Your four zone colours",
    "Reactive": "The zone you press flashes",
    "Ripple": "Flashes spread out from the key",
    "Heat": "Zones glow hotter the faster you type",
    "Rainbow wave": "A rainbow rolls across",
    "Colour cycle": "All zones drift through every colour",
    "Breathing": "Your zone colours fade in and out",
    "Aurora": "Slow greens, blues and purples",
    "Fire": "Flickering embers",
    "Ocean": "Rolling blue waves",
    "Scanner": "The flash colour sweeps side to side",
    "Rainbow ripple": "Ripples in a new colour each time",
}
ANIMATED = set(MODES) - {"Static", "Reactive", "Ripple", "Heat", "Rainbow ripple"}
LOOKS = {  # one-click settings
    "Cyberpunk": ("Ripple", ["#180030"] * 4, "#00ffff", 0.6, 1.0),
    "Lava": ("Reactive", ["#200000"] * 4, "#ff5000", 1.0, 1.0),
    "Stealth": ("Reactive", ["#000000"] * 4, "#ffffff", 0.35, 1.0),
    "Vaporwave": ("Breathing", ["#ff2090", "#c030ff", "#5050ff", "#00d0ff"], "#ffffff", 0.5, 0.7),
    "Matrix": ("Ripple", ["#001800"] * 4, "#00ff30", 0.8, 1.0),
    "Knight Rider": ("Scanner", ["#100000"] * 4, "#ff0000", 0.5, 1.0),
    "Party": ("Rainbow ripple", ["#000000"] * 4, "#ffffff", 0.9, 1.0),
    "Northern lights": ("Aurora", ["#001010"] * 4, "#00ffa0", 0.5, 0.8),
}

# ---- which zone a key is in: approximate x position in key widths, 19 across, 4 zones
WIDTH = 19.0
ROWS = [(0x29, 0.5), (0x0F, 0.75), (0x3A, 0.9), (0x2A, 1.1), (0x1D, 0.6), (0x38, 3.2), (0x39, 6.5), (0x01, 0.5)]
ROWS += [(0x02 + i, 1.5 + i) for i in range(12)] + [(0x0E, 14.0)]
ROWS += [(0x10 + i, 2.0 + i) for i in range(12)] + [(0x2B, 14.2)]
ROWS += [(0x1E + i, 2.25 + i) for i in range(11)] + [(0x1C, 14.0)]
ROWS += [(0x2C + i, 2.75 + i) for i in range(10)] + [(0x36, 13.8), (0x56, 1.9)]
ROWS += [(0x3B + i, 1.5 + i) for i in range(10)] + [(0x57, 11.5), (0x58, 12.5)]
ROWS += [(0x45, 15.6), (0x37, 17.5), (0x4A, 18.5)]
ROWS += [(s, 15.6 + i % 3) for i, s in enumerate((0x47, 0x48, 0x49, 0x4B, 0x4C, 0x4D, 0x4F, 0x50, 0x51, 0x52, 0x52, 0x53))] + [(0x4E, 18.5)]
EXT = {0x5B: 2.0, 0x38: 9.8, 0x1D: 11.0, 0x5D: 10.8, 0x4B: 13.0, 0x48: 14.0, 0x50: 14.0, 0x4D: 15.0,
       0x52: 14.5, 0x53: 15.0, 0x47: 16.0, 0x4F: 17.0, 0x49: 17.8, 0x51: 18.5, 0x35: 16.6, 0x1C: 18.5, 0x37: 13.5}
ZONE = {(s, 0): min(3, int(x / WIDTH * 4)) for s, x in ROWS}
ZONE.update({(s, 1): min(3, int(x / WIDTH * 4)) for s, x in EXT.items()})

def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))

def packet(colors, bright):
    return bytes([0xCC, 0x16, 0x01, 1, bright]) + bytes(v for c in colors for v in c) + bytes(16)

def mix(a, b, g):
    g = max(0.0, min(1.0, g)); return tuple(round(x + (y - x) * g) for x, y in zip(a, b))

def hue(h, v=1.0): return tuple(round(255 * c) for c in colorsys.hsv_to_rgb(h % 1, 1, v))

def animated(cfg, t):
    """colours of the styles that move by themselves"""
    m, base, out = cfg["mode"], [rgb(c) for c in cfg["base"]], []
    sin = lambda x: 0.5 + 0.5 * math.sin(x)
    for z in range(4):
        if m == "Rainbow wave": c = hue(t * 0.15 - z * 0.14)
        elif m == "Colour cycle": c = hue(t * 0.06)
        elif m == "Breathing": top = max(base[z]) or 1; c = mix((0, 0, 0), [v * 255 / top for v in base[z]], 0.04 + 0.96 * sin(t * 1.6) ** 1.6)
        elif m == "Aurora": c = hue(0.38 + 0.40 * sin(t * 0.35 + z * 0.9), 0.25 + 0.75 * sin(t * 0.5 - z * 1.3))
        elif m == "Fire":
            g = 0.5 * sin(t * 5.1 + z * 2.3) + 0.3 * sin(t * 8.3 + z * 4.1) + 0.2 * sin(t * 2.7 + z)
            c = mix((70, 4, 0), (255, 95, 0), g)
        elif m == "Ocean": c = mix((0, 8, 50), (0, 190, 255), sin(t * 1.3 - z * 1.1) ** 2)
        else:  # Scanner
            pos = 1.5 - 1.5 * math.cos(t * 2.2); c = mix(base[z], rgb(cfg["flash"]), 1 - abs(pos - z) / 1.2)
        out.append(c)
    return out

def frame(cfg, hits, now, heat=(0, 0, 0, 0)):
    """the four zone colours at one moment; hits = [(zone, time)]"""
    base, flash, fade = [rgb(c) for c in cfg["base"]], rgb(cfg["flash"]), max(0.1, cfg["fade"])
    if cfg["mode"] in ANIMATED: return animated(cfg, now * cfg["speed"])
    if cfg["mode"] == "Heat":
        return [mix(base[z], (0, 60, 255), h / 0.3) if h < 0.3 else mix((0, 60, 255), (255, 120, 0), (h - 0.3) / 0.4) if h < 0.7
                else mix((255, 120, 0), (255, 0, 0), (h - 0.7) / 0.3) for z, h in enumerate(heat)]
    out = []
    for z in range(4):
        g, newest = 0.0, None
        for hz, t in hits:
            age = now - t
            if cfg["mode"] == "Reactive" and hz == z: g = max(g, 1 - age / fade)
            if cfg["mode"] in ("Ripple", "Rainbow ripple"):
                d = abs(hz - z); a = age - d * 0.09
                v = (1 - a / fade) * 0.75 ** d
                if a >= 0 and v > g: g, newest = v, t
        g = max(0.0, min(1.0, g)) ** 1.5
        out.append(mix(base[z], hue(newest * 0.37) if newest and cfg["mode"] == "Rainbow ripple" else flash, g))
    return out

class Light:
    def __init__(s): s.h = None
    def send(s, data):
        if s.h is None:
            p = [d for d in rk.find() if d[2:4] == (0xFF89, 0xCC) and d[6] == 33]
            if p: s.h = rk.open_path(p[0][0], 0xC0000000)
            if not s.h: s.h = None; return False
        if rk.hid.HidD_SetFeature(s.h, C.create_string_buffer(data, 33), 33): return True
        rk.k.CloseHandle(s.h); s.h = None
        return False

class Engine:
    def __init__(s, cfg):
        s.cfg, s.hits, s.lock, s.wake, s.run = cfg, [], threading.Lock(), threading.Event(), True
        s.light, s.ok, s.heat, s.beat = Light(), None, [0.0] * 4, time.monotonic()
        s.thread = threading.Thread(target=s.loop, daemon=True); s.thread.start()
    def hit(s, zone):
        with s.lock:
            s.hits = [h for h in s.hits if h[0] != zone] + [(zone, time.monotonic())]
            s.heat[zone] = min(1.0, s.heat[zone] + 0.09)
        s.wake.set()
    def loop(s):
        last = None
        while s.run:
            now = time.monotonic()
            with s.lock:
                s.hits = [h for h in s.hits if now - h[1] < s.cfg["fade"] + 0.4]; hits = list(s.hits)
                cool = (now - s.beat) * 0.16; s.beat = now; s.heat = [max(0.0, h - cool) for h in s.heat]; heat = list(s.heat)
            mode = s.cfg["mode"]
            p = packet(frame(s.cfg, hits, now, heat), s.cfg["bright"])
            if p != last: s.ok = s.light.send(p); last = p if s.ok else None
            if s.ok and (mode in ANIMATED or (mode == "Heat" and any(heat)) or (mode != "Static" and hits)): time.sleep(0.035)
            else: s.wake.wait(0.25 if s.ok else 2); s.wake.clear()
    def stop(s):
        s.run = False; s.wake.set(); s.thread.join(3)
        s.light.send(packet([rgb(c) for c in s.cfg["base"]], s.cfg["bright"]))

# ---- key presses through Raw Input: Windows sends a copy, so typing is never delayed or blocked
class RID(C.Structure): _fields_ = [("page", C.c_ushort), ("usage", C.c_ushort), ("flags", W.DWORD), ("hwnd", W.HWND)]
class RAWKB(C.Structure):
    _fields_ = [("type", W.DWORD), ("size", W.DWORD), ("dev", C.c_void_p), ("wp", C.c_void_p),
                ("make", C.c_ushort), ("flags", C.c_ushort), ("res", C.c_ushort), ("vk", C.c_ushort), ("msg", C.c_uint), ("extra", C.c_ulong)]
WNDPROC = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, C.c_uint, C.c_size_t, C.c_ssize_t)
class WNDCLASS(C.Structure):
    _fields_ = [("style", C.c_uint), ("proc", WNDPROC), ("a", C.c_int), ("b", C.c_int), ("inst", W.HINSTANCE), ("icon", C.c_void_p),
                ("cur", C.c_void_p), ("bg", C.c_void_p), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]

class NID(C.Structure):
    _fields_ = [("size", W.DWORD), ("hwnd", W.HWND), ("id", C.c_uint), ("flags", C.c_uint), ("msg", C.c_uint), ("icon", C.c_void_p), ("tip", C.c_wchar * 128),
                ("state", W.DWORD), ("mask", W.DWORD), ("info", C.c_wchar * 256), ("ver", C.c_uint), ("title", C.c_wchar * 64), ("iflags", W.DWORD), ("guid", C.c_byte * 16), ("balloon", C.c_void_p)]
CLASS, TRAY, SHOW, QUIT = "LegionKeyboardRgb", 0x8001, 0x8002, 0x8003

def listen(on_zone, ready=None, on_ui=None):
    """key presses, plus the tray icon when on_ui("show" or "quit") is given"""
    u = C.WinDLL("user32", use_last_error=True)
    u.DefWindowProcW.argtypes = [W.HWND, C.c_uint, C.c_size_t, C.c_ssize_t]; u.DefWindowProcW.restype = C.c_ssize_t
    u.CreateWindowExW.restype = W.HWND
    u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [W.HWND, C.c_void_p, W.HINSTANCE, C.c_void_p]
    u.GetRawInputData.argtypes = [C.c_void_p, C.c_uint, C.c_void_p, C.c_void_p, C.c_uint]
    sh = C.WinDLL("shell32"); sh.Shell_NotifyIconW.argtypes = [W.DWORD, C.c_void_p]
    u.LoadIconW.restype = C.c_void_p; u.LoadIconW.argtypes = [C.c_void_p, C.c_void_p]
    u.CreatePopupMenu.restype = C.c_void_p; u.AppendMenuW.argtypes = [C.c_void_p, C.c_uint, C.c_size_t, W.LPCWSTR]
    u.TrackPopupMenu.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_int, C.c_int, W.HWND, C.c_void_p]; u.DestroyMenu.argtypes = [C.c_void_p]
    taskbar = u.RegisterWindowMessageW("TaskbarCreated"); nid = NID(); tray_ok = [False]
    def tray(op): tray_ok[0] = bool(sh.Shell_NotifyIconW(op, C.byref(nid)))
    down = set()
    def proc(h, m, wp, lp):
        if on_ui:
            if m == SHOW: on_ui("show"); return 0
            if m == QUIT: tray(2); on_ui("quit"); u.PostQuitMessage(0); return 0
            if m == taskbar or (m == 0x113 and not tray_ok[0]): tray(0)
            if m == TRAY and lp == 0x202: on_ui("show")
            if m == TRAY and lp == 0x205:
                pt = W.POINT(); u.GetCursorPos(C.byref(pt)); menu = u.CreatePopupMenu()
                u.AppendMenuW(menu, 0, 1, "Open"); u.AppendMenuW(menu, 0, 2, "Quit"); u.SetForegroundWindow(h)
                pick = u.TrackPopupMenu(menu, 0x180, pt.x, pt.y, 0, h, None); u.DestroyMenu(menu)
                if pick: u.PostMessageW(h, SHOW if pick == 1 else QUIT, 0, 0)
        if m == 0xFF:
            r, n = RAWKB(), C.c_uint(C.sizeof(RAWKB))
            if u.GetRawInputData(lp, 0x10000003, C.byref(r), C.byref(n), 24) not in (0, 0xFFFFFFFF) and r.type == 1:
                key = (r.make, 1 if r.flags & 2 else 0)
                if r.flags & 1: down.discard(key)
                elif key in ZONE and key not in down: down.add(key); on_zone(ZONE[key])
        return u.DefWindowProcW(h, m, wp, lp)
    cb = WNDPROC(proc); wc = WNDCLASS(); wc.proc = cb; wc.name = CLASS; u.RegisterClassW(C.byref(wc))
    hwnd = u.CreateWindowExW(0, CLASS, None, 0, 0, 0, 0, 0, None, None, None, None)
    rid = RID(1, 6, 0x100, hwnd)
    ok = bool(hwnd) and bool(u.RegisterRawInputDevices(C.byref(rid), 1, C.sizeof(RID)))
    if on_ui:
        nid.size, nid.hwnd, nid.id, nid.flags, nid.msg, nid.tip = C.sizeof(NID), hwnd, 1, 7, TRAY, "Keyboard RGB"
        nid.icon = u.LoadIconW(None, 32512); tray(0)
        u.SetTimer.argtypes = [W.HWND, C.c_size_t, C.c_uint, C.c_void_p]; u.SetTimer(hwnd, 1, 3000, None)  # retries if the taskbar was not ready at sign-in
    if ready: ready(ok and (tray_ok[0] or not on_ui))
    msg = W.MSG()
    while u.GetMessageW(C.byref(msg), None, 0, 0) > 0: u.DispatchMessageW(C.byref(msg))

def load():
    cfg = json.loads(json.dumps(DEFAULT))
    try:
        j = dict(cfg, **json.loads(CONFIG.read_text()))
        good = lambda c: isinstance(c, str) and len(c) == 7 and c[0] == "#" and int(c[1:], 16) >= 0
        if j["mode"] in MODES and len(j["base"]) == 4 and all(map(good, j["base"] + [j["flash"]])) and j["bright"] in (1, 2) and 0.1 <= j["fade"] <= 2 and 0.2 <= j["speed"] <= 3: cfg = j
    except (OSError, ValueError, KeyError, TypeError): pass
    return cfg

def already_running():
    """a second start only brings the first one's window up"""
    u = C.WinDLL("user32"); u.FindWindowW.restype = W.HWND; u.PostMessageW.argtypes = [W.HWND, C.c_uint, C.c_size_t, C.c_ssize_t]
    h = u.FindWindowW(CLASS, None)
    if h: u.AllowSetForegroundWindow(-1); u.PostMessageW(h, SHOW, 0, 0)
    return bool(h)

def gui(hidden=False, ready=None):
    import tkinter as tk
    from tkinter import colorchooser, ttk
    cfg = load(); eng = Engine(cfg); ui = queue.Queue(); threading.Thread(target=listen, args=(eng.hit, ready, ui.put), daemon=True).start()
    root = tk.Tk(); root.title("Keyboard RGB"); root.resizable(False, False)
    f = ttk.Frame(root, padding=16); f.grid()
    def changed(*_):
        CONFIG.write_text(json.dumps(cfg, indent=1)); eng.wake.set()
    paints = []
    def swatch(row, col, get, put, text):
        b = tk.Button(f, text=text, width=9, height=2, relief="flat")
        def paint():
            c = get(); b.config(bg=c, fg="#000" if sum(rgb(c)) > 380 else "#fff")
        def pick():
            c = colorchooser.askcolor(get(), parent=root)[1]
            if c: put(c); paint(); changed()
        b.config(command=pick); paint(); b.grid(row=row, column=col, padx=3, pady=3); paints.append(paint)
    ttk.Label(f, text="Zone colours (left to right)").grid(row=0, column=0, columnspan=4, sticky="w")
    for z in range(4): swatch(1, z, lambda z=z: cfg["base"][z], lambda c, z=z: cfg["base"].__setitem__(z, c), f"Zone {z + 1}")
    ttk.Label(f, text="Key press colour").grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
    swatch(3, 0, lambda: cfg["flash"], lambda c: cfg.__setitem__("flash", c), "Flash")
    mode, look = tk.StringVar(value=cfg["mode"]), tk.StringVar(value="Pick a look...")
    bright, fade, speed = tk.IntVar(value=cfg["bright"]), tk.DoubleVar(value=cfg["fade"]), tk.DoubleVar(value=cfg["speed"])
    about = ttk.Label(f, text=MODES[cfg["mode"]])
    def sync(*_):
        cfg.update(mode=mode.get(), bright=bright.get(), fade=round(fade.get(), 2), speed=round(speed.get(), 2))
        about.config(text=MODES[cfg["mode"]]); changed()
    def use_look(*_):
        m, base, flash, fd, sp = LOOKS[look.get()]
        cfg["base"][:] = base; cfg["flash"] = flash; mode.set(m); fade.set(fd); speed.set(sp); sync()
        for p in paints: p()
    for row, text, var, values, fn in ((4, "Look", look, list(LOOKS), use_look), (5, "Style", mode, list(MODES), sync)):
        ttk.Label(f, text=text).grid(row=row, column=0, sticky="w", pady=(10, 0))
        box = ttk.Combobox(f, textvariable=var, values=values, state="readonly", height=len(values)); box.bind("<<ComboboxSelected>>", fn)
        box.grid(row=row, column=1, columnspan=3, sticky="ew", pady=(10, 0))
    about.grid(row=6, column=1, columnspan=3, sticky="w")
    for row, text, var, lo, hi in ((7, "Fade time", fade, 0.15, 1.5), (8, "Speed", speed, 0.3, 2.0)):
        ttk.Label(f, text=text).grid(row=row, column=0, sticky="w", pady=(8, 0))
        ttk.Scale(f, from_=lo, to=hi, variable=var, command=sync).grid(row=row, column=1, columnspan=3, sticky="ew", pady=(8, 0))
    ttk.Label(f, text="Brightness").grid(row=9, column=0, sticky="w", pady=(8, 0))
    for i, (n, v) in enumerate((("Low", 1), ("High", 2))): ttk.Radiobutton(f, text=n, value=v, variable=bright, command=sync).grid(row=9, column=1 + i, sticky="w", pady=(8, 0))
    st = ttk.Label(f); st.grid(row=10, column=0, columnspan=4, sticky="w", pady=(10, 0))
    def status():
        st.config(text="Running. Closing this window keeps it in the tray." if eng.ok else "Looking for the keyboard lights..."); root.after(1000, status)
    status()
    def poll():
        while not ui.empty():
            if ui.get() == "quit": eng.stop(); root.quit(); return
            root.deiconify(); root.lift(); root.focus_force()
        root.after(150, poll)
    poll(); root.protocol("WM_DELETE_WINDOW", root.withdraw)
    if hidden: root.withdraw()
    return root

def test():
    c = dict(DEFAULT); b = [rgb(x) for x in c["base"]]; fl = rgb(c["flash"]); r = []
    def ck(n, ok): r.append(ok); print("PASS" if ok else "FAIL", n)
    ck("idle shows base", frame(c, [], 5) == b)
    ck("pressed zone flashes, others stay", frame(c, [(1, 5)], 5) == [b[0], fl, b[2], b[3]])
    ck("fades back to base", frame(c, [(1, 5)], 5.5) == b)
    rp = dict(c, mode="Ripple"); ck("ripple starts at the key", frame(rp, [(0, 5)], 5)[1:] == b[1:]); ck("ripple spreads", frame(rp, [(0, 5)], 5.1)[1] != b[1])
    ck("static ignores keys", frame(dict(c, mode="Static"), [(1, 5)], 5) == b)
    p = packet([(1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12)], 2); ck("packet layout", len(p) == 33 and p[:5] == bytes([0xCC, 0x16, 1, 1, 2]) and p[5:17] == bytes(range(1, 13)))
    names = {"Esc": (1, 0), "A": (0x1E, 0), "Space": (0x39, 0), "G": (0x22, 0), "L": (0x26, 0), "Enter": (0x1C, 0), "Num5": (0x4C, 0), "Left": (0x4B, 1)}
    print("zones:", {n: ZONE[k] + 1 for n, k in names.items()}); ck("zones rise left to right", ZONE[(0x1E, 0)] < ZONE[(0x22, 0)] < ZONE[(0x26, 0)] < ZONE[(0x4C, 0)])
    for m in MODES:
        fr = [frame(dict(c, mode=m, speed=sp), [(1, t - 0.1)], t, (0, 0.2, 0.5, 1)) for sp in (0.3, 2.0) for t in (i * 0.035 for i in range(600))]
        ck(m + ": valid colours", all(len(x) == 4 and all(isinstance(v, int) and 0 <= v <= 255 for q in x for v in q) for x in fr))
        if m in ANIMATED: ck(m + ": moves", len(set(map(tuple, fr))) > 100)
    for n, k in LOOKS.items(): ck("look " + n, k[0] in MODES and len(k[1]) == 4 and all(len(rgb(h)) == 3 for h in k[1] + [k[2]]))
    return all(r)

def demo():
    cfg = dict(load(), mode="Reactive"); e = Engine(cfg); got = []; ev = threading.Event(); okk = []
    threading.Thread(target=listen, args=(lambda z: (got.append(z), e.hit(z)), lambda ok: (okk.append(ok), ev.set())), daemon=True).start(); ev.wait(3)
    print("key listener:", okk)
    u = C.WinDLL("user32"); u.keybd_event(0x10, 0x2A, 0, 0); u.keybd_event(0x10, 0x2A, 2, 0); time.sleep(0.5)
    print("test Shift press seen as zone:", [z + 1 for z in got][:1]); oks = []
    for z in (0, 1, 2, 3, 2, 1) * 2: e.hit(z); time.sleep(0.5); oks.append(e.ok)
    e.stop(); print("lighting commands accepted:", all(oks))

if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["test"]: sys.exit(0 if test() else 1)
    elif a == ["demo"]: demo()
    elif not already_running(): gui(hidden=a == ["tray"]).mainloop()
