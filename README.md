# Legion keyboard RGB and repair

Two things for the Lenovo Legion Slim 5 16IRH8 (4-zone keyboard, ITE 8295 lighting controller, `048D:C984`), on Windows 11.

## Keyboard RGB app

Lights up the zone you type in. 12 styles (reactive, ripple, heat, rainbow, fire and more), 8 ready-made looks, and you can save your own. It lives in the system tray.

- Build: `powershell -ExecutionPolicy Bypass -File build.ps1` (needs Python 3.14; packages go in `.venv`)
- Install: `powershell -ExecutionPolicy Bypass -File install.ps1` adds it to the Start menu and starts it with Windows (`-Remove` to undo)
- Checks: `.venv\Scripts\python engine.py test` and `.venv\Scripts\python test_app.py`

`engine.py` is the lighting, `app.py` the tray and window, `ui/index.html` the page in the window (WebView2, through pywebview). The window is its own process that ends when closed. Settings are in `%USERPROFILE%\KeyboardRGB`.

Key presses are turned into a zone number straight away. Which key it was is never stored or sent.

`keyboard_rgb.pyw` and `install_startup.ps1` are the first version: a plain window, no packages needed. Only one version can run at a time.

## The repair

The backlight was dead and the controller showed up as `048D:89DB` "ITE Upgrade Mode". One flash bit had flipped from 0 to 1, so the firmware failed its checksum at startup. **[REPAIR.md](REPAIR.md) has the full story**, including how to check for the same fault.

- `read_kbd_chip.py dump` reads the chip. It can only send the read command.
- The checksum was too high by `0x20`. Comparing with Lenovo's firmware for a sister model showed the byte at `0x9611` was `21` instead of `01`.
- `repair_kbd_chip.py` rewrote that one 1 KiB block. It was tested on a simulated chip first. Both its `test` and `write` modes need the original firmware dump, so they won't run from a fresh download.

**Do not run `repair_kbd_chip.py write` on another laptop.** It is made for one exact dump and refuses anything else. A different flipped bit needs its own diagnosis, and a wrong write can kill the controller. No warranty.

Firmware dumps are left out because the firmware belongs to Lenovo and ITE.

## Credits

Read and write commands: [ite-upgrade-mode-fix](https://github.com/TeaFaris/ite-upgrade-mode-fix). Lighting command: [L5P-Keyboard-RGB](https://github.com/4JX/L5P-Keyboard-RGB).
