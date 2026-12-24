"""What's sent to the screens, applied to a stand-in for them, shows exactly the images."""
from checks import check, finish

from PIL import Image, ImageDraw

from og_mk3.screens import FRAME_END, HEIGHT, TRANSMIT, WIDTH, NoScreens, Screens, pack, rgb565


def unpack(commands):
    pixels, i = bytearray(), 0
    while i < len(commands):
        code, count = commands[i], int.from_bytes(commands[i + 1:i + 4], "big")
        if code == TRANSMIT:
            pixels += commands[i + 4:i + 4 + 4 * count]
            i += 4 + 4 * count
        else:
            pixels += commands[i + 4:i + 8] * count
            i += 8
    return bytes(pixels)


class FakeDisplayLink:
    """Plays the screens' side of USB: applies each update to its own framebuffers."""

    def __init__(self):
        self.framebuffers = [bytearray(WIDTH * HEIGHT * 2) for _ in range(2)]
        self.sent = 0

    def write(self, endpoint, data, timeout):
        self.sent += len(data)
        display, x, y = data[2], int.from_bytes(data[8:10], "big"), int.from_bytes(data[10:12], "big")
        w, h = int.from_bytes(data[12:14], "big"), int.from_bytes(data[14:16], "big")
        out = unpack(data[16:-len(FRAME_END)])
        for row in range(h):
            start = ((y + row) * WIDTH + x) * 2
            self.framebuffers[display][start:start + 2 * w] = out[row * 2 * w:(row + 1) * 2 * w]


def picture(step):
    """Flat areas, a gradient and some detail."""
    image = Image.linear_gradient("L").resize((WIDTH, HEIGHT)).convert("RGB")
    draw = ImageDraw.Draw(image)
    draw.rectangle((40 + 30 * step, 30, 200 + 30 * step, 120), fill=(20, 60 * step, 200))
    draw.text((21 + step, 151), f"frame {step}", fill="white")
    return image


check("rgb565: high byte first", rgb565(Image.new("RGB", (2, 1), (255, 0, 8))), bytes([0xF8, 0x01] * 2))
for name, image in [("a picture", picture(1)), ("one flat colour", Image.new("RGB", (WIDTH, HEIGHT), "navy")),
                    ("noise", Image.effect_noise((WIDTH, HEIGHT), 90).convert("RGB"))]:
    check(f"packing {name} unpacks to the same pixels", unpack(pack(rgb565(image))) == rgb565(image), True)

link = FakeDisplayLink()
screens = Screens.__new__(Screens)  # no USB
screens.dev, screens.shown = link, [None, None]
for step in range(4):
    screens.show(1, picture(step))
check("updating only the changes leaves the screen showing exactly the image",
      bytes(link.framebuffers[1]) == rgb565(picture(3)), True)
check("the other screen is untouched", any(link.framebuffers[0]), False)
sent = link.sent
screens.show(1, picture(3))
check("an unchanged image sends nothing", link.sent, sent)
nudged = picture(3)
nudged.paste((255, 0, 0), (101, 50, 103, 52))  # a 2x2 dot
screens.show(1, nudged)
check(f"a small change sends a small update ({link.sent - sent} bytes)", link.sent - sent < 100, True)
check("and lands in the right place", bytes(link.framebuffers[1]) == rgb565(nudged), True)
try:
    screens.show(0, Image.new("RGB", (100, 100)))
    got = None
except ValueError as e:
    got = str(e)
check("an image of the wrong size is refused", got, "the image is 100x100, not 480x272")
none = NoScreens()
check("NoScreens takes what Screens does", [none.show(0, None), none.clear(), none.reopen(), none.close()], [None] * 4)

finish()
