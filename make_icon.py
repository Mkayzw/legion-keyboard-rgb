"""Draws ui/app.ico: a keyboard with four coloured zones. Needs Pillow (build.ps1 installs it)."""
import pathlib
from PIL import Image, ImageDraw
S = 1024
im = Image.new("RGBA", (S, S)); d = ImageDraw.Draw(im)
d.rounded_rectangle((32, 200, 992, 824), 120, fill="#17181b", outline="#5a5e66", width=24)
for z, c in enumerate(("#ff2d55", "#ffb000", "#16d67a", "#2f9bff")):
    for r in range(2):
        x, y = 112 + z * 206, 290 + r * 170
        d.rounded_rectangle((x, y, x + 182, y + 142), 34, fill=c)
d.rounded_rectangle((318, 636, 706, 736), 34, fill="#eceef1")
im.save(pathlib.Path(__file__).with_name("ui") / "app.ico", sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
