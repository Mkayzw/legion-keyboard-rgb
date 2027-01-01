"""Drives the real window with a pretend light and throwaway settings: python test_app.py [screenshot folder]"""
import ctypes as C, json, os, pathlib, sys, tempfile, threading, time
import engine as E, app as A

os.environ.setdefault("KBRGB_TEST", tempfile.mkdtemp(prefix="kbrgb"))
E.DATA = pathlib.Path(os.environ["KBRGB_TEST"]); E.CONFIG, E.LOOKFILE = E.DATA / "keyboard_rgb.json", E.DATA / "my_looks.json"
SHOTS = os.environ.get("KBRGB_SHOTS")
res = []
def ck(n, ok, extra=""): res.append(bool(ok)); print("PASS" if ok else "FAIL", n, extra if not ok else "", flush=True)
def until(f, s=6):
    end = time.time() + s
    while time.time() < end:
        try:
            if f(): return True
        except Exception as e: err = e
        time.sleep(0.05)
    return False

def check(win):  # runs inside the window process
    js = win.evaluate_js
    js("window.errs=[];addEventListener('error',e=>errs.push(e.message));addEventListener('unhandledrejection',e=>errs.push(''+e.reason))")
    conf = lambda: json.loads(E.CONFIG.read_text())
    def shot(n):
        if SHOTS:
            from PIL import Image
            from ctypes import wintypes as W
            u, g, h, r = C.WinDLL("user32"), C.WinDLL("gdi32"), C.c_void_p(win.native.Handle.ToInt64()), W.RECT()
            for f in (u.GetDC, g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject): f.restype = C.c_void_p
            u.GetClientRect(h, C.byref(r)); w, t = r.right, r.bottom
            dc = C.c_void_p(u.GetDC(h)); mem = C.c_void_p(g.CreateCompatibleDC(dc)); bmp = C.c_void_p(g.CreateCompatibleBitmap(dc, w, t)); g.SelectObject(mem, bmp)
            u.PrintWindow(h, mem, 3); buf = C.create_string_buffer(w * t * 4)
            g.GetDIBits(mem, bmp, 0, t, buf, (C.c_int * 10)(40, w, -t, 1 | 32 << 16), 0)
            Image.frombuffer("RGB", (w, t), buf, "raw", "BGRX", 0, 1).save(os.path.join(SHOTS, n + ".png"))
            g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(h, dc)
    try:
        ck("window builds: 12 styles, 8 looks, 4 zones", until(lambda: js("[document.querySelectorAll('.card').length,document.querySelectorAll('.look').length,document.querySelectorAll('#zones .swatch').length].join()") == "12,8,4"), js("document.body.innerText")[:200])
        ck("status says lights are on", until(lambda: js("$('status').textContent").startswith("Lights are on")))
        ck("keyboard shows the live colours", until(lambda: len({js("getComputedStyle(document.documentElement).getPropertyValue('--z1')") for _ in range(8) if not time.sleep(.1)}) > 4))
        ck("previews are drawn", until(lambda: js("[...document.querySelectorAll('canvas')].filter(c=>c.getContext('2d').getImageData(0,0,1,1).data[3]).length") == 20))
        ck("nothing overflows sideways", js("document.documentElement.scrollWidth<=innerWidth"))
        time.sleep(.5); shot("1-start")
        bad = []
        for m in E.MODES:
            js(f"[...document.querySelectorAll('.card')].find(b=>b.dataset.name==={json.dumps(m)}).click()")
            if not until(lambda: conf()["mode"] == m, 3): bad.append(m)
        ck("every style card applies and saves", not bad, bad)
        bad = []
        for n, v in E.LOOKS.items():
            js(f"[...document.querySelectorAll('.look')].find(b=>b.dataset.name==={json.dumps(n)}).click()")
            if not until(lambda: [conf()[k] for k in ("mode", "base", "flash", "fade", "speed")] == list(v), 3): bad.append(n)
        ck("every look applies and saves", not bad, bad)
        js("(()=>{const i=document.querySelectorAll('#zones input')[2];i.value='#12ab34';i.dispatchEvent(new Event('input'))})()")
        ck("zone colour", until(lambda: conf()["base"][2] == "#12ab34"))
        js("$('fade').value=1.2;$('fade').oninput();$('speed').value=1.7;$('speed').oninput();document.querySelector('#bright button').click()")
        ck("sliders and brightness", until(lambda: (conf()["fade"], conf()["speed"], conf()["bright"]) == (1.2, 1.7, 1)))
        js("for(let i=0;i<200;i++){cfg.speed=.3+(i%17)/10;changed()};cfg.speed=.9;changed()")
        ck("fast dragging ends on the last value", until(lambda: conf()["speed"] == .9))
        js("$('name').value=' <b>Mine</b> ';$('name').oninput();$('save').requestSubmit()")
        ck("own look is saved", until(lambda: list(json.loads(E.LOOKFILE.read_text())) == ["<b>Mine</b>"]))
        ck("own look is shown as plain text", until(lambda: js("document.querySelector('.mine .look span')?.textContent") == "<b>Mine</b>"))
        js("$('name').value='Lava';$('name').oninput()"); ck("built-in names can't be reused", js("$('save').lastElementChild.disabled")); js("$('name').value='';$('name').oninput()")
        time.sleep(.5); shot("2-saved")
        js("document.querySelector('.del').click()"); time.sleep(.3); ck("first click on delete only asks", E.LOOKFILE.read_text() != "{}")
        js("document.querySelector('.del').click()"); ck("second click deletes", until(lambda: E.LOOKFILE.read_text() == "{}" and not js("document.querySelectorAll('.mine').length")))
        js("$('startup').click()"); ck("startup switch", until(lambda: (E.DATA / "startup").exists() and js("$('startup').checked")))
        win.resize(900, 640); time.sleep(.6); ck("fits at the smallest size", js("document.documentElement.scrollWidth<=innerWidth")); shot("3-small")
        ck("no page errors", js("errs.join()") == "", js("errs.join()"))
    except Exception as e: ck("check finished", False, repr(e))
    (E.DATA / "result").write_text(json.dumps(res)); win.destroy()

