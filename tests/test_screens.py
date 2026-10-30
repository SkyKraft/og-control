"""The dashboard draws every mode and its power-on without errors, fast enough, and
compresses well; the idle HUD drifts at AMBIENT_FPS and goes quiet in standby.
Renders tests/output/screens_preview.png and boot_preview.png to look at."""
import os
import time

from helpers import FakeDevice, FakeMidi, check, finish, press, quiet, save_sheet, still_dashboard

import mk3_dashboard
import mk3_midi
import mk3_screens
from mk3 import Event

DRAW_BUDGET = 0.06 if os.environ.get("CI") else 0.02  # seconds; a CI machine is shared and slow

bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
dash = still_dashboard(bridge)


def feed(*events):
    with quiet():
        for ev in events:
            bridge.handle(ev)
            dash.handle(ev)


for k, turn in enumerate([0, 250, 500, 1000, 120, 700, 860, 400]):
    feed(Event("knob", k + 1, "turn", turn))
feed(Event("touch", "knob_3_touch", "press"))
bridge.handle_midi([0xB0, 102, 127])  # the DAW says it's playing
dash.midi([0x90, 40, 100])

frames, timings, sizes = [], [], []
for mode in ("pad_mode", "keyboard", "chords"):
    feed(*press(mode), Event("pad", 13, "hit", 3000), Event("pad", 13, "pressure", 2000),
         Event("strip", 1, "touch", 700))
    now = time.monotonic()
    for t in (0.0, 0.1, 0.5):  # mid-flash, ripple, settled
        start = time.perf_counter()
        left, right = dash.draw(0, now + t), dash.draw(1, now + t)
        timings.append((time.perf_counter() - start) / 2)
        sizes += [len(mk3_screens.pack(mk3_screens.rgb565(image))) for image in (left, right)]
    frames.append((left, right))
    feed(Event("pad", 13, "release"), Event("strip", 1, "release", 0))
feed(Event("button", "shift", "press"), Event("button", "note_repeat", "press"), *press("fixed_vel"))
frames.append((dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic())))
save_sheet(frames, "screens_preview.png")

check("frames are 480x272", frames[0][0].size, (480, 272))
check(f"drawing takes under 20 ms a screen (worst {max(timings) * 1000:.1f} ms)", max(timings) < DRAW_BUDGET, True)
check(f"compressed frames stay small (worst {max(sizes) // 1024} KB of 255)", max(sizes) < 160 * 1024, True)
check("labels follow the mode: keyboard shows scales, with the current one active",
      (bridge.mode, bridge.display_buttons()[0]), ("chords", ("MAJOR", True)))

# the compression round-trips: unpack the commands and compare with the raw pixels
image = frames[1][0]
raw = mk3_screens.rgb565(image)
packed, pixels, i = mk3_screens.pack(raw), bytearray(), 0
while i < len(packed):
    code, count = packed[i], int.from_bytes(packed[i + 1:i + 4], "big")
    if code == mk3_screens.TRANSMIT:
        pixels += packed[i + 4:i + 4 + 4 * count]
        i += 4 + 4 * count
    else:
        pixels += packed[i + 4:i + 8] * count
        i += 8
check("run-length packing unpacks to exactly the same pixels", bytes(pixels), raw)


class FakeDisplayLink:
    """Plays the screens' side of USB: applies each update to its own framebuffers."""

    def __init__(self):
        self.framebuffers = [bytearray(mk3_screens.WIDTH * mk3_screens.HEIGHT * 2) for _ in range(2)]
        self.sent = 0

    def write(self, endpoint, data, timeout):
        self.sent += len(data)
        display, x, y = data[2], int.from_bytes(data[8:10], "big"), int.from_bytes(data[10:12], "big")
        w, h = int.from_bytes(data[12:14], "big"), int.from_bytes(data[14:16], "big")
        body, out, i = data[16:-len(mk3_screens.FRAME_END)], bytearray(), 0
        while i < len(body):
            code, count = body[i], int.from_bytes(body[i + 1:i + 4], "big")
            out += body[i + 4:i + 4 + 4 * count] if code == mk3_screens.TRANSMIT else body[i + 4:i + 8] * count
            i += 4 + 4 * count if code == mk3_screens.TRANSMIT else 8
        fb = self.framebuffers[display]
        for row in range(h):
            start = ((y + row) * mk3_screens.WIDTH + x) * 2
            fb[start:start + 2 * w] = out[row * 2 * w:(row + 1) * 2 * w]


# only what changed is sent, and the screens end up showing exactly the frames
link = FakeDisplayLink()
partial = mk3_screens.Screens.__new__(mk3_screens.Screens)
partial.dev, partial.shown = link, [None, None]
sequence = [image for pair in frames for image in pair]
for image in sequence:
    partial.show(0, image)
check("updating only the changes leaves the screen showing exactly each frame",
      bytes(link.framebuffers[0]), mk3_screens.rgb565(sequence[-1]))
sent = link.sent
partial.show(0, sequence[-1])
check("an unchanged frame sends nothing", link.sent, sent)
nudged = sequence[-1].copy()
nudged.paste((255, 255, 255), (101, 50, 103, 52))  # a 2x2 dot
partial.show(0, nudged)
check(f"a small change sends a small update ({link.sent - sent} bytes)", link.sent - sent < 100, True)
check("...and lands in the right place", bytes(link.framebuffers[0]), mk3_screens.rgb565(nudged))

