"""Draws icon.ico from icon.svg (icon-16.svg, icon-24.svg and icon-48.svg for those sizes, icon-small.svg up to 32 px), one drawing per size. Needs Pillow, playwright and Chrome."""
import io, os; os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PIL import Image
from playwright.sync_api import sync_playwright
SIZES = [16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 54, 60, 64, 72, 96, 128, 256]
ims = []
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); q = b.new_page()
    for s in SIZES:
        svg = open(f"icon-{s}.svg" if s in (16, 24, 48) else "icon-small.svg" if s <= 32 else "icon.svg").read().replace("<svg ", f'<svg width="{s}" height="{s}" style="display:block" ', 1)
        q.set_viewport_size({"width": s, "height": s}); q.set_content(f'<body style="margin:0">{svg}')
        ims.append(Image.open(io.BytesIO(q.screenshot(omit_background=True))).convert("RGBA"))
    b.close()
ims[-1].save("icon.ico", sizes=[(s, s) for s in SIZES], append_images=ims[:-1])
