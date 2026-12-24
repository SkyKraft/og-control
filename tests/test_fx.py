"""Hit ripples (mk3_fx.py): a pad hit sends a ring across the lights, over the bridge's own
lights without hiding them, and hands the lights back when it's gone. Draws it on a
sketch of the MK3: tests/output/ripples.png."""
from PIL import Image, ImageDraw

from helpers import BACKGROUND, OUTPUT, FakeDevice, check, finish, sketch

import og_mk3 as mk3
import mk3_fx

device = FakeDevice()
device.set_button("scene", 127)                          # a lit white button
device.set_button("group_a", mk3.led_value("green"))     # a lit colour button
ripples = mk3_fx.HitLights(device)
ripples.step(10.0)
check("nothing hit: nothing sent", (device.frames, device.lights_held), ([], False))
ripples.hit(5, "red", 1.0, 10.0)
moments = [10.05, 10.15, 10.3, 10.5]
for t in moments:
    ripples.step(t)
check("a hit sends frames and holds the bridge's lights", (len(device.frames), device.lights_held), (4, True))
strip, pads, buttons = device.frames[1]
check("the pads stay as the bridge has them", pads, device.pad_leds)
check("lit buttons stay lit as they were", (buttons[mk3.BUTTON_LEDS.index("scene")],
                                           buttons[mk3.BUTTON_LEDS.index("group_a")]),
      (127, mk3.led_value("green")))
lit = [sum(1 for v in f[0] + f[2] if v) for f in device.frames]
check(f"the ring spreads across the panel ({lit} lights)", lit[1] > 3 and lit[2] > 3, True)
red = mk3.led_value("red")
check("in the pad's colour", any(v in (red, red - 2) for f in device.frames for v in f[0]), True)
shows = device.shows
ripples.step(11.0)
check("when it's gone, the bridge's lights come back", (device.lights_held, device.shows - shows), (False, 2))
ripples.step(11.1)
check("and then it leaves them alone", device.shows - shows, 2)
soft = mk3_fx.HitLights(FakeDevice())
soft.hit(5, "red", 0.3, 0.0)
hard = mk3_fx.HitLights(FakeDevice())
hard.hit(5, "red", 1.0, 0.0)
reach = [sum(1 for v in x.frame(0.35)[0] + x.frame(0.35)[2] if v) for x in (soft, hard)]
check(f"a hard hit goes further than a soft one ({reach})", reach[1] > reach[0], True)
off = mk3_fx.HitLights(FakeDevice(), {"ripples": False})
off.hit(5, "red", 1.0, 0.0)
check("switched off: no ripples", off.active, False)

sheet = Image.new("RGB", (4 * 410, 270), BACKGROUND)
for n, t in enumerate(moments):
    image = sketch(device.frames[n], 4)
    ImageDraw.Draw(image).text((10, 6), f"{t - 10:.2f} s", fill=(200, 200, 210))
    sheet.paste(image, (n * 410, 0))
sheet.save(OUTPUT / "ripples.png")

finish()