# power-on: the log and reactor, ignition, the shockwave crossing, the dials' sweep, the banner
boot = still_dashboard(mk3_midi.MidiBridge(FakeDevice(), FakeMidi()))
start = time.monotonic()
boot.power_up(start)
frames, timings, sizes = [], [], []
for t in (0.3, 0.55, 1.6, 2.6, 3.4, 4.2, 4.7, 5.8, 6.6, 7.6, 7.95, 8.05, 8.2, 8.4, 8.8, 9.2, 9.6):
    began = time.perf_counter()
    frames.append((boot.draw(0, start + t), boot.draw(1, start + t)))
    timings.append((time.perf_counter() - began) / 2)
    sizes += [len(mk3_screens.pack(mk3_screens.rgb565(image))) for image in frames[-1]]
save_sheet(frames, "boot_preview.png")
check(f"power-on frames draw in under 20 ms (worst {max(timings) * 1000:.1f} ms)", max(timings) < DRAW_BUDGET, True)
check(f"power-on frames pack smaller than raw (worst {max(sizes) // 1024} KB of 255)", max(sizes) < 255 * 1024, True)


# overdrive: playing hard heats the HUD up (red chrome, an alert, shakes), and it cools down
hot_bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
hot = still_dashboard(hot_bridge)
start = time.monotonic()
sizes, timings = [], []
with quiet():
    for i in range(16):  # 16 hard hits, as fast as a drummer
        ev = Event("pad", (5 * i) % 16, "hit", 4095)
        hot_bridge.handle(ev)
        hot.handle(ev)
        hot_bridge.handle(Event("pad", ev.target, "release"))
        hot.handle(Event("pad", ev.target, "release"))
now = time.monotonic()
hot._notice_changes(now)
for t in (0.0, 0.05, 0.12):  # flash, shake, shockwaves
    began = time.perf_counter()
    frames = [hot.draw(0, now + t), hot.draw(1, now + t)]
    timings.append((time.perf_counter() - began) / 2)
    sizes += [len(mk3_screens.pack(mk3_screens.rgb565(image))) for image in frames]
check("hard playing goes into overdrive", (hot.heat(now) > mk3_dashboard.OVERDRIVE, hot.overdrive), (True, True))
check("overdrive turns the chrome red", hot.hud, mk3_dashboard.ALERT)
check("a hard hit shakes both screens", [kick > 0 for _, kick in hot.shakes], [True, True])
check(f"overdrive frames draw in under 20 ms (worst {max(timings) * 1000:.1f} ms)", max(timings) < DRAW_BUDGET, True)
check(f"overdrive frames pack smaller than raw (worst {max(sizes) // 1024} KB of 255)", max(sizes) < 255 * 1024, True)
save_sheet([frames], "overdrive_preview.png")
later = now + 8 * mk3_dashboard.HEAT_TIME
hot._notice_changes(later)
hot.draw(0, later)
check("it cools back down: out of overdrive, cyan again", (hot.overdrive, hot.hud), (False, mk3_dashboard.HUD))


# the render loop: idle, the HUD drifts at AMBIENT_FPS; in standby it sends nothing
class CountingScreens:
    def __init__(self):
        self.frames = [0, 0]

    def show(self, display, image):
        self.frames[display] += 1

    def clear(self):
        pass

    def close(self):
        pass


screens = CountingScreens()
idle = mk3_dashboard.Dashboard(screens, mk3_midi.MidiBridge(FakeDevice(), FakeMidi()), mk3_midi.KNOB_CCS,
                               mk3_midi.ENCODER_CC, boot=False)
time.sleep(0.3)
before = list(screens.frames)
time.sleep(1.0)
drawn = [b - a for a, b in zip(before, screens.frames)]
check(f"idle: about {mk3_dashboard.AMBIENT_FPS} frames a second on each screen (got {drawn})",
      all(6 <= n <= mk3_dashboard.AMBIENT_FPS + 2 for n in drawn), True)
idle.last_input -= mk3_dashboard.STANDBY + 1
idle.refresh()
time.sleep(0.3)  # one last frame each, without the drift
before = list(screens.frames)
time.sleep(0.6)
check("standby: no frames", screens.frames, before)
idle.close()

# themes: the Settings button steps through them, and the whole HUD changes colour
themed_bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
themed = still_dashboard(themed_bridge)
looks, frames = [], []
for name in mk3_dashboard.THEMES:
    now = time.monotonic()
    themed.draw(0, now)  # takes the theme on, with a glitch and a banner...
    pair = (themed.draw(0, now + 2), themed.draw(1, now + 2))  # ...and after them
    frames.append(pair)
    looks.append(pair[1].resize((48, 27)).tobytes())
    with quiet():
        for ev in press("settings"):
            themed_bridge.handle(ev)
save_sheet(frames, "themes_preview.png")
check(f"{len(mk3_dashboard.THEMES)} themes, each its own colours", len(set(looks)), len(mk3_dashboard.THEMES))
check("Settings went round them all, back to the first", themed_bridge.theme, "ARC REACTOR")
with quiet():
    for ev in [Event("button", "shift", "press"), *press("settings"), Event("button", "shift", "release")]:
        themed_bridge.handle(ev)
check("Shift + Settings goes back one", themed_bridge.theme, list(mk3_dashboard.THEMES)[-1])
mk3_dashboard.apply_theme("ARC REACTOR")

finish()