def main():
    def fake_send(s, data): return True
    E.Light.send = fake_send
    flag = E.DATA / "startup"; A.startup_on = flag.exists; A.set_startup = lambda on: flag.touch() if on else flag.unlink(missing_ok=True)
    E.write_json(E.CONFIG, dict(E.DEFAULT, mode="Rainbow wave"))
    app = A.App(E.Engine(E.load()), check); t = threading.Thread(target=app.run); t.start()
    t0 = time.time(); app.q.put("show"); ck("window process finished its checks", until(lambda: (E.DATA / "result").exists(), 60))
    print(f"({time.time() - t0:.1f}s)"); first = app.child
    ck("closing the window ends its process", until(lambda: not first.is_alive(), 8)); ck("lights keep running", app.eng.thread.is_alive())
    app.check = None; app.q.put("show"); ck("window opens again", until(lambda: app.child is not first and app.child.is_alive())); time.sleep(2.5)
    again = app.child; app.q.put("show"); time.sleep(.5); ck("a second open reuses the window", app.child is again and again.is_alive())
    app.q.put("quit"); t.join(10); ck("quit stops everything", not t.is_alive() and not again.is_alive() and not app.eng.thread.is_alive())
    busy, real = [3], E.write_json
    def blocked(p, d):
        if busy[0]: busy[0] -= 1; raise PermissionError
        real(p, d)
    E.write_json = blocked; a2 = A.App(E.Engine(E.load())); threading.Thread(target=a2.run, daemon=True).start(); a2.q.put(("set", dict(E.DEFAULT, mode="Ocean")))
    ck("a blocked save is retried", until(lambda: json.loads(E.CONFIG.read_text())["mode"] == "Ocean")); a2.q.put("quit")
    r = res + json.loads((E.DATA / "result").read_text()) if (E.DATA / "result").exists() else res + [False]
    print(r.count(True), "PASS", r.count(False), "FAIL", flush=True); os._exit(0 if all(r) else 1)

if __name__ == "__main__": main()
