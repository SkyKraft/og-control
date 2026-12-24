"""Show the last thing you touched on the left screen. Needs og-mk3[screens]."""
from PIL import Image, ImageDraw

from og_mk3 import MK3
from og_mk3.screens import HEIGHT, WIDTH, Screens

screens = Screens()
try:
    with MK3() as mk3:
        for event in mk3.events():
            image = Image.new("RGB", (WIDTH, HEIGHT), "navy")
            text = f"{event.kind} {event.target}\n{event.action} {event.value or ''}"
            ImageDraw.Draw(image).multiline_text((24, 80), text, fill="white", font_size=40)
            screens.show(0, image)
except KeyboardInterrupt:
    pass
finally:
    screens.clear()
    screens.close()
