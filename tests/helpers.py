"""Shared bits for the tests: a fake MK3 and MIDI port, and a tiny check() reporter.

Each test is a plain script; tests/run_all.py runs them one by one. Importing this module
puts the project on sys.path, so `import mk3` etc. work.
"""
import contextlib
import io
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = Path(__file__).resolve().parent / "output"  # rendered previews, scratch settings
OUTPUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))

import mk3  # noqa: E402  (needs the path above)

FAKE_PORTS = (12000, 12001)  # fake AbletonOSC: away from the real one on 11000/11001
_results = []


def check(name, got, expected):
    ok = got == expected
    print(("PASS" if ok else "FAIL"), name, "" if ok else f"\n    got      {got!r}\n    expected {expected!r}")
    _results.append(ok)


def finish():
    print("ALL PASS" if all(_results) else f"{_results.count(False)} FAILED")
    sys.exit(0 if all(_results) else 1)


class FakeDevice:
    """Records what the bridge would send to the MK3's lights."""

    def __init__(self):
        self.strip_leds, self.pad_leds, self.button_leds = [0] * 25, [0] * 16, [0] * len(mk3.BUTTON_LEDS)
        self.shows = 0
        self.lights_held = False
        self.frames = []  # light show frames: (strip, pads, buttons)

    set_pad = mk3.MaschineMK3.set_pad
    set_button = mk3.MaschineMK3.set_button

    def show(self):
        self.shows += 1

    def show_buttons(self):
        self.shows += 1

    def show_frame(self, strip, pads, buttons):
        self.frames.append((strip, pads, buttons))

    def button(self, name):
        return self.button_leds[mk3.BUTTON_LEDS.index(name)]

    def lit(self, name):
        """off / dim / bright for an indexed-colour button light."""
        value = self.button(name)
        return "off" if not value else "bright" if value % 4 == 2 else "dim"


class FakeMidi:
    def __init__(self):
        self.sent = []

    def send_message(self, message):
        self.sent.append(list(message))


FAKE_SCREENS = SimpleNamespace(show=lambda *a: None, clear=lambda: None, close=lambda: None, reopen=lambda: None)


def quiet():
    """Swallow what the bridge prints."""
    return contextlib.redirect_stdout(io.StringIO())


def press(name):
    return [mk3.Event("button", name, "press"), mk3.Event("button", name, "release")]


def tap(pad, raw=3000):
    return [mk3.Event("pad", pad, "hit", raw), mk3.Event("pad", pad, "release")]


def still_dashboard(bridge, surface=None):
    """A Dashboard whose render thread is stopped, so tests call draw() themselves. It skips
    the power-on sequence."""
    import mk3_midi
    from mk3_dashboard import Dashboard
    dash = Dashboard(FAKE_SCREENS, bridge, mk3_midi.KNOB_CCS, mk3_midi.ENCODER_CC, surface, boot=False)
    dash.close()  # stops its threads; the fake screens don't mind being cleared
    return dash


def save_sheet(frames, name):
    """Paste (left, right) screen pairs into one preview image under tests/output."""
    from PIL import Image
    sheet = Image.new("RGB", (976, 280 * len(frames)), (70, 70, 70))
    for i, (left, right) in enumerate(frames):
        sheet.paste(left, (0, i * 280))
        sheet.paste(right, (496, i * 280))
    sheet.save(OUTPUT / name)


# --- a sketch of the MK3's lights, for looking at light shows
BACKGROUND, PANEL, OFF = (14, 14, 18), (30, 30, 36), (48, 48, 56)


def light_rgb(value, colored):
    from mk3_screens import COLOR_RGB
    if not value:
        return OFF
    if not colored:
        level = value / 127
        return tuple(round(o + (255 - o) * level) for o in OFF)
    index = value // 4 - 1
    color = (250, 250, 250) if index == 16 else COLOR_RGB[mk3.COLORS[index]]
    return color if value % 4 == 2 else tuple(round(c * 0.35) for c in color)


def sketch(frame, scale=5):
    """A light show frame, (strip, pads, buttons), drawn on a sketch of the MK3."""
    from PIL import Image, ImageDraw
    import mk3_lightshow as show
    image = Image.new("RGB", (round(102 * scale), round(64 * scale)), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((scale, scale, 101 * scale, 63 * scale), 3 * scale, fill=PANEL)
    draw.rectangle((18 * scale, 7 * scale, 80 * scale, 21 * scale), fill=(8, 8, 10))  # the screens
    strip, pads, buttons = frame
    for i, value in enumerate(pads + strip + buttons):
        x, y = show.PLACES[i]
        w, h = (4.2, 2.8) if i < 16 else (0.7, 1.2) if i < 41 else (2.2, 1.2)
        draw.rounded_rectangle(((x - w) * scale, (y - h) * scale, (x + w) * scale, (y + h) * scale),
                               scale * 0.6, fill=light_rgb(value, show.COLORED[i]))
    return image
