"""The light show (mk3_lightshow.py): its sound, its frames, and how it starts, loops and
stops. Draws it on a sketch of the MK3: tests/output/lightshow.gif and lightshow.png."""
import numpy as np
from PIL import Image, ImageDraw

from helpers import BACKGROUND, OUTPUT, FakeDevice, check, finish, sketch

import mk3_lightshow as show

# --- the sound
mix = show.render()
rate = show.SAMPLE_RATE


def rms(start, end):
    part = mix[int(start * rate):int(end * rate)]
    return float(np.sqrt(np.mean(part ** 2)))


check("ten seconds of stereo", mix.shape, (int(show.LENGTH * rate), 2))
check("no clipping, nothing broken", (bool(np.isfinite(mix).all()), float(np.abs(mix).max()) <= 0.9), (True, True))
check("a breath of silence before the drop", rms(show.GAP + 0.02, show.DROP - 0.01) < 0.1 * rms(show.DROP, show.DROP + 0.4), True)
check("the drop is the loudest moment", rms(show.DROP, show.DROP + 0.4) > max(rms(a, a + 0.4) for a in np.arange(0, 7.4, 0.4)), True)
check("it fades out", rms(9.8, 10) < 0.1, True)

# --- the frames
frames = [show.frame(i / show.FPS) for i in range(int(show.LENGTH * show.FPS))]
values = [pads + strip + buttons for strip, pads, buttons in frames]
check("sizes: 25 strip, 16 pads, 62 buttons", {tuple(map(len, f)) for f in frames}, {(25, 16, 62)})
colored = [show.COLORED[i] for i in [*show.PADS, *show.STRIP, *show.BUTTONS]]
valid = all(0 <= v <= 127 and (not c or v == 0 or (4 <= v <= 71 and v % 4 in (0, 2))) for f in values for v, c in zip(f, colored))
check("every value is one the MK3 takes", valid, True)
check("every one of the 103 lights takes part", sum(1 for i in range(103) if any(f[i] for f in values)), 103)
check("the breath before the drop is dark", any(any(show.frame(t)[k]) for t in (7.9, 7.95, 7.99) for k in range(3)), False)
strip, pads, buttons = show.frame(show.DROP + 0.05)
check("the drop: everything white and full", (set(pads + strip), set(b for b, c in zip(buttons, show.COLORED[41:]) if not c)), ({70}, {127}))
check("it ends dark", sum(map(sum, show.frame(9.99))) < 40, True)
check("it keeps moving: hardly a frame repeats", len({tuple(f) for f in values}) > 0.8 * len(values), True)
heartbeat = [show.frame(t)[1][5] for t in (0.4, 0.56, 1.3)]  # it reaches pad 5 just after the kick
check("the heartbeat lights the middle pads on the kick", (heartbeat[0], heartbeat[1] > 0, heartbeat[2]), (0, True, 0))
first = show.SCORE.kinds["arp"][0]
check("the arpeggio's first note lights the spiral's first pad", show.frame(first.time + 0.01)[1][show.SPIRAL[0]] > 0, True)

# --- playing it
device = FakeDevice()
lights = show.LightShow(device, {"sound": False, "idle_after": 60})
lights.start(100.0, sound=True)
check("starting holds the bridge's lights", (lights.playing, device.lights_held, lights.player), (True, True, None))
for i in range(30):
    lights.step(100.0 + i * 0.01)
check("frames go out at most 50 a second", len(device.frames), 15)
lights.step(100.0 + show.LENGTH + 0.01)
check("the startup show ends after ten seconds and gives the lights back",
      (lights.playing, device.lights_held, device.shows >= 2), (False, False, True))
lights.step(100.0 + show.LENGTH + 59)
check("not idle yet a minute after it", lights.playing, False)
lights.step(100.0 + show.LENGTH + 61, busy=True)
check("not while Live is playing", lights.playing, False)
lights.step(100.0 + show.LENGTH + 61)
check("idle for a minute: it starts, looping", (lights.playing, lights.loop), (True, True))
start = lights.start_time
lights.step(start + 2.5 * show.LENGTH)
check("it loops", (lights.playing, lights.start_time), (True, start + 2 * show.LENGTH))
device.shows = 0
lights.activity(start + 26)
check("a touch stops it and puts the bridge's lights back", (lights.playing, device.lights_held, device.shows), (False, False, 2))
lights.step(start + 27)
check("and the minute starts again", lights.playing, False)
lights.step(start + 26 + 60)
lights.step(start + 26 + 61, busy=True)
check("Live starting to play stops the idle show", lights.playing, False)
lights.options["idle_after"] = None
lights.step(start + 500)
check("with the idle show off, it stays off", lights.playing, False)

# --- a sketch of it, for looking at
gif = [sketch(f, 4) for f in frames[::2]]
gif[0].save(OUTPUT / "lightshow.gif", save_all=True, append_images=gif[1:], duration=40, loop=0)
moments = [0.52, 1.55, 2.3, 3.1, 4.55, 5.2, 6.9, 7.7, 8.05, 8.4, 8.9, 9.6]
sheet = Image.new("RGB", (4 * 510, 3 * 320), BACKGROUND)
for n, t in enumerate(moments):
    image = sketch(show.frame(t))
    ImageDraw.Draw(image).text((12, 6), f"{t:.2f} s", fill=(200, 200, 210))
    sheet.paste(image, ((n % 4) * 510, (n // 4) * 320))
sheet.save(OUTPUT / "lightshow.png")

finish()
