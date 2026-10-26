#!/usr/bin/env python3
"""Draw the app's icons: app/icon.icns (the app, a 4x4 pad grid lit in the MK3's rainbow
sweep) and app/menubar.png (the menu bar's template icon). Needs macOS for iconutil."""
import colorsys
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
SS = 2  # supersampling
SIZE = 1024 * SS


def rounded(size, box, radius, fill):
    layer = Image.new("L", size, 0)
    ImageDraw.Draw(layer).rounded_rectangle(box, radius, fill=fill)
    return layer


def pad_boxes(left, top, span, gap_ratio):
    pad = span / (4 + 3 * gap_ratio)
    gap = pad * gap_ratio
    for row in range(4):
        for col in range(4):
            x, y = left + col * (pad + gap), top + row * (pad + gap)
            yield row, col, (round(x), round(y), round(x + pad), round(y + pad))


def app_icon():
    size = (SIZE, SIZE)
    s = lambda v: round(v * SS)
    # the tile: Apple's grid, 824 px with a 185 px corner radius on a 1024 canvas
    tile_mask = rounded(size, (s(100), s(100), s(924), s(924)), s(185), 255)
    top, bottom = (40, 40, 50), (10, 10, 14)
    gradient = Image.new("RGB", (1, SIZE))
    for y in range(SIZE):
        t = min(max((y - s(100)) / s(824), 0), 1)
        gradient.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    tile = gradient.resize(size)
    icon = Image.new("RGBA", size, (0, 0, 0, 0))
    icon.paste(tile, mask=tile_mask)

    pads = Image.new("RGB", size, (0, 0, 0))
    pads_mask = Image.new("L", size, 0)
    shine = Image.new("L", size, 0)
    draw, mask_draw, shine_draw = ImageDraw.Draw(pads), ImageDraw.Draw(pads_mask), ImageDraw.Draw(shine)
    for row, col, box in pad_boxes(s(196), s(196), s(632), 0.2):
        hue = (row + col) / 6 * 0.83  # red at the top left round to violet at the bottom right
        rgb = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.78, 1.0))
        radius = s(26)
        draw.rounded_rectangle(box, radius, fill=rgb)
        mask_draw.rounded_rectangle(box, radius, fill=255)
        x0, y0, x1, y1 = box
        shine_draw.rounded_rectangle((x0 + s(10), y0 + s(8), x1 - s(10), y0 + (y1 - y0) * 0.42), s(18), fill=70)

    # glow under the pads, kept inside the tile
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    glow.paste(pads, mask=pads_mask)
    glow = glow.filter(ImageFilter.GaussianBlur(s(34)))
    glow.putalpha(ImageChops.multiply(glow.getchannel("A"), tile_mask).point(lambda a: min(255, a * 2)))
    icon = Image.alpha_composite(icon, glow)
    lit = Image.new("RGBA", size, (0, 0, 0, 0))
    lit.paste(pads, mask=pads_mask)
    icon = Image.alpha_composite(icon, lit)
    white = Image.new("RGBA", size, (255, 255, 255, 0))
    white.putalpha(shine.filter(ImageFilter.GaussianBlur(s(6))))
    icon = Image.alpha_composite(icon, white)
    # a faint rim light along the tile's top edge
    rim = ImageChops.subtract(tile_mask, rounded(size, (s(100), s(103), s(924), s(924)), s(185), 255))
    rim_layer = Image.new("RGBA", size, (255, 255, 255, 0))
    rim_layer.putalpha(rim.point(lambda a: a * 40 // 255))
    icon = Image.alpha_composite(icon, rim_layer)
    return icon.resize((1024, 1024), Image.LANCZOS)


def menubar_icon(px=40):
    """A template image (black and alpha only): 20 points square, drawn at 2x."""
    big = px * 10
    mask = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(mask)
    margin = big * 0.1
    for _, _, box in pad_boxes(margin, margin, big - 2 * margin, 0.32):
        draw.rounded_rectangle(box, big * 0.035, fill=255)
    icon = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    icon.putalpha(mask)
    return icon.resize((px, px), Image.LANCZOS)


def main():
    icon = app_icon()
    icon.save(HERE / "icon.png")
    with tempfile.TemporaryDirectory() as work:
        iconset = Path(work) / "icon.iconset"
        iconset.mkdir()
        for points in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{points}x{points}{'@2x' if scale == 2 else ''}.png"
                icon.resize((points * scale, points * scale), Image.LANCZOS).save(iconset / name)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(HERE / "icon.icns")], check=True)
    menubar_icon().save(HERE / "menubar.png")
    print("Wrote", ", ".join(str(p.relative_to(HERE.parent)) for p in
                             (HERE / "icon.icns", HERE / "icon.png", HERE / "menubar.png")))


if __name__ == "__main__":
    main()
