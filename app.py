"""Keyboard RGB app.

  app.py        start, and open the window
  app.py tray   start hidden in the system tray (used at sign-in)

Two processes: this one runs the lights and the tray icon, and stays small. The window is a
child process that only exists while it is open, so its browser memory is freed on close.
"""
import json, multiprocessing as mp, pathlib, queue, sys, threading, time, winreg
import ctypes as C

import engine as E

HERE = pathlib.Path(__file__).resolve().parent
ICON = HERE / "ui" / "app.ico"
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "KeyboardRGB"
OLD_LINK = pathlib.Path.home() / r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\Keyboard RGB.lnk"

# ---- start with Windows
def start_command():
    if getattr(sys, "frozen", False): return f'"{sys.executable}" tray'
    return f'"{pathlib.Path(sys.executable).with_name("pythonw.exe")}" "{HERE / "app.py"}" tray'

def startup_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k: return winreg.QueryValueEx(k, RUN_NAME)[0] == start_command()
    except OSError: return False

def set_startup(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on: winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, start_command())
        else:
            try: winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError: pass
    OLD_LINK.unlink(missing_ok=True)  # the first version of this app started through this shortcut

# ---- the window (child process)
class Api:
    """what the page can call; names starting with _ are not reachable from it"""
    def __init__(s, conn): s._conn, s._state, s._live, s._rev, s._ready, s._lock = conn, None, [[[0, 0, 0]] * 4, False], 0, threading.Event(), threading.Lock()
    def live(s): return [*s._live, s._rev]
    def state(s):
        s._ready.wait(5); return dict(s._state, rev=s._rev)
    def previews(s, cfg):
        cfg = E.clean(cfg) or E.clean({})
        return {m: E.preview(dict(cfg, mode=m)) for m in E.MODES}
    def look_previews(s):
        return {n: E.preview(look_cfg(v)) for n, v in {**E.LOOKS, **s._state["saved"]}.items()}
    def _send(s, *m):  # every call from the page comes on its own thread
        with s._lock: s._conn.send(m)
    def set(s, cfg): s._send("set", cfg)
    def startup(s, on): s._send("startup", bool(on))
    def save_look(s, name): s._send("save_look", name)
    def delete_look(s, name): s._send("delete_look", name)

def look_cfg(v): return dict(E.DEFAULT, **dict(zip(("mode", "base", "flash", "fade", "speed"), v)))

def window_process(conn, check=None):
    import webview
    api = Api(conn)
    win = webview.create_window("Keyboard RGB", html=(HERE / "ui" / "index.html").read_text(encoding="utf-8"), js_api=api,
                                width=1120, height=860, min_size=(900, 640), background_color="#121315")
    def hwnd(): return C.c_void_p(win.native.Handle.ToInt64())
    def dark_title(*_): C.WinDLL("dwmapi").DwmSetWindowAttribute(hwnd(), 20, C.byref(C.c_int(1)), 4)
    win.events.shown += dark_title
    def reader():
        try:
            while True:
                m = conn.recv()
                if m[0] == "live": api._live = m[1:]
                elif m[0] == "state": api._state = m[1]; api._rev += 1; api._ready.set()
                elif m[0] == "show":
                    win.events.shown.wait(10); u = C.WinDLL("user32"); h = hwnd()
                    if u.IsIconic(h): u.ShowWindow(h, 9)
                    u.SetForegroundWindow(h)
                elif m[0] == "close": win.destroy(); return
        except (EOFError, OSError): win.destroy()  # the tray part is gone
    threading.Thread(target=reader, daemon=True).start()
    # check is used by test_app.py
    webview.start(check, (win,) if check else None, icon=str(ICON), private_mode=False, storage_path=str(E.DATA / ".webview"))

# ---- the tray part (main process)
class App:
    def __init__(s, eng, check=None):
        s.eng, s.q, s.child, s.conn, s.lock, s.check = eng, queue.Queue(), None, None, threading.Lock(), check
        s.looks = E.load_looks(); s.unsaved = {}; eng.watch = s.live
    def send(s, *m):
        with s.lock:
            try:
                if s.conn: s.conn.send(m)
            except OSError: s.conn = None
    def save(s, path, data): s.unsaved[path] = data; s.save_all()
    def save_all(s):  # what can't be written now stays in the list, and run() tries again
        for path in list(s.unsaved):
            try: E.write_json(path, s.unsaved[path]); del s.unsaved[path]
            except OSError: pass
    def live(s, cols, ok): s.send("live", cols, ok)
    def state(s):
        zones = {f"{a},{b}": z for (a, b), z in E.ZONE.items()}
        s.send("state", {"cfg": s.eng.cfg, "startup": startup_on(), "modes": E.MODES, "animated": sorted(E.ANIMATED), "looks": E.LOOKS, "saved": s.looks, "zones": zones})
    def show(s):
        if s.child and s.child.is_alive():
            C.WinDLL("user32").AllowSetForegroundWindow(s.child.pid); s.send("show"); return
        mine, theirs = mp.Pipe()
        s.child = mp.Process(target=window_process, args=(theirs, s.check), daemon=True); s.child.start(); theirs.close()
        with s.lock: s.conn = mine
        def reader():
            try:
                while True: s.q.put(mine.recv())
            except (EOFError, OSError): pass
            with s.lock:
                if s.conn is mine: s.conn = None
            mine.close()
        threading.Thread(target=reader, daemon=True).start()
        s.state(); s.live(*s.eng.now)
    def handle(s, m):
        """one request from the window or the tray; False means quit"""
        if m == "quit": return False
        if m == "show": s.show(); return True
        kind, v = m
        if kind == "set":
            cfg = E.clean(v)
            if cfg: s.eng.cfg = cfg; s.eng.wake.set(); s.save(E.CONFIG, cfg)
            return True  # the window already shows it
        if kind == "startup": set_startup(v)
        elif kind == "save_look":
            n, c = E.clean_name(v), s.eng.cfg
            if n and (n in s.looks or len(s.looks) < 30): s.looks[n] = [c["mode"], c["base"], c["flash"], c["fade"], c["speed"]]; s.save(E.LOOKFILE, s.looks)
        elif kind == "delete_look" and isinstance(v, str) and s.looks.pop(v, None): s.save(E.LOOKFILE, s.looks)
        s.state(); return True
    def run(s):
        while True:
            try: m = s.q.get(timeout=1 if s.unsaved else None)
            except queue.Empty: s.save_all(); continue
            try:
                if not s.handle(m): break
            except OSError: s.state()  # the startup switch was refused: show what is really set
        s.save_all(); s.send("close")
        if s.child: s.child.join(3)
        s.eng.stop()

def main():
    if E.already_running(): return
    app = App(E.Engine(E.load()))
    threading.Thread(target=E.listen, args=(app.eng.hit, None, app.q.put, ICON), daemon=True).start()
    if sys.argv[1:] != ["tray"]: app.q.put("show")
    app.run()

if __name__ == "__main__":
    mp.freeze_support()
    main()
