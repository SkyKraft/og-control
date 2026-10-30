"""The MK3's screens as a heads-up display, showing what mk3_midi's MidiBridge is doing:
neon on a dotted dark grid, chamfered glass cells, segmented dials and an arc reactor.

Left screen: the pad grid. Hits flash white-hot and throw sparks, a double shockwave that
lights up the grid as it passes, and targeting brackets; hard hits shake both screens,
flash them in the pad's colour and send the shockwave across the screen. Held pads breathe
with pressure; notes the DAW plays back light their pads too. In Scene mode it's Live's
clip grid instead (playing clips pulse on the beat and show the bar going by), in Step
mode the step sequencer. A mode change glitches the screen, a scan beam wipes across and
the pads materialise behind it, and a lock-on banner decodes the mode's name. Right
screen: the arc reactor shows the last hit's velocity, flares with each hit (hard ones
throw lightning) and, with Live playing, clicks round on the beat. Beside it the last note lands with chromatic
aberration; with Live, the transport and the selected track, whose name decodes when it
changes (in Scene mode: a map of the session). Underneath, a timeline scrolls recent
notes over Live's beat grid with a signal trace riding on them (yours rise from the
bottom, the DAW's hang from the top). Along the bottom of both screens, each knob is a
segmented dial right above the physical knob: a MIDI CC, a device parameter, or a mixer
channel with a live level meter.

Power-on (at start, and when the MK3 is plugged back in): ten seconds of the HUD
assembling itself, in time with the startup show's soundtrack. Both screens warm up like a
CRT and targeting reticles wake on the heartbeat; the pads draw themselves in as wire
frames on the arpeggio while the reactor builds itself ring by ring; diagnostics, rings and
readouts slide in with the snares and OG KONTROL decodes; everything charges through the
snare roll, and the screens go dark for a breath. On the drop the core ignites and the
shockwave sweeps across both screens, the pads materialising as it reaches them; the
reactor takes its place, the dials run a self-test sweep and a lock-on banner reports in.
A touch skips straight to the ignition.

Light shows: while one plays on the pads (the built-in one, or the lights dancing to the
Mac's music, see mk3_music), the screens dance too: a spectrum analyser on the left with a
shockwave off every beat, and the reactor pumping to the beat in a ring of the spectrum.

Heat: playing hard and fast heats the HUD up, and it cools over a few seconds. The chrome
goes from arc-reactor cyan through magenta to red, the reactor revs and its heat ring
fills, the signal trace swells and splits into colour ghosts. Past OVERDRIVE the left
header flashes an alert and the reactor crackles with lightning by itself. With Live
playing, the bloom pumps on every beat and the brackets framing each screen pulse.

Frames are drawn at twice the size and scaled down for smooth edges, with a neon bloom
added on top (the backdrop, with the dials' unchanging parts, is cached). A sender thread
takes them to USB while the next one draws, and mk3_screens sends only the rectangle
that changed. Anything reacting to you animates at up to FPS: on the MK3 that's ~50 for a
turning knob, ~25 a screen when hits light up both, where USB (~6-7 MB/s) is the limit.
The idle HUD drifts (a scan beam, turning rings, a pulse along the knob rail) in
AMBIENT_FPS steps, and holds still after STANDBY seconds without input, so a forgotten
dashboard sends nothing.
"""
import colorsys
import contextlib
import functools
import math
import random
import sys
import threading
import time

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import mk3
import mk3_lightshow
from mk3_lightshow import SCORE, SPIRAL
from mk3_live import rgb
from mk3_waveform import Waveforms
from mk3_screens import COLOR_RGB, HEIGHT, WIDTH

FPS = 60               # the cap: in practice, as fast as USB takes the changes (see mk3_screens)
AMBIENT_FPS = 12       # the idle drift: slow enough to cost little
STANDBY = 180          # seconds without input (and Live stopped) before the HUD holds still
SS = 2                 # supersampling: draw at 2x, then scale down
GLOW_SCALE = 0.5       # glows are drawn at half size, blurred and added on top
FLASH_TIME = 0.4       # seconds for a hit's flash to fade
RIPPLE_TIME = 0.6      # a hit's shockwave, sparks and brackets
SPARKS = 9             # sparks from the hardest hit
POP_TIME = 0.35        # the last note landing
BANNER_TIME = 1.5
GLITCH_TIME = 0.22
CASCADE_TIME = 0.5     # pads materialising after a mode change
DECODE_TIME = 0.45     # scrambled text resolving
BEAT_GLOW = 0.35       # seconds a beat's glow lasts
STRIP_FADE = 0.6       # seconds the touch strip bar lingers after the finger leaves
BEAM_PERIOD, BEAM_HEIGHT = 7.0, 50   # the scan beam drifting down both screens
HEADER_Y = 24          # centre line of the header row, under the display button labels
TIMELINE_SPEED = 150   # pixels per second
TIMELINE_LEFT, TIMELINE_RIGHT = 12, 468
TIMELINE_TOP, TIMELINE_BASE = 122, 166
KNOB_EASE = 0.06       # seconds for a knob gauge to catch up with its value
KNOB_Y = 173           # the rail above the knobs
CUT = 6                # chamfered corners on cells
HEAT_TIME = 2.5        # seconds for the heat from playing to cool by ~63%
OVERDRIVE = 0.75       # heat at which the HUD goes into overdrive: red chrome, an alert, lightning
SHAKE_TIME = 0.3       # a hard hit's screen shake
SCAN_SPEED = 1600      # pixels per second: a mode change's scan beam across the pads

# Power-on runs in time with the startup show's soundtrack (mk3_lightshow): the HUD
# assembles through its build-up and the reactor ignites on its drop.
IGNITION = mk3_lightshow.DROP  # the reactor's core lights and its shockwave clears both screens
BREATH = mk3_lightshow.GAP     # the moment of darkness before it
HANDOFF = IGNITION + 0.8       # the reactor is in its place
BOOT_TIME = IGNITION + 1.45    # power-on, until the last dial has swept
SHOCK_SPEED = 1400     # pixels per second
SCREEN_GAP = 40        # pixels between the two screens, for the shockwave crossing
REACTOR_BOOT = (240, 112, 58)  # the reactor's centre and radius while it powers up
NAME = "OG KONTROL"    # the app, as the power-on spells it out

BACKGROUND_TOP, BACKGROUND_BOTTOM = (4, 8, 22), (20, 6, 38)
BLACK = (0, 0, 0)
PANEL = (12, 18, 40)   # glass behind unlit cells
TRACK = (34, 46, 80)   # unlit segments and rails
HUD = (0, 225, 255)    # the HUD's own colour: arc-reactor cyan
HUD_DIM = (50, 120, 160)
TEXT = (235, 250, 255)
DIM_TEXT = (115, 145, 185)
DARK_TEXT = (6, 8, 18)
WHITE = (255, 255, 255)
MAGENTA = (255, 40, 160)
ALERT = (255, 45, 60)  # the chrome in overdrive: Iron Man red
# Themes: the chrome, the colour it heats through and its overdrive alert, then the
# background's top and bottom, the glass, the unlit tracks, the chrome dimmed and dim text.
THEMES = {
    "ARC REACTOR": (HUD, MAGENTA, ALERT, BACKGROUND_TOP, BACKGROUND_BOTTOM, PANEL, TRACK, HUD_DIM, DIM_TEXT),
    "MARK 42": ((255, 190, 40), (255, 110, 30), (255, 30, 40), (14, 4, 4), (42, 8, 6)),
    "MATRIX": ((40, 255, 110), (190, 255, 60), (255, 255, 255), (0, 8, 4), (2, 22, 10)),
    "SYNTHWAVE": ((255, 60, 200), (0, 230, 255), (255, 220, 40), (10, 4, 30), (44, 6, 54)),
    "STEALTH": ((215, 228, 240), (120, 170, 255), (255, 60, 60), (6, 6, 8), (20, 20, 24)),
}


def apply_theme(name):
    """Recolour the HUD (everything drawn from here on) with one of THEMES."""
    global HUD, MAGENTA, ALERT, BACKGROUND_TOP, BACKGROUND_BOTTOM, PANEL, TRACK, HUD_DIM, DIM_TEXT
    colors = THEMES[name]
    HUD, MAGENTA, ALERT, BACKGROUND_TOP, BACKGROUND_BOTTOM = colors[:5]
    if len(colors) > 5:
        PANEL, TRACK, HUD_DIM, DIM_TEXT = colors[5:]
    else:
        PANEL = mix(BACKGROUND_TOP, HUD, 0.06)
        TRACK = mix(mix(BACKGROUND_BOTTOM, (120, 130, 150), 0.3), HUD, 0.08)
        HUD_DIM = mix(BACKGROUND_TOP, HUD, 0.6)
        DIM_TEXT = mix((140, 140, 150), HUD, 0.3)
    backdrop.cache_clear()  # drawn in the old colours
    beam.cache_clear()


VISUALS = ("spectrum", "scope", "tunnel", "particles")  # the left screen while dancing to music
VISUAL_BEATS = 32      # beats on each
BEAT_MEMORY_DANCE = 1.0  # seconds a Groove remembers hits for (mk3_music.BEAT_MEMORY)

MODE_COLORS = {"drums": (255, 45, 145), "keyboard": (0, 230, 255), "chords": (255, 170, 30),
               "session": (90, 255, 110), "step": (185, 90, 255)}
PLAY_COLOR, REC_COLOR, METRO_COLOR = (40, 255, 140), (255, 40, 80), (255, 210, 40)

FONT_DIR = "C:/Windows/Fonts/" if sys.platform == "win32" else "/System/Library/Fonts/"
FONTS = {  # face: (file, index, variation)
    "display": ("Supplemental/Krungthep.ttf", 0, None),        # wide and square: titles, notes
    "bold": ("Supplemental/DIN Alternate Bold.ttf", 0, None),  # labels and numbers
    "narrow": ("Supplemental/DIN Condensed Bold.ttf", 0, None),  # long names
    "mono": ("SFNSMono.ttf", 0, "Semibold"),                   # HUD captions
}
FALLBACK = {"display": 8, "bold": 2, "narrow": 2, "mono": 5}  # Avenir Next faces, if one is missing
FALLBACK_FILE = "Avenir Next.ttc"
if sys.platform == "win32":  # the closest Windows has
    FONTS = {"display": ("ariblk.ttf", 0, None), "bold": ("bahnschrift.ttf", 0, "Bold"),
             "narrow": ("bahnschrift.ttf", 0, "Bold Condensed"), "mono": ("consolab.ttf", 0, None)}
    FALLBACK = {"display": 0, "bold": 0, "narrow": 0, "mono": 0}
    FALLBACK_FILE = "segoeuib.ttf"
GLYPHS = "ABCDEFGHKLMNPRSTUVXYZ0123456789#%&<>/="


@functools.lru_cache(maxsize=None)
def font(face, size):
    file, index, variation = FONTS[face]
    try:
        loaded = ImageFont.truetype(FONT_DIR + file, size, index=index)
    except OSError:
        try:
            return ImageFont.truetype(FONT_DIR + FALLBACK_FILE, size, index=FALLBACK[face])
        except OSError:  # no such font: Pillow's own font
            return ImageFont.load_default(size=size)
    if variation:
        with contextlib.suppress(OSError, ValueError):
            loaded.set_variation_by_name(variation)
    return loaded


def mix(a, b, t):
    """Blend colour a towards b by t (0-1)."""
    t = min(1.0, max(0.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


@functools.lru_cache(maxsize=256)
def neon(color):
    """`color` lit like a tube: a little more saturated, at full brightness."""
    low = 0.3 * min(color)
    peak = max(color) - low or 1
    return tuple(min(255, round((v - low) * 255 / peak)) for v in color)


def ink_on(fill, light=WHITE):
    """Readable text colour on top of `fill`."""
    return DARK_TEXT if 0.299 * fill[0] + 0.587 * fill[1] + 0.114 * fill[2] > 150 else light


def clamp(t):
    return min(1.0, max(0.0, t))


def ease_out(t):
    return 1 - (1 - clamp(t)) ** 3


def ease_in(t):
    return clamp(t) ** 3


def ease_in_out(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_back(t):
    """Overshoots a little, then settles."""
    t = clamp(t) - 1
    return 1 + 2.7 * t ** 3 + 1.7 * t ** 2


def approach(value, target, dt, seconds):
    """Move value towards target, covering ~63% of the gap every `seconds`."""
    return value + (target - value) * (1 - math.exp(-dt / seconds))


def flash_level(flashes, pad, now):
    start, strength = flashes.get(pad, (0.0, 0.0))
    return strength * math.exp(-3 * (now - start) / FLASH_TIME) if now - start < FLASH_TIME else 0.0


def decode(text, t, now):
    """`text` resolving left to right out of flickering glyphs as t goes 0-1."""
    if t >= 1:
        return text
    solved = int(len(text) * max(t, 0.0))
    rng = random.Random(int(now * 24))
    return "".join(ch if i < solved or ch == " " else rng.choice(GLYPHS) for i, ch in enumerate(text))


def chamfer(box, cut=CUT):
    """The corners of `box` with its top-left and bottom-right corners cut off."""
    x0, y0, x1, y1 = box
    cut = min(cut, (x1 - x0) / 2, (y1 - y0) / 2)
    return [(x0 + cut, y0), (x1, y0), (x1, y1 - cut), (x1 - cut, y1), (x0, y1), (x0, y0 + cut)]


def pad_box(pad):
    row, col = divmod(pad, 4)
    x, y = 12 + col * 116, 37 + row * 34
    return x, y, x + 108, y + 30


@functools.lru_cache(maxsize=512)
def _dance_color(step):
    r, g, b = colorsys.hsv_to_rgb(step / 64, 0.85, 1.0)
    return round(r * 255), round(g * 255), round(b * 255)


def dance_color(hue):
    """A light show colour for a hue 0-16 (round the MK3's colours), as RGB."""
    return _dance_color(round(hue * 4) % 64)


def hud_color(heat):
    """The HUD's chrome as it heats up (0-1): arc-reactor cyan, through magenta, to alert red."""
    return mix(HUD, MAGENTA, 2 * heat) if heat < 0.5 else mix(MAGENTA, ALERT, 2 * heat - 1)


def lightning(rng, x, y, angle, start, end, kinks=6):
    """A jagged bolt along `angle` from `start` to `end` pixels out from (x, y)."""
    dx, dy = math.cos(angle), math.sin(angle)
    points = []
    for i in range(kinks + 1):
        d = start + (end - start) * i / kinks
        off = rng.uniform(-1, 1) * (end - start) * 0.15 if 0 < i < kinks else 0
        points.append((x + dx * d - dy * off, y + dy * d + dx * off))
    return points


DOTS = np.array([(x, y) for y in range(10, HEIGHT, 20) for x in range(10, WIDTH, 20)], dtype=float)  # the grid


def dial_place(i, live_style):
    """Centre x, y and radius of the dial over a screen's knob i (0-3)."""
    return (60 + i * 120, *((219, 20) if live_style else (220, 25)))


def draw_dial_base(c, cx, cy, r, tint, width=4):
    """A dial's unchanging parts: ticks outside, and its 27 segments over 270° unlit."""
    bg = mix(BACKGROUND_TOP, BACKGROUND_BOTTOM, cy / HEIGHT)
    for j in range(11):
        a = math.radians(135 + 27 * j)
        r1 = r + (8 if j % 5 == 0 else 6)
        c.line([(cx + (r + 4) * math.cos(a), cy + (r + 4) * math.sin(a)), (cx + r1 * math.cos(a), cy + r1 * math.sin(a))],
               mix(bg, tint, 0.5 if j % 5 == 0 else 0.25), 1)
    for j in range(27):
        c.arc((cx - r, cy - r, cx + r, cy + r), 135 + 10 * j, 142 + 10 * j, TRACK, width)


@functools.lru_cache(maxsize=None)
def backdrop(tint=HUD, live_dials=False):
    """The background: a vertical gradient with faint scanlines (each row one colour, so it
    compresses well) under a dot grid in `tint`, with a cross on every fourth dot; then the
    rail above the knobs and the dials' unchanging parts, so frames needn't draw them."""
    column = Image.new("RGB", (1, HEIGHT * SS))
    for y in range(HEIGHT * SS):
        shade = mix(BACKGROUND_TOP, BACKGROUND_BOTTOM, y / (HEIGHT * SS - 1))
        column.putpixel((0, y), mix(shade, BLACK, 0.25) if y // SS % 2 else shade)
    image = column.resize((WIDTH * SS, HEIGHT * SS), Image.NEAREST)
    c = Canvas(image, SS)
    for x, y in DOTS.tolist():
        base = mix(BACKGROUND_TOP, BACKGROUND_BOTTOM, y / HEIGHT)
        if x % 80 == 10 and y % 80 == 10:
            c.rect((x - 3, y - 0.5, x + 3, y + 0.5), fill=mix(base, tint, 0.22))
            c.rect((x - 0.5, y - 3, x + 0.5, y + 3), fill=mix(base, tint, 0.22))
        else:
            c.rect((x - 0.5, y - 0.5, x + 0.5, y + 0.5), fill=mix(base, tint, 0.18))
    c.rect((0, KNOB_Y, WIDTH, KNOB_Y + 1), fill=mix(BACKGROUND_BOTTOM, tint, 0.22))
    for i in range(4):
        cx, cy, r = dial_place(i, live_dials)
        c.polygon([(cx - 26, KNOB_Y), (cx + 26, KNOB_Y), (cx + 22, KNOB_Y + 3), (cx - 22, KNOB_Y + 3)],
                  fill=mix(BACKGROUND_BOTTOM, tint, 0.45))  # a notch over each knob
        draw_dial_base(c, cx, cy, r, tint)
    return image


@functools.lru_cache(maxsize=None)
def beam(tint=HUD):
    """The scan beam: a faint trail ending in a brighter leading edge."""
    column = Image.new("RGB", (1, BEAM_HEIGHT * SS))
    for y in range(BEAM_HEIGHT * SS):
        u = y / (BEAM_HEIGHT * SS - 1)
        column.putpixel((0, y), mix(BLACK, tint, 0.25 if u > 0.97 else 0.11 * u ** 3))
    return column.resize((WIDTH * SS, BEAM_HEIGHT * SS), Image.NEAREST)


@functools.lru_cache(maxsize=32)
def bloom_levels(gain):
    """The bloom's levels: its faintest edge cut (flat areas compress), the rest times `gain`."""
    return [0 if v < 12 else min(255, round(v * gain)) for v in range(256)] * 3


def bloom(glow, gain=1.0):
    """Neon bloom from the glow layer: a tight halo plus a wide haze, at the glow's size."""
    tight = glow.filter(ImageFilter.GaussianBlur(2))
    wide = glow.reduce(2).filter(ImageFilter.GaussianBlur(4)).resize(glow.size, Image.BILINEAR)
    return ImageChops.add(tight, wide).point(bloom_levels(round(gain, 1)))


def glitch(frame, amount, now):
    """An RGB split and a few sheared slices, `amount` 0-1. Works at any scale."""
    scale = frame.width / WIDTH
    rng = random.Random(int(now * 60))
    shift = round((1 + 5 * amount) * scale)
    r, g, b = frame.split()
    frame = Image.merge("RGB", (ImageChops.offset(r, shift, 0), g, ImageChops.offset(b, -shift, 0)))
    for _ in range(round(2 + 6 * amount)):
        y = round(rng.randrange(HEIGHT - 2) * scale)
        box = (0, y, frame.width, min(frame.height, y + round(rng.randrange(2, 14) * scale)))
        frame.paste(ImageChops.offset(frame.crop(box), round(rng.uniform(-30, 30) * amount * scale), 0), box[:2])
    return frame


def power_on(frame, t):
    """A CRT warming up (t 0-1): a line of light across the middle that opens into the picture."""
    if t >= 1:
        return frame
    out = Image.new("RGB", frame.size)
    if t <= 0:
        return out
    (w, h), s = frame.size, frame.width / WIDTH
    draw, mid = ImageDraw.Draw(out), h // 2
    opening = ease_out((t - 0.35) / 0.65)
    if opening <= 0:
        half = w / 2 * ease_out(t / 0.35)
        draw.rectangle((w / 2 - half, mid - s, w / 2 + half, mid + s - 1), fill=mix(HUD, WHITE, 0.6))
        return out
    top, bottom = round(mid - max(s, mid * opening)), round(mid + max(s, mid * opening))
    out.paste(frame.crop((0, top, w, bottom)), (0, top))
    edge = mix(BLACK, mix(HUD, WHITE, 0.5), 1 - opening)
    draw.rectangle((0, top, w, top + 2 * s - 1), fill=edge)
    draw.rectangle((0, bottom - 2 * s, w, bottom - 1), fill=edge)
    return out


class Canvas:
    """ImageDraw taking screen coordinates, on an image `scale` times the screen size."""

    def __init__(self, image, scale):
        self.image = image
        self.draw = ImageDraw.Draw(image)
        self.scale = scale
        self.used = False

    def _px(self, values):
        self.used = True
        return [v * self.scale for v in values]

    def _width(self, width):
        return max(1, round(width * self.scale))

    def rect(self, box, fill=None, outline=None, width=1, radius=0):
        box = self._px(box)
        if radius:
            self.draw.rounded_rectangle(box, radius * self.scale, fill, outline, self._width(width))
        else:
            self.draw.rectangle(box, fill, outline, self._width(width))

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.draw.ellipse(self._px(box), fill, outline, self._width(width))

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.ellipse((cx - r, cy - r, cx + r, cy + r), fill, outline, width)

    def arc(self, box, start, end, fill, width):
        self.draw.arc(self._px(box), start, end, fill, self._width(width))

    def polygon(self, points, fill=None, outline=None, width=1):
        self.draw.polygon(self._px([v for point in points for v in point]), fill, outline, self._width(width))

    def line(self, points, fill, width=1):
        self.draw.line(self._px([v for point in points for v in point]), fill, self._width(width), joint="curve")

    def brackets(self, box, length, fill, width=1.5):
        """Targeting corners around `box`."""
        x0, y0, x1, y1 = box
        for x, y, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            self.line([(x + dx * length, y), (x, y), (x, y + dy * length)], fill, width)

    def text(self, xy, text, face, size, fill, anchor="la"):
        self.draw.text(self._px(xy), text, fill=fill, font=font(face, round(size * self.scale)), anchor=anchor)

    def text_width(self, text, face, size):
        return self.draw.textlength(text, font=font(face, round(size * self.scale))) / self.scale

    def fit(self, text, face, size, width):
        """`text`, shortened with an ellipsis if it's wider than `width`."""
        if self.text_width(text, face, size) <= width:
            return text
        while text and self.text_width(text + "…", face, size) > width:
            text = text[:-1]
        return text + "…"


class Dashboard:
    def __init__(self, screens, bridge, knob_ccs, encoder_cc, surface=None, mirror=None, boot=True):
        self.screens = screens
        self.mirror = mirror          # called with (screen, image at 2x) for every frame: the app's window
        self.bridge = bridge
        self.knob_ccs = knob_ccs
        self.encoder_cc = encoder_cc
        self.surface = surface        # LiveSurface, if Ableton might connect
        self.live = surface.live if surface else None
        self.lock = threading.Lock()  # guards flashes, ripples and marks
        self.flashes = {}             # pad -> (start, strength 0-1)
        self.ripples = []             # (start, pad, strength)
        self.marks = []               # timeline: (time, colour, strength, from the DAW)
        self.pressure = [0.0] * 16
        self.touched = set()          # knobs 1-8 with a finger on them
        self.knob_shown = [0.0] * 8   # gauge positions, easing towards the real values
        self.touch_glow = [0.0] * 8
        self.pop_start = 0.0
        self.strip_seen = 0.0         # last time the touch strip moved
        self.banners = [None, None]   # per screen: (start, title, detail, colour)
        self.glitches = [(-1.0, 0.0)] * 2  # per screen: (start, strength 0-1)
        self.shakes = [(-1.0, 0.0)] * 2    # per screen: (start, pixels)
        self.energy = (0.0, 0.0)      # (heat, when): how hard you're playing, cooling over HEAT_TIME
        self.overdrive = False
        self.hud, self.hud_dim = HUD, HUD_DIM  # the chrome's colour this frame: it heats up
        self.heat_now = 0.0
        self.spin = 0.0               # the reactor's angle while Live isn't playing
        self.boot_start = -BOOT_TIME
        self.cascade_start = -CASCADE_TIME  # pads materialising...
        self.cascade_origin = None    # ...from a point (the shockwave), or diagonally
        self.mode_seen = None
        self.live_seen = None
        self.track_seen = None
        self.track_change = -DECODE_TIME
        self.window = None            # the session map's 4x4 frame, easing after the pads
        self.window_target = None
        self.last_input = time.monotonic()
        self.ambient_was = True
        self.last_draw = [time.monotonic()] * 2
        self.dirty = [True, True]
        self.groove = None            # a function of now giving an mk3_music.Groove while a light show plays
        self.dance_peaks = [0.0] * 16 # the spectrum's falling peak caps
        self.dance_spin = 0.0
        self.dance_dropped = False    # the current drop has shaken the screens
        self.tunnel, self.tunnel_at = 0.0, None  # how far down the tunnel, and when
        self.theme = "ARC REACTOR"    # the one in use; the bridge's theme says which is wanted
        self.notice_seen = None       # the bridge's last announcement shown
        self.now_playing = None       # a function giving the mk3_nowplaying.Track playing, or None
        self.art = (None, None)       # (track, its album art at drawing size)
        self.waveforms = Waveforms(lambda: self.refresh(1))  # Live's audio clips, for the clip view
        if boot:
            self.power_up(time.monotonic())
        self.wake = threading.Event()
        self.running = True
        self.outbox = [None, None]    # per screen: a drawn frame the sender hasn't taken yet
        self.handover = threading.Condition()  # guards outbox and unplugged
        self.unplugged = False        # the sender lost the screens: the render loop gets them back
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.sender = threading.Thread(target=self._send, daemon=True)
        self.thread.start()
        self.sender.start()

    @property
    def connected(self):
        return self.live is not None and self.live.connected

    def power_up(self, now):
        """Play the power-on sequence from `now`; None cuts one short."""
        if now is None:
            self.boot_start, self.cascade_start = -BOOT_TIME, -CASCADE_TIME
            self.banners[0] = None
            self.glitches = [(-1.0, 0.0)] * 2
            self.shakes = [(-1.0, 0.0)] * 2
            self.dirty = [True, True]
            return
        self.boot_start = now
        self.cascade_start, self.cascade_origin = now + IGNITION, (REACTOR_BOOT[0] + WIDTH + SCREEN_GAP, REACTOR_BOOT[1])
        self.glitches = [(now + IGNITION + 0.22, 1.0), (now + IGNITION, 1.0)]
        self.shakes = [(now + IGNITION + 0.22, 4.0), (now + IGNITION, 6.0)]
        self.track_change = now + HANDOFF - 0.3
        mode = self.bridge.mode
        self.banners[0] = (now + IGNITION + 0.55, f"{NAME} ONLINE", f"{mode} mode  /  {self.bridge.mode_detail()}".upper(), HUD)
        self.dirty = [True, True]

    def heat(self, now):
        """How hard you've been playing: 0 up to 1.5, cooling over HEAT_TIME."""
        level, since = self.energy
        return level * math.exp(-(now - since) / HEAT_TIME)

    def _heat_up(self, now, amount):
        self.energy = (min(1.5, self.heat(now) + amount), now)

    # --- input, from the MIDI thread

    def handle(self, ev):
        now = time.monotonic()
        if ev.kind == "status":
            return
        self.last_input = now
        if 0.6 < now - self.boot_start < IGNITION - 0.05:
            self.power_up(now - IGNITION + 0.05)  # a touch skips the power-on to the ignition
        if ev.kind == "pad":
            pad = ev.target
            if ev.action == "hit":
                strength = self.bridge.pad_velocity[pad] / 127
                with self.lock:
                    self.flashes[pad] = (now, strength)
                    self.ripples.append((now, pad, strength))
                    self.marks.append((now, neon(COLOR_RGB[self.bridge.pad_color(pad)]), strength, False))
                self._heat_up(now, 0.12 * strength)
                if strength > 0.85:  # hard hits shake both screens (every pixel moves: whole frames to send)
                    kick = 2 + 4 * (strength - 0.85) / 0.15
                    self.shakes = [(now, kick), (now, 0.6 * kick)]
                if strength > 0.92:
                    self.glitches[0] = (now, 0.35)
                self.pressure[pad] = 0.0
                if self.bridge.mode not in ("session", "step"):
                    self.pop_start = now
                self.refresh(0, 1)
            else:
                self.pressure[pad] = ev.value / 4095 if ev.action == "pressure" else 0.0
                self.refresh(0)
        elif ev.kind == "knob":
            self.refresh(0 if ev.target <= 4 else 1)
        elif ev.kind == "touch" and ev.target.startswith("knob_"):
            knob = int(ev.target.split("_")[1])
            if ev.action == "press":
                self.touched.add(knob)
            else:
                self.touched.discard(knob)
            self.refresh(0 if knob <= 4 else 1)
        elif ev.kind == "encoder":
            self.refresh(1)
        elif ev.kind == "strip":
            self.strip_seen = now
            self.refresh(1)
        elif ev.kind == "button":
            self.refresh(0, 1)

    def retrigger(self, pad, velocity):
        """A Note Repeat hit: a flash and a timeline mark, without a ripple."""
        now = self.last_input = time.monotonic()
        with self.lock:
            self.flashes[pad] = (now, 0.6 * velocity / 127)
            self.marks.append((now, neon(COLOR_RGB[self.bridge.pad_color(pad)]), velocity / 127, False))
        self._heat_up(now, 0.06 * velocity / 127)  # rolls heat it up fast
        self.refresh(0, 1)

    def midi(self, message):
        """Flash pads and mark the timeline for notes the DAW plays back to us."""
        if len(message) > 2 and message[0] & 0xF0 == 0x90 and message[2]:
            now, strength = time.monotonic(), message[2] / 127
            self.last_input = now
            pads = [pad for pad in range(16) if self.bridge.pad_notes(pad)[:1] == [message[1]]]
            color = neon(COLOR_RGB[self.bridge.pad_color(pads[0])]) if pads else DIM_TEXT
            with self.lock:
                for pad in pads:
                    self.flashes[pad] = (now, 0.7 * strength)
                self.marks.append((now, color, strength, True))
            self._heat_up(now, 0.03 * strength)  # busy music warms it, but only you take it to overdrive
        self.refresh(0, 1)

    def live_changed(self, changes):
        """Redraw for changes in Live. Meters only matter when the knobs show the mixer, and
        the step playhead only to the step grid."""
        if "playhead" in changes and self.bridge.mode == "step":
            self.refresh(0)
        if changes - {"meters", "playhead"} or ("meters" in changes and self.surface.knob_mode == "mixer"):
            self.refresh(0, 1)

    def refresh(self, *screens):
        for screen in screens:
            self.dirty[screen] = True
        self.wake.set()

    def close(self):
        self.running = False
        self.wake.set()
        with self.handover:
            self.handover.notify_all()
        self.thread.join()
        self.sender.join()
        try:
            self.screens.clear()
        except OSError:
            pass  # unplugged
        self.screens.close()

    # --- render loop

    def _run(self):
        """Draw the screens that changed or are mid-animation at up to FPS, the idle drift at
        AMBIENT_FPS, and nothing in standby. The sender thread takes frames to USB, so one
        draws while the last is on its way; a screen whose last frame hasn't gone yet waits."""
        while self.running:
            if self.unplugged:
                self._wait_for_screens()
                continue
            now = time.monotonic()
            self._notice_changes(now)
            ambient = self._ambient(now)
            if ambient != self.ambient_was:  # in or out of standby: a frame with or without the drift
                self.ambient_was = ambient
                self.dirty = [True, True]
            wait = None  # until the next screen is due; None: until woken (input, or the sender)
            for screen in (0, 1):
                if self.dirty[screen] or self._animating(screen, now):
                    due = self.last_draw[screen] + 1 / FPS
                elif ambient:
                    due = self.last_draw[screen] + 1 / AMBIENT_FPS
                else:
                    continue
                if self.outbox[screen] is not None:
                    continue  # its last frame is still waiting for USB: the sender wakes us when it's taken
                if due > now:
                    wait = due - now if wait is None else min(wait, due - now)
                    continue
                self.dirty[screen] = False
                frame = self.draw(screen, time.monotonic())
                with self.handover:
                    self.outbox[screen] = frame
                    self.handover.notify()
                wait = 0
            if wait is None and self.groove:
                wait = 0.25  # a light show may start: look again soon
            if wait != 0:
                self.wake.wait(wait)
            self.wake.clear()

    def _send(self):
        """Take drawn frames to the screens as fast as USB carries them, the two in turn."""
        turn = 0
        while True:
            with self.handover:
                while self.running and (self.unplugged or all(frame is None for frame in self.outbox)):
                    self.handover.wait()
                if not self.running:
                    return
                screen = turn if self.outbox[turn] is not None else 1 - turn
                frame, self.outbox[screen] = self.outbox[screen], None
            turn = 1 - screen
            self.wake.set()  # that screen can draw its next frame
            try:
                self.screens.show(screen, frame)
            except OSError:  # unplugged: the render loop waits for the MK3 to come back
                with self.handover:
                    self.unplugged, self.outbox = True, [None, None]
                self.wake.set()

    def _wait_for_screens(self):
        while self.running:
            time.sleep(1)
            try:
                self.screens.reopen()
            except OSError:
                continue
            self.power_up(time.monotonic())
            with self.handover:
                self.unplugged = False
                self.handover.notify()
            return

    def _notice_changes(self, now):
        """Banners and glitches for a new pad mode, Live (dis)connecting, going into
        overdrive or the bridge announcing something (a sample taken, a file saved...), and
        the track name decoding when another track is selected."""
        notice = getattr(self.bridge, "notice", None)
        if notice and notice != self.notice_seen:
            self.notice_seen = notice
            self.banners[1] = (now, notice[1], notice[2], HUD)
            self.glitches[1] = (now, 0.6)
            self.refresh(1)
        heat = self.heat(now)
        if heat > OVERDRIVE if not self.overdrive else heat < OVERDRIVE - 0.2:
            self.overdrive = not self.overdrive
            if self.overdrive:
                self.glitches = [(now, 0.6), (now, 0.6)]
            self.refresh(0, 1)
        mode = self.bridge.mode
        if self.mode_seen is not None and mode != self.mode_seen:
            self.banners[0] = (now, mode.upper(), self.bridge.mode_detail().upper(), MODE_COLORS[mode])
            self.glitches[0] = (now, 1.0)
            self.cascade_start, self.cascade_origin = now + 0.05, None
            self.refresh(0)
        self.mode_seen = mode
        connected = self.connected
        if self.live_seen is not None and connected != self.live_seen:
            start = max(now, self.boot_start + BOOT_TIME)
            if connected:
                self.banners[1] = (start, "LIVE LINKED", "ABLETON LIVE  /  ABLETONOSC", PLAY_COLOR)
            else:
                self.banners[1] = (start, "LINK LOST", "WAITING FOR ABLETON", REC_COLOR)
            self.glitches[1] = (start, 1.0)
            self.refresh(1)
        self.live_seen = connected
        track = self.live.selected_track if connected else None
        if track != self.track_seen:
            if track is not None and self.track_seen is not None:
                self.track_change = now
            self.track_seen = track
            self.refresh(1)

    def _ambient(self, now):
        return now - self.last_input < STANDBY or bool(self.connected and self.live.playing)

    @staticmethod
    def _tick(now):
        """`now` in AMBIENT_FPS steps: the idle drift moves only that often, even when a busy
        screen draws faster, so it doesn't add to every frame's changes."""
        return math.floor(now * AMBIENT_FPS) / AMBIENT_FPS

    def _animating(self, screen, now):
        with self.lock:
            self.flashes = {pad: f for pad, f in self.flashes.items() if now - f[0] < FLASH_TIME}
            self.ripples = [r for r in self.ripples if now - r[0] < RIPPLE_TIME]
            lifetime = (TIMELINE_RIGHT - TIMELINE_LEFT) / TIMELINE_SPEED
            self.marks = [m for m in self.marks if now - m[0] < lifetime]
            busy = bool(self.flashes or self.ripples) if screen == 0 else bool(self.marks)
        live = self.live if self.connected else None
        banner = self.banners[screen]
        busy = busy or now - self.boot_start < BOOT_TIME
        busy = busy or bool(self.groove and self.groove(now))
        busy = busy or bool(getattr(self.bridge, "game", None) and self.bridge.game.active)
        busy = busy or bool(banner and now - banner[0] < BANNER_TIME)
        busy = busy or now - self.glitches[screen][0] < GLITCH_TIME or now - self.shakes[screen][0] < SHAKE_TIME
        if screen == 0:
            busy = busy or now - self.cascade_start < CASCADE_TIME
            b = self.bridge  # the header's live pills: the looper's count, a bounce's time, a stutter
            busy = busy or (hasattr(b, "looper") and (b.looper.state != "empty" or b.bounce_start is not None
                                                     or "macro" in b.buttons_down))
            if live and self.bridge.mode == "session":
                waiting = any(t.fired_slot >= 0 and t.fired_slot != t.playing_slot for t in live.tracks)
                busy = busy or waiting or live.playing  # playing clips show the bar going by
            knobs = range(4)
        else:
            feedback = self.bridge.feedback
            busy = busy or now - self.pop_start < POP_TIME * 2 or feedback.get("play") or feedback.get("rec")
            busy = busy or bool(live and live.playing)  # the beat grid scrolls
            busy = busy or now - self.strip_seen < STRIP_FADE + 0.05
            busy = busy or now - self.track_change < DECODE_TIME
            busy = busy or (self.window is not None and self.window_target is not None
                            and math.dist(self.window, self.window_target) > 0.3)
            knobs = range(4, 8)
        return busy or any(self._knob_moving(k) for k in knobs)

    def _knob_moving(self, k):
        fraction = self._knob_view(k)[2]
        touch = 1.0 if k + 1 in self.touched else 0.0
        return (touch or abs(self.knob_shown[k] - 127 * (fraction or 0)) > 0.2
                or abs(self.touch_glow[k] - touch) > 0.01)  # a touched dial's ring spins

    # --- drawing

    def draw(self, screen, now):
        if getattr(self.bridge, "theme", self.theme) != self.theme:
            self._change_theme(self.bridge.theme, now)
        dt, self.last_draw[screen] = now - self.last_draw[screen], now
        heat = self.heat_now = round(clamp(self.heat(now)) * 16) / 16  # in steps: between them, frames stay the same
        self.hud = hud_color(heat)
        self.hud_dim = mix(BACKGROUND_TOP, self.hud, 0.6)
        tint = hud_color(round(heat * 4) / 4)  # the background follows in steps, so it can be cached
        image = backdrop(tint, self._knob_view(4 * screen)[4]).copy()
        if self._ambient(now):
            self._draw_beam(image, self._tick(now), tint)
        glow = Image.new("RGB", (round(WIDTH * GLOW_SCALE), round(HEIGHT * GLOW_SCALE)))
        c, g = Canvas(image, SS), Canvas(glow, GLOW_SCALE)
        with self.lock:
            flashes, ripples, marks = dict(self.flashes), list(self.ripples), list(self.marks)
        live = self.live if self.connected else None
        beat = max(0.0, 1 - (now - live.beat_at) / BEAT_GLOW) if live and live.playing else 0.0
        groove = self.groove(now) if self.groove else None
        if groove:
            beat = max(beat, groove.pulse(0.2))
        self._draw_frame(c, g, max(beat, 0.7 * heat))
        game = getattr(self.bridge, "game", None)
        if game and game.active:
            self._draw_game(c, g, screen, now, game)
            self._draw_knobs(c, g, range(4 * screen, 4 * screen + 4), dt, now)
        elif groove:  # a light show: the screens dance along
            self._draw_dance(c, g, screen, now, dt, groove)
            self._draw_knobs(c, g, range(4 * screen, 4 * screen + 4), dt, now)
        elif screen == 0:
            self._draw_labels(c, g, screen)
            self._draw_mode_header(c, g, now)
            if self.bridge.mode == "session":
                self._draw_clips(c, g, now, flashes)
            elif self.bridge.mode == "step":
                self._draw_steps(c, g, now, flashes)
            else:
                self._draw_pads(c, g, now, flashes)
            self._draw_scan(c, g, now)
            self._draw_ripples(c, g, now, ripples)
            self._draw_knobs(c, g, range(4), dt, now)
        else:
            self._draw_labels(c, g, screen)
            self.spin += dt * (20 + 220 * heat)  # the reactor revs up with the heat
            if self.connected:
                self._draw_live_header(c, g, now)
                if self.bridge.mode == "session":
                    self._draw_overview(c, g, now, dt)
                else:
                    self._draw_track(c, g, now)
            else:
                self._draw_transport_header(c, g, now)
                self._draw_last_note(c, g, now)
            self._draw_strip(c, g, now)
            if self.connected and self.live.clip_key and self.live.clip(*self.live.clip_key) is not None:
                self._draw_clip(c, g, now)
            else:
                self._draw_timeline(c, g, now, marks)
            self._draw_knobs(c, g, range(4, 8), dt, now)
        self._draw_banner(c, g, now, screen)
        boot = now - self.boot_start
        if boot < BOOT_TIME:
            self._draw_boot(c, g, screen, now, boot)
        frame = image.reduce(SS)
        if g.used:
            halo = bloom(glow, 1 + 0.6 * beat + 0.4 * heat)  # the glow pumps on the beat
            frame = ImageChops.add(frame, halo.resize((WIDTH, HEIGHT), Image.BILINEAR))
            if self.mirror:
                image = ImageChops.add(image, halo.resize(image.size, Image.BILINEAR))
        if self.mirror:
            self.mirror(screen, self._effects(image, screen, now, boot))
        return self._effects(frame, screen, now, boot)

    def _change_theme(self, name, now):
        """Recolour, with a glitch on both screens and a banner naming the theme."""
        self.theme = name
        apply_theme(name)
        self.glitches = [(now, 0.9), (now, 0.9)]
        self.banners[0] = (now, name, "THEME  /  SETTINGS FOR THE NEXT", HUD)
        self.dirty = [True, True]

    def _effects(self, frame, screen, now, boot):
        """Whole-frame effects: a glitch, a shake, the CRT power-on."""
        start, strength = self.glitches[screen]
        if 0 <= now - start < GLITCH_TIME:
            frame = glitch(frame, strength * (1 - (now - start) / GLITCH_TIME), now)
        start, kick = self.shakes[screen]
        if 0 <= now - start < SHAKE_TIME:
            t, scale = now - start, frame.width / WIDTH
            kick *= (1 - t / SHAKE_TIME) ** 2 * scale
            offset = (round(kick * math.sin(t * 90)), round(0.6 * kick * math.cos(t * 70)))
            if any(offset):
                shaken = Image.new("RGB", frame.size)
                shaken.paste(frame, offset)
                frame = shaken
        if boot < 0.6:
            frame = power_on(frame, (boot - 0.1 * screen) / 0.45)
        return frame

    def _draw_beam(self, image, now, tint):
        """The scan beam: the same on both screens, so it sweeps the whole MK3."""
        lead = (now % BEAM_PERIOD) / BEAM_PERIOD * (HEIGHT + BEAM_HEIGHT)
        top = round((lead - BEAM_HEIGHT) * SS)
        y0, y1 = max(0, top), min(HEIGHT * SS, top + BEAM_HEIGHT * SS)
        if y1 > y0:
            region = (0, y0, WIDTH * SS, y1)
            image.paste(ImageChops.add(image.crop(region), beam(tint).crop((0, y0 - top, WIDTH * SS, y1 - top))), region[:2])

    def _draw_frame(self, c, g, pulse):
        """Brackets in the screen's corners, pulsing (0-1) with Live's beat and the heat."""
        c.brackets((1.5, 1.5, WIDTH - 1.5, HEIGHT - 1.5), 12, mix(BACKGROUND_TOP, self.hud, 0.35 + 0.65 * pulse), 1.5)
        if pulse > 0.05:
            g.brackets((2, 2, WIDTH - 2, HEIGHT - 2), 16, mix(BLACK, self.hud, pulse), 4)

    def _draw_scan(self, c, g, now):
        """After a mode change, a scan beam wiping across the pads as they materialise."""
        x = (now - self.cascade_start) * SCAN_SPEED
        if self.cascade_origin or not 0 <= x < WIDTH + 40:
            return
        color = MODE_COLORS[self.bridge.mode]
        for j in range(1, 6):  # a trail
            c.rect((x - 1 - 6 * j, 34, x - 6 * j, KNOB_Y - 3), fill=mix(BACKGROUND_TOP, color, 0.6 - 0.1 * j))
        c.rect((x - 1, 34, x + 1, KNOB_Y - 3), fill=mix(color, WHITE, 0.7))
        g.rect((x - 26, 34, x + 2, KNOB_Y - 3), fill=mix(BLACK, color, 0.55))
        g.rect((x - 2, 30, x + 3, KNOB_Y), fill=WHITE)

    def _cell(self, c, g, box, fill, outline, appear=1.0, glow=0.0, glow_color=WHITE, width=1.5):
        """A chamfered glass cell. While `appear` < 1 it unfolds from its centre line, edges white-hot."""
        if appear < 1:
            x0, y0, x1, y1 = box
            half, cx = (x1 - x0) / 2 * ease_out(appear), (x0 + x1) / 2
            box = (cx - half, y0, cx + half, y1)
            fill, outline = mix(WHITE, fill, 0.35 + 0.65 * appear), mix(WHITE, outline, appear)
            glow, glow_color = max(glow, 0.5 * (1 - appear)), WHITE if glow < 0.5 * (1 - appear) else glow_color
        points = chamfer(box)
        c.polygon(points, fill=fill, outline=outline, width=width)
        if glow > 0.02:
            g.polygon(points, fill=mix(BLACK, glow_color, glow))

    def _appear(self, pad, now):
        """How far a pad has materialised (0-1): as the scan beam passes it after a mode
        change, or as the power-on shockwave reaches it."""
        x0, y0, x1, y1 = pad_box(pad)
        if self.cascade_origin:
            delay = math.dist(((x0 + x1) / 2, (y0 + y1) / 2), self.cascade_origin) / SHOCK_SPEED
        else:
            delay = x0 / SCAN_SPEED
        return clamp((now - self.cascade_start - delay) / 0.2)

    def _tab(self, c, g, x, label, color, on=False, level=1.0, align="left", face="mono"):
        """A slanted HUD tab, lit (solid neon, `level` 0-1 bright) or not (an outline); returns its width."""
        size = 9 if face == "mono" else 10
        width = c.text_width(label, face, size) + 20
        left = x if align == "left" else x - width
        y0, y1, s = HEADER_Y - 8, HEADER_Y + 8, 5
        points = [(left + s, y0), (left + width, y0), (left + width - s, y1), (left, y1)]
        if on:
            fill = mix(BLACK, color, 0.55 + 0.45 * level)
            c.polygon(points, fill=fill)
            g.polygon(points, outline=mix(BLACK, color, 0.3 + 0.5 * level), width=3)  # a halo that leaves the text dark
            ink = ink_on(fill) if max(fill) < 140 else DARK_TEXT  # black on neon
        else:
            c.polygon(points, fill=mix(BACKGROUND_TOP, color, 0.08), outline=mix(BACKGROUND_TOP, color, 0.55), width=1)
            ink = mix(DIM_TEXT, color, 0.5)
        c.text((left + width / 2 - 0.5, HEADER_Y + 0.5), label, face, size, ink, anchor="mm")
        return width

    def _draw_labels(self, c, g, screen):
        """What the 4 display buttons above this screen do, right under them."""
        for i, (label, active) in enumerate(self.bridge.display_buttons()[screen * 4:screen * 4 + 4]):
            if i:
                c.rect((i * 120 - 0.5, 3, i * 120 + 0.5, 11), fill=TRACK)
            if label:
                cx = 60 + i * 120
                c.text((cx, 7), c.fit(label.upper(), "mono", 8, 104), "mono", 8, WHITE if active else DIM_TEXT, anchor="mm")
                if active:
                    c.polygon([(cx - 16, 12), (cx + 16, 12), (cx + 14, 14), (cx - 14, 14)], fill=self.hud)
                    g.rect((cx - 18, 11, cx + 18, 15), fill=self.hud)

    def _draw_mode_header(self, c, g, now):
        b = self.bridge
        width = self._tab(c, g, 12, b.mode.upper(), MODE_COLORS[b.mode], on=True, level=0.8, face="display")
        pills = []
        if self.overdrive:  # flashing, like an alarm
            pills.append(("OVERDRIVE", ALERT, 0.5 + 0.5 * math.cos(now * 2 * math.pi * 3)))
        if b.fixed_velocity:
            pills.append(("FIXED", WHITE, 0.7))
        if "note_repeat" in b.buttons_down and not getattr(b, "arp", False):
            pills.append((f"REPEAT {b.repeat_label()}", MODE_COLORS["chords"], 0.7))
        if getattr(b, "arp", False):
            pills.append((b.arp_label(), MODE_COLORS["step"], 0.7))
        looper = getattr(b, "looper", None)
        if looper and looper.state != "empty":
            recording = looper.state in ("recording", "overdub")
            pills.append((looper.describe(now), REC_COLOR if recording else PLAY_COLOR,
                          0.5 + 0.5 * math.cos(now * 2 * math.pi * 2) if recording else 0.7))
        if getattr(b, "key_lock", False) and b.mode in ("keyboard", "chords"):
            pills.append((b.key_label(), MODE_COLORS["keyboard"], 0.7))
        if getattr(b, "clock", None) and b.clock()[2] == "music" and (b.timing() or b.kit_on):
            pills.append((f"SYNC {b.tempo():.0f}", PLAY_COLOR, 0.7))
        if getattr(b, "bounce_start", None) is not None:
            pills.append((f"BOUNCE {now - b.bounce_start:04.1f}S", REC_COLOR, 0.5 + 0.5 * math.cos(now * 2 * math.pi)))
        if "macro" in b.buttons_down and getattr(b, "kit_on", False):
            pills.append(("STUTTER", WHITE, 0.5 + 0.5 * math.cos(now * 2 * math.pi * 8)))
        live_knobs = b.surface and b.surface.active and b.surface.knob_mode != "midi"
        if getattr(b, "knobs_touched", None) and not live_knobs:  # MIDI learn: the encoder sets the knob's CC
            pills.append((f"LEARN CC {b.knob_cc(min(b.knobs_touched) - 1)}", MAGENTA, 0.7))
        if getattr(b, "profile", "Default") != "Default":
            pills.append((b.profile.upper()[:14], self.hud, 0.5))
        if getattr(b, "song_mode", False):
            pills.append((f"SONG {len(b.song.chain)} PARTS", MODE_COLORS["session"], 0.7))
        if getattr(b, "recording_pad", None) is not None:
            pills.append(("REC INPUT", REC_COLOR, 0.5 + 0.5 * math.cos(now * 2 * math.pi * 2)))
        if getattr(b, "kit_on", False):
            sampled = sum(1 for name in b.sample_names if name)
            pills.append((f"SAMPLES {sampled}" if sampled else f"KIT {b.kit_style}", MODE_COLORS["drums"], 0.7))
        right = 468
        for label, pill_color, level in pills:
            right -= self._tab(c, g, right, label, pill_color, on=True, level=level, align="right") + 4
        if not pills:
            label = f"CH {b.channel + 1:02d}"
            right -= c.text_width(label, "mono", 9) + 8
            c.text((468, HEADER_Y + 0.5), label, "mono", 9, self.hud_dim, anchor="rm")
        detail = c.fit(b.mode_detail(), "bold", 12, right - 26 - width)
        c.text((20 + width, HEADER_Y + 1), detail, "bold", 12, mix(DIM_TEXT, TEXT, 0.45), anchor="lm")

    def _draw_pads(self, c, g, now, flashes):
        b = self.bridge
        for pad in range(16):
            appear = self._appear(pad, now)
            if appear <= 0:
                continue
            box = pad_box(pad)
            color = neon(COLOR_RGB[b.pad_color(pad)])
            state = b.pad_state(pad)
            flash = flash_level(flashes, pad, now)
            if state == "held":
                level = 0.5 + 0.3 * b.pad_velocity[pad] / 127 + 0.2 * self.pressure[pad]
            elif state == "playing":
                level = 0.7
            else:
                level = 0.1 if b.mode == "drums" else 0.17  # the keyboard/chord layout shows dimly
            level = min(1.0, level + flash)
            fill = mix(mix(PANEL, color, level), WHITE, (flash - 0.45) * 1.4)  # hard hits go white-hot
            self._cell(c, g, box, fill, mix(PANEL, color, 0.5 + 0.5 * max(level, self.heat_now)), appear,
                       glow=level if level > 0.25 else 0.2 * self.heat_now, glow_color=color)  # the heat lights them all
            if appear < 0.5:
                continue
            text = ink_on(fill, mix(DIM_TEXT, WHITE, level * 1.6))
            text = mix(fill, text, appear * 2 - 1)
            label = c.fit(b.pad_label(pad), "bold", 13, 64 if state == "held" else 90)  # drum names can be long
            c.text((box[0] + 10, box[1] + 15.5), label, "bold", 13, text, anchor="lm")
            if state == "held":
                c.text((box[2] - 9, box[1] + 15.5), str(b.pad_velocity[pad]), "mono", 9, text, anchor="rm")

    def _draw_waiting(self, c, g, now, title, message):
        """Empty cells and a notice, while Scene or Step mode waits for Live or a track."""
        for pad in range(16):
            appear = self._appear(pad, now)
            if appear > 0:
                self._cell(c, g, pad_box(pad), PANEL, mix(PANEL, TRACK, 0.7), appear, width=1)
        box = (64, 84, 416, 124)
        c.polygon(chamfer(box, 8), fill=(5, 7, 18), outline=mix(PANEL, self.hud, 0.6), width=1)
        g.polygon(chamfer(box, 8), outline=mix(BLACK, self.hud, 0.5), width=2)
        c.text((240, 98), title + "." * (int(now * 3) % 4), "display", 12, self.hud, anchor="mm")
        c.text((240, 114), message.upper(), "mono", 8, DIM_TEXT, anchor="mm")

    def _bar_progress(self, now):
        """How far through the bar Live is (0-1), or None when it's stopped."""
        live = self.live
        if not live.playing:
            return None
        period = 60 / max(live.tempo, 1.0)
        return (live.beat % 4 + clamp((now - live.beat_at) / period)) / 4

    def _draw_clips(self, c, g, now, flashes):
        """Scene mode: Live's clip grid, 4 tracks across and 4 scenes down."""
        if not self.connected:
            self._draw_waiting(c, g, now, "CLIP LAUNCHER", "waiting for Ableton (AbletonOSC)")
            return
        live, s = self.live, self.surface
        glow = max(0.0, 1 - (now - live.beat_at) / BEAT_GLOW) if live.playing else 0.0
        blink = int(now * 8) % 2 == 0
        bar = self._bar_progress(now)
        for pad in range(16):
            appear = self._appear(pad, now)
            if appear <= 0:
                continue
            box = pad_box(pad)
            track, scene = s.slot(pad)
            clip = live.clip(track, scene)
            flash = flash_level(flashes, pad, now)
            if clip is None:
                exists = track < len(live.tracks) and scene < live.num_scenes
                self._cell(c, g, box, mix(PANEL, WHITE, 0.5 * flash), TRACK if exists else mix(BACKGROUND_TOP, PANEL, 0.6),
                           appear, width=1)
                continue
            name, color = clip[0], neon(rgb(clip[1]))
            t = live.tracks[track]
            playing = t.playing_slot == scene
            fired = t.fired_slot == scene and not playing
            level = 0.8 + 0.2 * glow if playing else (0.7 if blink else 0.3) if fired else 0.32
            level = min(1.0, level + flash)
            fill = mix(PANEL, color, level)
            self._cell(c, g, box, fill, mix(PANEL, color, 0.6 + 0.4 * level), appear,
                       glow=0.35 + 0.65 * glow if playing else 0.0, glow_color=color)
            if appear < 0.5:
                continue
            ink = ink_on(fill)
            text_x, mid = box[0] + 10, box[1] + 14.5
            if playing:
                c.polygon([(text_x, mid - 5), (text_x, mid + 5), (text_x + 8, mid)], fill=ink)
                text_x += 13
                if bar is not None:  # the bar going by, along the bottom edge
                    c.rect((box[0] + 10, box[3] - 5, box[0] + 10 + (box[2] - box[0] - 20) * bar, box[3] - 3.5), fill=ink)
            elif fired:
                c.brackets((box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3), 7, color if blink else mix(PANEL, color, 0.4))
            c.text((text_x, mid), c.fit(name or "clip", "bold", 12, box[2] - 8 - text_x), "bold", 12, ink, anchor="lm")

    def _draw_steps(self, c, g, now, flashes):
        """Step mode: 16 steps of the clip, notes lit by velocity, the playhead locked on."""
        s, live = self.surface, self.live
        if not self.connected or not live.clip_key:
            self._draw_waiting(c, g, now, "STEP SEQUENCER", "waiting for Ableton (AbletonOSC)" if not self.connected
                               else "select a MIDI track")
            return
        color = neon(COLOR_RGB[s.step_color()])
        playhead = s.playhead_step()
        has_clip = live.clip(*live.clip_key) is not None
        for pad in range(16):
            appear = self._appear(pad, now)
            if appear <= 0:
                continue
            box = pad_box(pad)
            step = s.step_page * 16 + pad
            if has_clip and step * s.step_size >= live.clip_length:
                self._cell(c, g, box, mix(BACKGROUND_TOP, PANEL, 0.5), PANEL, appear, width=1)  # past the clip's end
                continue
            vel = s.step_velocity(step)
            level = 0.25 + 0.75 * vel / 127 if vel is not None else 0.1 if pad % 4 == 0 else 0.03
            level = min(1.0, level + flash_level(flashes, pad, now))
            fill = mix(PANEL, color, level)
            outline = mix(PANEL, color, 0.7 if vel is not None else 0.35)
            here = step == playhead
            if here:
                fill, outline = mix(fill, WHITE, 0.2), WHITE
            self._cell(c, g, box, fill, outline, appear, width=2 if here else 1.5,
                       glow=0.3 if here else 0.7 * level if vel is not None else 0.0, glow_color=self.hud if here else color)
            if here:
                c.brackets((box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3), 7, self.hud, 1.5)
            if appear < 0.5:
                continue
            ink = ink_on(fill, mix(DIM_TEXT, WHITE, level * 1.5))
            mid = box[1] + 14
            c.text((box[0] + 10, mid), str(step + 1), "bold", 13, ink, anchor="lm")
            if vel is not None:
                c.text((box[2] - 9, mid), str(round(vel)), "mono", 9, ink, anchor="rm")
                c.rect((box[0] + 8, box[3] - 6, box[0] + 8 + 92 * vel / 127, box[3] - 4), fill=mix(color, WHITE, 0.5))

    def _draw_ripples(self, c, g, now, ripples):
        """Each hit: a double shockwave lighting up the grid as it passes, sparks flying off the
        pad and brackets locking on. Hard hits reach across the screen and flash it."""
        for start, pad, strength in ripples:
            age = (now - start) / RIPPLE_TIME
            if age >= 1:
                continue
            x0, y0, x1, y1 = pad_box(pad)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            color = neon(COLOR_RGB[self.bridge.pad_color(pad)])
            hard = clamp((strength - 0.8) / 0.2)  # only the hardest hits reach across the screen
            if age < 0.2 and hard:  # a flash of the pad's colour over the screen
                g.rect((0, 0, WIDTH, HEIGHT), fill=mix(BLACK, color, 0.16 * hard * hard * (1 - age / 0.2)))
            for delay, weight in ((0.0, 1.0), (0.15, 0.55)):
                ring = (age - delay) / (1 - delay)
                if 0 < ring < 1:
                    r = 32 + (90 + 140 * hard * hard) * ease_out(ring)
                    shade = mix(PANEL, color, (1 - ring) * weight * (0.3 + 0.5 * strength))
                    c.circle(cx, cy, r, outline=shade, width=1 + (1.5 + 2 * hard) * (1 - ring))
                    g.circle(cx, cy, r, outline=shade, width=4 + 4 * hard)
                    if delay:
                        continue
                    lit = mix(PANEL, mix(color, WHITE, 0.4), (1 - ring) * (0.4 + 0.6 * strength))
                    near = DOTS[np.abs(np.hypot(DOTS[:, 0] - cx, DOTS[:, 1] - cy) - r) < 9]
                    for x, y in near.tolist():  # the grid lights up under the wave
                        c.rect((x - 1, y - 1, x + 1, y + 1), fill=lit)
                        g.rect((x - 2, y - 2, x + 2, y + 2), fill=lit)
            fade = 1 - age
            grow = 3 + 10 * ease_out(age)
            c.brackets((x0 - grow, y0 - grow, x1 + grow, y1 + grow), 8, mix(PANEL, mix(color, WHITE, 0.4), fade), 1.5)
            rng = random.Random(round(start * 1000) + pad)
            for _ in range(3 + round(SPARKS * strength * (1 + hard))):
                angle = rng.uniform(0, 2 * math.pi)
                dx, dy = math.cos(angle), math.sin(angle)
                travel = rng.uniform(30, 90) * (0.6 + strength + hard) * ease_out(age)
                sx, sy = cx + dx * (50 + travel), cy + dy * (14 + travel)
                streak = 3 + 8 * fade
                spark = [(sx, sy), (sx + dx * streak, sy + dy * streak)]
                c.line(spark, mix(PANEL, mix(color, WHITE, 0.6 * fade), fade), 1.5)
                g.line(spark, mix(BLACK, color, fade), 2)

    def _draw_banner(self, c, g, now, screen):
        """A lock-on banner: brackets fly in from the screen's corners, a panel unfolds and its
        title decodes; when its time runs out it folds away like a CRT switching off."""
        if not self.banners[screen]:
            return
        start, title, detail, color = self.banners[screen]
        age = now - start
        if not 0 <= age < BANNER_TIME:
            return
        cx, cy, hw, hh = 240, (104 if screen == 0 else 72), 196, 30
        closing = clamp((age - (BANNER_TIME - 0.28)) / 0.28)
        if not closing:
            fly = ease_out(age / 0.3)
            far, near = (6, 16, WIDTH - 6, KNOB_Y - 4), (cx - hw - 6, cy - hh - 6, cx + hw + 6, cy + hh + 6)
            box = tuple(a + (b - a) * fly for a, b in zip(far, near))
            c.brackets(box, 10, mix(WHITE, color, fly), 2)
            g.brackets(box, 10, color, 3)
        unfold = ease_out_back((age - 0.1) / 0.25)
        w = hw * unfold * (1 - ease_in((closing - 0.45) / 0.55))
        h = hh * min(1.0, unfold) * max(0.03, 1 - ease_in(closing / 0.45))
        if w < 2:
            return
        box = (cx - w, cy - h, cx + w, cy + h)
        points = chamfer(box, min(10, h))
        c.polygon(points, fill=(5, 7, 18), outline=color, width=1.5)
        g.polygon(points, outline=color, width=4)
        if closing:
            g.polygon(points, fill=mix(BLACK, color, closing))
            c.rect((box[0], cy - 0.5, box[2], cy + 0.5), fill=mix(color, WHITE, closing))
        for y in range(round(box[1]) + 3, round(box[3]) - 2, 3):  # scanlines
            c.rect((box[0] + 4, y, box[2] - 4, y + 0.5), fill=(12, 16, 34))
        if h < hh * 0.8 or w < hw * 0.9:
            return
        resolve = (age - 0.15) / DECODE_TIME
        shown = decode(title, resolve, now)
        split = 5 * (1 - clamp(resolve))
        if split > 0.3:
            c.text((cx - split, cy - 7), shown, "display", 22, MAGENTA, anchor="mm")
            c.text((cx + split, cy - 7), shown, "display", 22, self.hud, anchor="mm")
        c.text((cx, cy - 7), shown, "display", 22, mix(WHITE, color, clamp(resolve)), anchor="mm")
        g.text((cx, cy - 7), shown, "display", 22, color, anchor="mm")
        detail = c.fit(detail, "mono", 9, 2 * hw - 40)
        typed = detail[:round(len(detail) * clamp((age - 0.3) / 0.35))]
        if len(typed) < len(detail) or int(now * 4) % 2:
            typed += "_"
        c.text((cx - c.text_width(detail, "mono", 9) / 2, cy + 15), typed, "mono", 9, TEXT, anchor="lm")
        left = 1 - age / BANNER_TIME  # time left: a bar draining towards the middle
        c.rect((cx - (hw - 16) * left, box[3] - 4, cx + (hw - 16) * left, box[3] - 3), fill=color)

    # --- a light show: the screens dance too

    def _draw_dance(self, c, g, screen, now, dt, groove):
        """While a light show plays: a spectrum analyser on the left, with a shockwave rising
        from it on every beat; on the right the reactor pumping to the beat inside a ring of
        the spectrum, with the tempo and the bar's beats. A build-up says so and turns the
        screens red as it climbs; a drop flashes them white and shakes them."""
        pulse = groove.pulse()
        for k in range(16):
            self.dance_peaks[k] = max(groove.bands[k], self.dance_peaks[k] - dt * 0.8)
        build = min(1.0, groove.building / 8.0) if groove.building is not None else 0.0
        self.dance_spin += dt * (25 + 90 * groove.level + 600 * build * build) + 40 * pulse * dt * 10
        tempo = f"{groove.bpm:.0f} BPM" if groove.bpm else "-- BPM"
        if groove.drop is not None and groove.drop < 0.1 and not self.dance_dropped:
            self.dance_dropped = True
            self.shakes = [(now, 7.0), (now, 7.0)]
            self.glitches = [(now, 0.8), (now, 0.8)]
        elif groove.drop is None:
            self.dance_dropped = False
        if groove.drop is not None and groove.drop < 0.5:
            flash = (1 - groove.drop / 0.5) ** 2
            g.rect((0, 0, WIDTH, HEIGHT), fill=mix(BLACK, WHITE, 0.8 * flash))
        if build:
            g.rect((0, 0, WIDTH, HEIGHT), fill=mix(BLACK, ALERT, 0.12 * build * (0.5 + 0.5 * math.sin(now * (4 + 20 * build)))))
        if screen == 0:
            visual = VISUALS[groove.count // VISUAL_BEATS % len(VISUALS)] if groove.title == "AUDIO REACTIVE" else "spectrum"
            title = "DROP" if groove.drop is not None else "BUILD UP" if build else groove.title
            color = WHITE if groove.drop is not None else mix(self.hud, ALERT, build)
            c.text((14, 14), title, "display", 11, color, anchor="lm")
            g.text((14, 14), title, "display", 11, mix(BLACK, color, 0.6), anchor="lm")
            right = 468 - self._tab(c, g, 468, tempo, self.hud, on=pulse > 0.3, level=pulse, align="right") - 4
            if visual != "spectrum":
                self._tab(c, g, right, visual.upper(), self.hud_dim, align="right")
            getattr(self, f"_draw_{visual}")(c, g, now, groove, pulse)
        else:
            self._draw_dance_reactor(c, g, now, groove, pulse, tempo)

    def _draw_scope(self, c, g, now, groove, pulse):
        """An oscilloscope: the sound itself as a neon trace, thicker and brighter on the beat,
        with the spectrum's colours running along it."""
        mid, height = 100, 62
        for y in (mid - height, mid, mid + height):  # the graticule
            c.line([(18, y), (462, y)], mix(BACKGROUND_TOP, self.hud_dim, 0.35 if y != mid else 0.6), 1)
        for x in range(18, 463, 37):
            c.line([(x, mid - height), (x, mid + height)], mix(BACKGROUND_TOP, self.hud_dim, 0.25), 1)
        wave = groove.wave or (0.0,) * 256
        start = next((i for i in range(1, len(wave) // 2) if wave[i - 1] < 0 <= wave[i]), 0)  # a steady trace
        points = wave[start:start + len(wave) // 2]
        xs = [18 + 444 * i / max(1, len(points) - 1) for i in range(len(points))]
        trace = [(x, mid - height * v * (0.8 + 0.4 * pulse)) for x, v in zip(xs, points)]
        color = dance_color(groove.hue)
        c.line(trace, mix(color, WHITE, 0.4 * pulse), 2 + 2 * pulse)
        g.line(trace, color, 6)
        c.text((18, 172), f"LEVEL {round(100 * groove.level):03d}", "mono", 8, DIM_TEXT, anchor="lb")

    def _draw_tunnel(self, c, g, now, groove, pulse):
        """Flying down a tunnel: chamfered frames rushing out from the middle, faster as it's
        louder, flashing on the beat, the spectrum's colours down its walls."""
        cx, cy, rings = 240, 100, 9
        speed = 0.35 + 0.9 * groove.level
        self.tunnel = (self.tunnel + speed * min(0.1, max(0.0, now - (self.tunnel_at or now)))) % 1
        self.tunnel_at = now
        for corner in ((-1, -1), (1, -1), (1, 1), (-1, 1)):  # the walls' edges
            c.line([(cx, cy), (cx + corner[0] * 236, cy + corner[1] * 72)], mix(BACKGROUND_TOP, self.hud_dim, 0.4), 1)
        for k in range(rings):
            z = (k / rings + self.tunnel) % 1
            scale = 0.04 + z ** 2.2
            w, h = 230 * scale, 76 * scale
            if w < 3:
                continue
            band = groove.bands[min(15, int(z * 16))]
            color = dance_color(groove.hue + k * 1.3)
            level = z * (0.35 + 0.65 * max(band, pulse))
            box = (cx - w, cy - h, cx + w, cy + h)
            points = chamfer(tuple(round(v, 1) for v in box), max(2, round(12 * scale)))
            c.polygon(points, outline=mix(BACKGROUND_TOP, color, level), width=1 + 2 * z)
            if level > 0.3:
                g.polygon(points, outline=mix(BLACK, color, level), width=4)
        c.circle(cx, cy, 3 + 4 * pulse, fill=mix(self.hud, WHITE, pulse))
        g.circle(cx, cy, 8 + 10 * pulse, fill=mix(BLACK, self.hud, 0.5 + 0.5 * pulse))

    def _draw_particles(self, c, g, now, groove, pulse):
        """Every kick bursts a ring of sparks out of the middle; they arc down and fade. The
        snares burst white ones off to the sides."""
        cx, cy = 240, 96
        c.circle(cx, cy, 10 + 8 * pulse, outline=mix(BACKGROUND_TOP, self.hud, 0.5 + 0.5 * pulse), width=2)
        g.circle(cx, cy, 14 + 10 * pulse, fill=mix(BLACK, self.hud, 0.3 + 0.7 * pulse))
        for hits, origin, count, white in ((groove.kicks or groove.beats, (cx, cy), 28, False),
                                           (groove.snares, None, 14, True)):
            for age, strength in hits:
                rng = random.Random(round((now - age) * 50))  # the same sparks every frame of this hit
                x0, y0 = origin or (rng.choice((90, 390)), 90)
                for _ in range(count):
                    angle = rng.uniform(0, 2 * math.pi)
                    speed = rng.uniform(90, 260) * (0.5 + 0.5 * strength)
                    x = x0 + math.cos(angle) * speed * age
                    y = y0 + math.sin(angle) * speed * age + 160 * age * age
                    fade = strength * (1 - age / BEAT_MEMORY_DANCE)
                    if fade <= 0 or not (0 < x < WIDTH and 20 < y < KNOB_Y):
                        continue
                    color = WHITE if white else dance_color(groove.hue + rng.uniform(0, 4))
                    tail = (x - math.cos(angle) * 6, y - math.sin(angle) * 6 - 2 * age * 16)
                    c.line([tail, (x, y)], mix(BLACK, color, fade), 2)
                    g.circle(x, y, 3, fill=mix(BLACK, color, fade))

    def _draw_spectrum(self, c, g, now, groove, pulse):
        left, right, top, bottom, rows = 18, 462, 34, 164, 13
        width = (right - left) / 16
        segment = (bottom - top) / rows
        for age, strength in groove.beats:  # each beat's shockwave, rising off the bars
            if age < 0.6:
                r = 30 + age * 520
                shade = mix(BLACK, mix(self.hud, WHITE, 0.4), strength * (1 - age / 0.6))
                c.arc((240 - r, bottom - r, 240 + r, bottom + r), 180, 360, shade, 2)
                g.arc((240 - r, bottom - r, 240 + r, bottom + r), 180, 360, shade, 6)
        for k, level in enumerate(groove.bands):
            color = dance_color(groove.hue + k * 0.7)
            x0 = left + k * width + 2
            x1 = x0 + width - 4
            lit = level * rows
            for row in range(rows):
                y1 = bottom - row * segment
                box = (x0, y1 - segment + 2, x1, y1)
                if row < lit:
                    hot = mix(color, WHITE, 0.55 * pulse) if row + 1 >= lit else color
                    c.rect(box, fill=hot)
                    g.rect(box, fill=mix(BLACK, color, 0.5 + 0.5 * pulse))
                else:
                    c.rect(box, fill=mix(BACKGROUND_TOP, TRACK, 0.5))
            cap = bottom - self.dance_peaks[k] * (bottom - top) - 2
            c.rect((x0, cap - 1.5, x1, cap), fill=WHITE)
            g.rect((x0, cap - 2, x1, cap + 1), fill=mix(BLACK, color, 0.8))
        c.rect((left, bottom + 2, right, bottom + 3), fill=mix(self.hud_dim, WHITE, pulse))
        g.rect((left, bottom + 1, right, bottom + 4), fill=mix(BLACK, self.hud, 0.3 + 0.7 * pulse))

    def _draw_dance_reactor(self, c, g, now, groove, pulse, tempo):
        track = self.now_playing() if self.now_playing and groove.title == "AUDIO REACTIVE" else None
        if track:
            self._draw_now_playing(c, g, now, track, pulse)
        cx, cy, r = (300 if track else 240), 88, 42 + 5 * pulse
        color = dance_color(groove.hue)
        for k in range(32):  # the spectrum, mirrored round the reactor
            level = groove.bands[k if k < 16 else 31 - k]
            a = math.radians(k * 360 / 32 - 90 + self.dance_spin * 0.25)
            r0, r1 = r + 9, r + 11 + 32 * level
            points = [(cx + r0 * math.cos(a), cy + r0 * math.sin(a)), (cx + r1 * math.cos(a), cy + r1 * math.sin(a))]
            spoke = dance_color(groove.hue + (k if k < 16 else 31 - k) * 0.7)
            c.line(points, mix(BACKGROUND_TOP, spoke, 0.4 + 0.6 * level), 4)
            if level > 0.3:
                g.line(points, mix(BLACK, spoke, level), 6)
        label = f"{groove.bpm:.0f}" if groove.bpm else ""
        self._draw_reactor(c, g, cx, cy, r, color, groove.level, pulse, self.dance_spin, label, now=now,
                           discharge=pulse if pulse > 0.75 else 0.0)
        c.text((14, 14), "BEAT", "display", 11, self.hud, anchor="lm")
        for i in range(4):  # the bar's beats
            bx = 66 + i * 14
            on = groove.count % 4 == (i + 1) % 4 and groove.count > 0
            points = [(bx + 3, 9), (bx + 11, 9), (bx + 8, 19), (bx, 19)]
            c.polygon(points, fill=mix(TRACK, color, pulse) if on else TRACK)
            if on:
                g.polygon(points, fill=mix(BLACK, color, pulse))
        self._tab(c, g, 468, tempo, self.hud, on=pulse > 0.3, level=pulse, align="right")

    def _draw_now_playing(self, c, g, now, track, pulse):
        """The song the lights are dancing to: its album art in a frame that pulses on the
        beat, with the title and artist under it."""
        x0, y0, size = 16, 32, 92
        if self.art[0] is not track:
            art = track.art.resize((size * SS, size * SS), Image.LANCZOS) if track.art else None
            self.art = (track, art)
        frame = (x0 - 3, y0 - 3, x0 + size + 3, y0 + size + 3)
        g.rect(frame, outline=mix(BLACK, self.hud, 0.4 + 0.6 * pulse), width=4)
        if self.art[1]:
            c.image.paste(self.art[1], (x0 * SS, y0 * SS))
        else:  # no art: a record, turning
            cx, cy = x0 + size / 2, y0 + size / 2
            c.rect((x0, y0, x0 + size, y0 + size), fill=PANEL)
            for r in range(12, 44, 6):
                c.circle(cx, cy, r, outline=mix(PANEL, self.hud_dim, 0.6), width=1)
            c.arc((cx - 40, cy - 40, cx + 40, cy + 40), now * 90, now * 90 + 40, self.hud, 2)
            c.circle(cx, cy, 8, fill=self.hud_dim)
        c.brackets(frame, 10, mix(self.hud, WHITE, pulse), 2)
        c.text((x0, 140), c.fit(track.title.upper(), "bold", 13, 180), "bold", 13, TEXT, anchor="lm")
        g.text((x0, 140), c.fit(track.title.upper(), "bold", 13, 180), "bold", 13, mix(BLACK, self.hud, 0.4), anchor="lm")
        c.text((x0, 156), c.fit(track.artist.upper(), "mono", 8, 180), "mono", 8, DIM_TEXT, anchor="lm")

    def _draw_game(self, c, g, screen, now, game):
        """The memory game: on the left the level, big, and what to do; on the right your
        best, and the sequence so far as dots, lit as you play them back."""
        over = game.state in ("over", "over-idle")
        color = ALERT if over else PLAY_COLOR if game.state == "cheer" else self.hud
        if screen == 0:
            c.text((14, 14), "MEMORY", "display", 11, self.hud, anchor="lm")
            self._tab(c, g, 468, "EVENTS TO QUIT", self.hud_dim, align="right")
            pop = 1 + 0.25 * max(0.0, 1 - (now - game.since) / 0.3) if game.state == "cheer" else 1
            c.text((240, 82), f"{game.level:02d}", "display", round(64 * pop), color, anchor="mm")
            g.text((240, 82), f"{game.level:02d}", "display", round(64 * pop), mix(BLACK, color, 0.7), anchor="mm")
            c.text((240, 124), "LEVEL", "mono", 9, DIM_TEXT, anchor="mm")
            caption = game.caption()
            blink = game.state == "play" and int(now * 2) % 2
            c.text((240, 152), caption, "bold", 16, mix(color, WHITE, 0.3) if not blink else color, anchor="mm")
            g.text((240, 152), caption, "bold", 16, mix(BLACK, color, 0.5), anchor="mm")
        else:
            c.text((14, 14), "BEST", "display", 11, self.hud, anchor="lm")
            c.text((96, 82), f"{game.best:02d}", "display", 48, PLAY_COLOR if game.best else DIM_TEXT, anchor="mm")
            c.text((96, 118), "YOUR RECORD", "mono", 8, DIM_TEXT, anchor="mm")
            dots = game.sequence
            for i, pad in enumerate(dots[:32]):
                x, y = 200 + (i % 8) * 32, 50 + (i // 8) * 32
                done = i < game.played if game.state == "play" else i < game.shown if game.state == "watch" else True
                fill = neon(COLOR_RGB[mk3.COLORS[pad]]) if done else TRACK
                c.circle(x, y, 9, fill=mix(PANEL, fill, 0.9 if done else 0.6))
                if done and not over:
                    g.circle(x, y, 11, fill=mix(BLACK, fill, 0.6))

    # --- power-on: the HUD assembling itself, Iron Man style, over the startup show

    def _draw_boot(self, c, g, screen, now, age):
        """Power-on, behind a veil the reactor's shockwave lifts at IGNITION. Before it the HUD
        assembles to the soundtrack: reticles wake on the heartbeat, the pads draw themselves
        in as wire frames on the arpeggio, the diagnostics and the reactor's rings and readouts
        come up with the snares, everything charges through the snare roll, and at the breath
        before the drop the screens go dark."""
        origin = (REACTOR_BOOT[0] + (WIDTH + SCREEN_GAP if screen == 0 else 0), REACTOR_BOOT[1])
        wave = (age - IGNITION) * SHOCK_SPEED
        self._veil(c, g, 1.0 if BREATH <= age < IGNITION else 0.96, (*origin, wave - 20) if wave > 20 else None)
        if age < BREATH:
            snare = SCORE.env("snare", age, 0.08)
            if snare > 0.05:  # the snares flash the screens
                g.rect((0, 0, WIDTH, HEIGHT), fill=mix(BLACK, self.hud, (0.08 if age >= 6.0 else 0.25) * snare))
            if screen == 0:
                self._draw_boot_pads(c, g, now, age)
                self._draw_boot_log(c, g, now, age)
            else:
                self._draw_boot_rings(c, g, now, age)
                self._draw_boot_panels(c, g, now, age)
            if age < 2.6:
                cx, cy = (240, 104) if screen == 0 else REACTOR_BOOT[:2]
                self._draw_reticle(c, g, cx, cy, age, 1 - clamp((age - 2.0) / 0.6))
        if screen == 1:
            self._draw_boot_reactor(c, g, now, age)
        if 0 < wave < 1100:  # the shockwave, bright at the front with a fainter echo
            for lag, weight in ((0, 1.0), (60, 0.4)):
                r = wave - lag
                if r > 0:
                    shade = mix(BLACK, mix(self.hud, WHITE, 0.5 * weight), weight * (1 - wave / 1100))
                    c.circle(*origin, r, outline=shade, width=3 * weight)
                    g.circle(*origin, r, outline=shade, width=8)

    def _veil(self, c, g, alpha, hole=None):
        """Darken the screen (alpha 0-1) except inside `hole` (centre x, y and radius)."""
        for canvas in (c, g):
            mask = Image.new("L", canvas.image.size, round(255 * alpha))
            if hole:
                x, y, r = (v * canvas.scale for v in hole)
                ImageDraw.Draw(mask).ellipse((x - r, y - r, x + r, y + r), fill=0)
            canvas.image.paste(BLACK, (0, 0, *canvas.image.size), mask)

    def _draw_reticle(self, c, g, cx, cy, age, level):
        """A targeting reticle waking up: it throbs on every heartbeat, which sends a ring out."""
        if level <= 0:
            return
        kick = SCORE.env("kick", age, 0.2)
        grow = ease_out(age / 0.8)
        color = mix(BLACK, mix(self.hud, WHITE, 0.4 * kick), level * (0.5 + 0.5 * grow))
        r = 18 + 8 * kick
        c.circle(cx, cy, r, outline=color, width=1.5)
        g.circle(cx, cy, r, outline=mix(BLACK, self.hud, level * kick), width=5)
        c.circle(cx, cy, 2, fill=color)
        for j in range(4):  # brackets turning round it
            a = 45 + j * 90 + age * 40
            c.arc((cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8), a - 14, a + 14, color, 2)
        reach = 140 * grow
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # the crosshair drawing out
            length = reach if dx else reach * 0.45
            c.line([(cx + dx * (r + 6), cy + dy * (r + 6)), (cx + dx * (r + 6 + length), cy + dy * (r + 6 + length))],
                   mix(BLACK, self.hud_dim, level), 1)
        for age_kick, n in SCORE.recent("kick", age, 0.7):
            echo = r + age_kick * 260
            shade = mix(BLACK, self.hud, level * n.vel * (1 - age_kick / 0.7))
            c.circle(cx, cy, echo, outline=shade, width=1)
            g.circle(cx, cy, echo, outline=shade, width=4)

    def _draw_boot_pads(self, c, g, now, age):
        """The pads drawing themselves in as wire frames, one on each note of the arpeggio
        round the spiral, then flashing with it; they dim when the diagnostics come up."""
        notes = [n for n in SCORE.kinds["arp"] if n.time <= age]
        dim = 1 - 0.65 * clamp((age - 4.0) / 0.4)
        for k, n in enumerate(notes[:16]):
            pad = SPIRAL[k]
            pop = ease_out_back((age - n.time) / 0.18)
            x0, y0, x1, y1 = pad_box(pad)
            cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 * pop, (y1 - y0) / 2 * pop
            if hw < 1:
                continue
            fresh = math.exp(-(age - n.time) / 0.2)
            points = chamfer((cx - hw, cy - hh, cx + hw, cy + hh))
            c.polygon(points, outline=mix(BLACK, mix(self.hud, WHITE, fresh), dim), width=1.5)
            g.polygon(points, outline=mix(BLACK, self.hud, dim * (0.3 + 0.7 * fresh)), width=4)
            if fresh > 0.3:
                c.text((cx, cy), f"PAD {pad + 1:02d}", "mono", 7, mix(BLACK, TEXT, fresh * dim), anchor="mm")
        for age_note, n in SCORE.recent("arp", age, 0.3):  # once drawn, they flash with the notes
            if n.step >= 16:
                points = chamfer(pad_box(SPIRAL[n.step % 16]))
                level = n.vel * math.exp(-age_note / 0.12) * dim
                c.polygon(points, fill=mix(BLACK, self.hud, 0.45 * level))
                g.polygon(points, fill=mix(BLACK, self.hud, level))

    def _boot_log(self):
        """The left screen's diagnostics: (label, result, colour)."""
        live = ("LINKED", PLAY_COLOR) if self.connected else ("SCANNING", METRO_COLOR)
        mode = self.bridge.mode
        return [("USB HID LINK", "OK", PLAY_COLOR), ("PADS 4X4  VELOCITY / PRESSURE", "OK", PLAY_COLOR),
                ("KNOBS 8  ENCODER  TOUCH STRIP", "OK", PLAY_COLOR), ("DISPLAYS 2X 480X272", "OK", PLAY_COLOR),
                ("MIDI PORT  OG KONTROL", "OK", PLAY_COLOR), ("ABLETON LIVE", *live),
                ("PAD MODE", mode.upper(), MODE_COLORS[mode])]

    def _panel(self, c, g, box, color, slide=1.0):
        """A glass panel with a lit edge, `slide` 0-1 of the way in."""
        points = chamfer(box, 8)
        c.polygon(points, fill=(5, 7, 18), outline=mix(BLACK, color, slide), width=1.5)
        g.polygon(points, outline=mix(BLACK, color, 0.6 * slide), width=4)

    def _draw_boot_log(self, c, g, now, age):
        """The diagnostics sliding in over the pads, a check at a time, and the boot counter
        charging to 100% through the snare roll."""
        slide = ease_out((age - 4.0) / 0.35)
        if slide <= 0:
            title = decode(f"{NAME} // MK3 HUD", (age - 0.3) / 0.5, now)
            c.text((24, 18), title, "display", 11, self.hud_dim, anchor="lm")
            return
        roll = SCORE.env("snare", age, 0.06) if age >= 6.0 else 0.0
        dx = -340 * (1 - slide)
        self._panel(c, g, (14 + dx, 30, 316 + dx, 168), mix(self.hud, WHITE, roll), slide)
        title = decode(f"{NAME} // MK3 HUD", (age - 4.05) / 0.4, now)
        c.text((26 + dx, 44), title, "display", 12, self.hud, anchor="lm")
        g.text((26 + dx, 44), title, "display", 12, mix(BLACK, self.hud, 0.6), anchor="lm")
        for i, (label, result, color) in enumerate(self._boot_log()):
            begin = 4.4 + 0.2 * i
            if age < begin:
                break
            y = 62 + 12 * i
            typed = (label + " " + "." * 40)[:round(34 * clamp((age - begin) / 0.15))]
            c.text((26 + dx, y), c.fit(typed, "mono", 8, 232), "mono", 8, DIM_TEXT, anchor="lm")
            if age > begin + 0.15:
                blink = result == "SCANNING" and int(now * 4) % 2
                c.text((304 + dx, y), result, "mono", 8, mix(BLACK, color, 0.4 if blink else 1.0), anchor="rm")
                g.text((304 + dx, y), result, "mono", 8, mix(BLACK, color, 0.5), anchor="rm")
        progress = ease_in_out((age - 4.2) / (BREATH - 0.15 - 4.2))
        for j in range(20):  # a segmented progress bar
            x = 26 + j * 14 + dx
            points = [(x + 3, 150), (x + 12, 150), (x + 9, 157), (x, 157)]
            lit = j < 20 * progress
            c.polygon(points, fill=mix(self.hud, WHITE, roll) if lit else TRACK)
            if lit:
                g.polygon(points, fill=mix(BLACK, self.hud, 0.6 + 0.4 * roll))
        side = ease_out((age - 4.3) / 0.35)
        if side > 0:  # the counter, in its own panel sliding in from the right
            sx = 160 * (1 - side)
            charging = age >= 6.0
            color = mix(self.hud, ALERT, roll) if charging else self.hud
            self._panel(c, g, (334 + sx, 52, 466 + sx, 136), color, side)
            percent = f"{round(100 * progress):03d}"
            c.text((400 + sx, 86), percent, "display", 32, mix(color, WHITE, roll), anchor="mm")
            g.text((400 + sx, 86), percent, "display", 32, mix(BLACK, color, 0.7), anchor="mm")
            state = "CHARGING" if charging else "BOOTING"
            c.text((400 + sx, 118), state, "mono", 9, color if charging and int(now * 8) % 2 else DIM_TEXT, anchor="mm")

    def _draw_boot_rings(self, c, g, now, age):
        """The reactor's outer rings drawing themselves in round it, turning opposite ways,
        then spinning up through the snare roll."""
        cx, cy = REACTOR_BOOT[:2]
        charge = clamp((age - 6.0) / (BREATH - 6.0))
        turn = age * 25 + 260 * charge ** 2
        draw = ease_out((age - 2.5) / 0.7)
        if draw > 0:  # dashed: twelve arcs growing
            r = 76
            for j in range(12):
                a = j * 30 + turn
                c.arc((cx - r, cy - r, cx + r, cy + r), a, a + 18 * draw, self.hud_dim, 2)
            g.arc((cx - r, cy - r, cx + r, cy + r), 0, 360 * draw, mix(BLACK, self.hud, 0.2 + 0.5 * charge), 3)
        sweep = ease_in_out((age - 3.0) / 0.8)
        if sweep > 0:  # a fine ring sweeping round, ticked every 10 degrees
            r = 88
            c.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * sweep, mix(BLACK, self.hud, 0.6), 1)
            for j in range(round(36 * sweep)):
                a = math.radians(j * 10 - 90 - turn * 0.6)
                inner = r - (6 if j % 9 == 0 else 3)
                c.line([(cx + inner * math.cos(a), cy + inner * math.sin(a)), (cx + r * math.cos(a), cy + r * math.sin(a))],
                       self.hud if j % 9 == 0 else self.hud_dim, 1)
        text_age = age - 4.0
        if 0.55 <= age < 4.0:
            c.text((240, 226), decode("INITIALIZING", (age - 0.55) / 0.4, now), "display", 14, DIM_TEXT, anchor="mm")
        elif text_age >= 0:  # the name, then what it's doing
            title = decode(NAME, text_age / 0.5, now)
            c.text((240, 224), title, "display", 24, self.hud, anchor="mm")
            g.text((240, 224), title, "display", 24, mix(BLACK, self.hud, 0.7), anchor="mm")
            detail = f"ARC REACTOR CHARGING  {round(100 * charge):03d}%" if age >= 6.0 else "ARC REACTOR  //  STANDBY"
            shown = detail[:round(len(detail) * clamp((text_age - 0.5) / 0.4))]
            color = ALERT if age >= 6.0 and int(now * 8) % 2 else TEXT
            c.text((240, 248), shown, "mono", 9, color, anchor="mm")

    def _draw_boot_panels(self, c, g, now, age):
        """Readouts sliding in either side of the reactor: power, flux and core heat climbing
        on bar meters, and a stream of hex scrolling past."""
        rng = random.Random(int(now * 12))
        charge = clamp((age - 6.0) / (BREATH - 6.0))
        for side, begin, x0 in ((-1, 3.3, 12), (1, 3.5, 368)):
            slide = ease_out((age - begin) / 0.4)
            if slide <= 0:
                continue
            dx = side * 140 * (1 - slide)
            box = (x0 + dx, 40, x0 + 100 + dx, 168)
            self._panel(c, g, box, self.hud, slide)
            if side < 0:
                fill = clamp((age - begin - 0.3) / 2.5)
                for i, (label, target) in enumerate((("PWR", 0.55), ("FLUX", 0.7), ("CORE", 0.4))):
                    y = 58 + 34 * i
                    value = clamp(fill * target + charge * (1 - target) + rng.uniform(-0.03, 0.03))
                    c.text((box[0] + 10, y), label, "mono", 8, DIM_TEXT, anchor="lm")
                    c.text((box[2] - 10, y), f"{round(value * 100):03d}", "mono", 8, TEXT, anchor="rm")
                    bar = (box[0] + 10, y + 8, box[2] - 10, y + 13)
                    c.rect(bar, fill=TRACK)
                    if value > 0:
                        lit = (bar[0], bar[1], bar[0] + (bar[2] - bar[0]) * value, bar[3])
                        color = mix(self.hud, ALERT, charge) if label == "CORE" else self.hud
                        c.rect(lit, fill=color)
                        g.rect(lit, fill=mix(BLACK, color, 0.7))
            else:
                c.text((box[0] + 10, 54), "TELEMETRY", "mono", 8, DIM_TEXT, anchor="lm")
                for i in range(8):
                    if age < begin + 0.3 + 0.1 * i:
                        break
                    line = " ".join(f"{rng.randrange(65536):04X}" for _ in range(2))
                    c.text((box[0] + 10, 70 + 12 * i), line, "mono", 8, mix(BLACK, self.hud, 0.5 + 0.5 * rng.random()),
                           anchor="lm")

    def _draw_boot_reactor(self, c, g, now, age):
        """The reactor building itself ring by ring from the heartbeat on, spinning up and
        crackling through the roll, a glowing ember in the breath, igniting on the drop and
        then gliding to its place."""
        if age >= HANDOFF:
            return
        move = ease_in_out((age - IGNITION - 0.3) / (HANDOFF - IGNITION - 0.3))
        home = self._reactor_home()
        cx, cy, r = (a + (b - a) * move for a, b in zip(REACTOR_BOOT, home))
        if BREATH <= age < IGNITION:  # dark, but for the core's ember
            c.circle(cx, cy, 4, fill=mix(BLACK, self.hud, 0.6))
            g.circle(cx, cy, 10, fill=mix(BLACK, self.hud, 0.5))
            return
        ignite = max(0.0, 1 - (age - IGNITION) / 0.5) if age >= IGNITION else 0.0
        charge = clamp((age - 6.0) / (BREATH - 6.0))
        roll = SCORE.env("snare", age, 0.06) if age >= 6.0 else 0.0
        spin = 30 * age + 500 * ease_out((age - 1.8) / 4.0) + 900 * charge ** 2
        power = 1.0 if age >= IGNITION else clamp((age - 1.8) / 3.0)
        flash = max(ignite, 0.6 * SCORE.env("kick", age, 0.2), roll)
        value = 1.0 if age >= IGNITION else 0.3 * power + 0.7 * charge
        self._draw_reactor(c, g, cx, cy, r, self.hud, value * (1 - move), flash, spin, "OG" if move < 0.5 else "",
                           power=power, now=now, discharge=max(ignite, roll * charge))
        if ignite > 0.7:  # the core lighting up flashes the screen
            g.rect((0, 0, WIDTH, HEIGHT), fill=mix(BLACK, mix(self.hud, WHITE, 0.3), ignite - 0.7))

    # --- right screen

    def _draw_transport_header(self, c, g, now):
        """Without Live: Play/Rec tabs from MIDI mapping feedback."""
        b = self.bridge
        pulse = 0.5 + 0.5 * math.cos(now * 2 * math.pi * 1.3)
        x = 12
        for name, label, color in (("play", "PLAY", PLAY_COLOR), ("rec", "REC", REC_COLOR)):
            if name not in b.feedback:
                continue  # the DAW has never reported this one
            x += self._tab(c, g, x, label, color, on=b.feedback[name], level=pulse) + 4
        if x == 12:
            c.text((12, HEADER_Y + 0.5), "LAST NOTE", "mono", 9, DIM_TEXT, anchor="lm")
        right = 468 - self._tab(c, g, 468, f"ENC {b.encoder_value}", self.hud, align="right") - 4
        if b.shift:
            self._tab(c, g, right, "SHIFT", WHITE, on=True, level=0.6, align="right")

    def _draw_live_header(self, c, g, now):
        """With Live: Play (flashing on the beat), Rec, Metro, the tempo and the bar's beats."""
        live = self.live
        glow = max(0.0, 1 - (now - live.beat_at) / BEAT_GLOW) if live.playing else 0.0
        x = 12
        for label, color, on, beat in (("PLAY", PLAY_COLOR, live.playing, glow),
                                       ("REC", REC_COLOR, live.recording, 0.6),
                                       ("METRO", METRO_COLOR, live.metronome, 0.6)):
            x += self._tab(c, g, x, label, color, on=on, level=beat) + 4
        current = live.beat % 4 if live.playing else -1
        for i in range(4):
            bx = 468 - (3 - i) * 12 - 10
            color = PLAY_COLOR if i == 0 else self.hud
            lit = glow if i == current else 0.0
            points = [(bx + 3, HEADER_Y - 5), (bx + 10, HEADER_Y - 5), (bx + 7, HEADER_Y + 5), (bx, HEADER_Y + 5)]
            c.polygon(points, fill=mix(TRACK, color, 0.3 + 0.7 * lit) if i == current else TRACK)
            if lit > 0.05:
                g.polygon(points, fill=mix(BLACK, color, lit))
        right = 468 - 4 * 12 - 4
        right -= self._tab(c, g, right, f"{live.tempo:.1f} BPM", self.hud, align="right") + 4
        if self.bridge.shift:
            self._tab(c, g, right, "SHIFT", WHITE, on=True, level=0.6, align="right")

    def _title_font(self, c, text, size, room):
        """(face, size) for a title: wide and square if it fits, else condensed, shrunk to fit."""
        if c.text_width(text, "display", size) <= room:
            return "display", size
        size = round(size * 1.25)  # the condensed face is smaller for its size
        width = c.text_width(text, "narrow", size)
        return "narrow", size if width <= room else max(10, int(size * room / width))

    def _aberrated(self, c, g, xy, text, face, size, color, flash, anchor):
        """Text landing with magenta and cyan ghosts converging onto it as `flash` fades."""
        x, y = xy
        split = 7 * flash
        if split > 0.3:
            c.text((x - split, y), text, face, size, mix(BACKGROUND_TOP, MAGENTA, flash), anchor=anchor)
            c.text((x + split, y), text, face, size, mix(BACKGROUND_TOP, self.hud, flash), anchor=anchor)
        c.text((x, y), text, face, size, mix(color, WHITE, 0.6 * flash), anchor=anchor)
        g.text((x, y), text, face, size, mix(BLACK, color, 0.45 + 0.55 * flash), anchor=anchor)

    def _draw_track(self, c, g, now):
        """With Live: the selected track (in its colour) and what the knobs control, plus the last note."""
        live, s = self.live, self.surface
        t = live.selected_track
        track = live.tracks[t] if t < len(live.tracks) else None
        color = neon(rgb(track.color)) if track else DIM_TEXT
        change = (now - self.track_change) / DECODE_TIME
        name = decode(track.name if track else "-", change, now)
        face, size = self._title_font(c, name, 20, 262)
        c.text((14, 52), name, face, size, mix(WHITE, color, clamp(change)), anchor="lm")
        if change < 1:
            g.text((14, 52), name, face, size, mix(BLACK, color, 1 - clamp(change)), anchor="lm")
        if s.knob_mode == "device":
            if live.device and live.device[1] < len(live.device_names):
                detail = f"{live.device_names[live.device[1]]}  /  page {live.page + 1} of {live.num_pages()}"
            else:
                detail = "no device on this track"
        elif s.knob_mode == "mixer":
            detail = f"knobs  /  mixer {s.mixer_page}"
        else:
            detail = "knobs  /  MIDI CCs"
        c.text((14, 74), c.fit(detail.upper(), "mono", 8, 266), "mono", 8, DIM_TEXT, anchor="lm")
        wipe = ease_out(change)  # the track's colour as a row of chevrons, wiping in
        for i in range(int(12 * wipe)):
            x = 14 + i * 10
            c.polygon([(x + 3, 84), (x + 9, 84), (x + 6, 89), (x, 89)], fill=mix(color, BACKGROUND_TOP, i / 16))
        self._draw_last_note(c, g, now, compact=True)

    def _draw_overview(self, c, g, now, dt):
        """Scene mode: a map of the session (up to 16 tracks x 8 scenes) with the pads' 4x4
        window locked on, gliding as it moves, and playing clips pulsing on the beat."""
        live, s = self.live, self.surface
        cols, rows, left, top, pitch_x, pitch_y = 16, 8, 14, 38, 28, 9
        col0 = max(0, min(s.track_offset - 6, len(live.tracks) - cols))
        row0 = max(0, min(s.scene_offset - 2, live.num_scenes - rows))
        glow = max(0.0, 1 - (now - live.beat_at) / BEAT_GLOW) if live.playing else 0.0
        for ci, t in enumerate(range(col0, min(col0 + cols, len(live.tracks)))):
            x = left + ci * pitch_x
            track = live.tracks[t]
            c.rect((x, top - 5, x + pitch_x - 3, top - 3), fill=neon(rgb(track.color)))
            for ri, scene in enumerate(range(row0, min(row0 + rows, live.num_scenes))):
                y = top + ri * pitch_y
                box = (x, y, x + pitch_x - 3, y + pitch_y - 2)
                clip = live.clip(t, scene)
                if clip is None:
                    c.rect(box, fill=PANEL)
                    continue
                color = neon(rgb(clip[1]))
                playing = track.playing_slot == scene
                c.rect(box, fill=mix(PANEL, color, 0.8 + 0.2 * glow if playing else 0.4))
                if playing:
                    g.rect(box, fill=mix(BLACK, color, 0.5 + 0.5 * glow))
        self.window_target = (left + (s.track_offset - col0) * pitch_x - 3, top + (s.scene_offset - row0) * pitch_y - 3)
        if self.window is None:
            self.window = self.window_target
        self.window = tuple(approach(a, b, dt, 0.07) for a, b in zip(self.window, self.window_target))
        wx, wy = self.window
        box = (wx, wy, wx + 4 * pitch_x + 1, wy + 4 * pitch_y + 3)
        c.rect(box, outline=mix(BACKGROUND_TOP, self.hud, 0.35), width=1)
        c.brackets(box, 6, WHITE, 2)
        g.brackets(box, 6, self.hud, 3)

    def _reactor_home(self, compact=None):
        """Where the reactor sits: (centre x, y, radius)."""
        if compact is None:
            compact = self.connected and self.bridge.mode != "session"
        return (438, 64, 26) if compact else (418, 68, 34)

    def _reactor_spin(self, now):
        """Turning slowly, or with Live playing, clicking round 30° on every beat."""
        live = self.live if self.connected else None
        if live and live.playing:
            period = 60 / max(live.tempo, 1.0)
            return live.beat * 30 + 30 * ease_out((now - live.beat_at) / (0.4 * period)) + self.spin
        return self.spin

    def _draw_reactor(self, c, g, cx, cy, r, color, value, flash, spin, label="", power=1.0, now=0.0, discharge=0.0):
        """The arc reactor: `value` (0-1) on a segmented ring, rings turning (by `spin` degrees)
        around a core that flares with `flash`, the heat on a thin ring outside and lightning
        off the core with `discharge` (0-1). `power` 0-1 builds it up ring by ring."""
        dim = mix(BACKGROUND_TOP, self.hud, 0.35)
        if self.heat_now > 0.02 and power >= 1:
            c.arc((cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3), 135, 135 + 270 * self.heat_now, self.hud, 1)
        if discharge > 0.05:
            rng = random.Random(int(now * 25))  # a new set of bolts every 40 ms: they flicker
            for _ in range(1 + round(3 * discharge)):
                bolt = lightning(rng, cx, cy, rng.uniform(0, 2 * math.pi), r * 0.4, r * rng.uniform(1.0, 2.4))
                c.line(bolt, mix(color, WHITE, 0.7), 1)
                g.line(bolt, mix(BLACK, color, discharge), 3)
        arc = 75 * clamp(power / 0.3)
        if arc > 1:
            for j in range(3):  # outer: three arcs turning clockwise
                a = spin + j * 120
                c.arc((cx - r, cy - r, cx + r, cy + r), a, a + arc, mix(dim, self.hud, 0.4 + 0.6 * flash), 2)
                g.arc((cx - r, cy - r, cx + r, cy + r), a, a + arc, mix(BLACK, self.hud, 0.3 + 0.7 * flash), 3)
        rt = r - 5
        for j in range(round(24 * clamp((power - 0.2) / 0.3))):  # a tick ring turning the other way
            a = math.radians(-0.6 * spin + j * 15)
            r0 = rt - (4 if j % 6 == 0 else 2)
            c.line([(cx + r0 * math.cos(a), cy + r0 * math.sin(a)), (cx + rt * math.cos(a), cy + rt * math.sin(a))],
                   self.hud_dim if j % 6 == 0 else dim, 1)
        rv = r - 12
        box = (cx - rv, cy - rv, cx + rv, cy + rv)
        lit = 18 * value
        for j in range(round(18 * clamp((power - 0.4) / 0.3))):  # the value: 18 segments over 270°
            a0 = 135 + 15 * j
            c.arc(box, a0, a0 + 11, TRACK, 4)
            if j < lit:
                c.arc(box, a0, a0 + 11 * min(1.0, lit - j), mix(color, WHITE, 0.6) if j + 1 >= lit else color, 4)
        if value > 0.01:
            g.arc(box, 135, 135 + 270 * value, mix(BLACK, color, 0.5 + 0.5 * flash), 6)
        core = clamp((power - 0.7) / 0.3)
        if core > 0:
            rc = r * 0.36
            c.circle(cx, cy, rc + 2.5, outline=mix(BACKGROUND_TOP, color, 0.7 * core), width=1)
            fill = mix(BACKGROUND_TOP, mix(mix(BACKGROUND_TOP, color, 0.3), WHITE, 0.8 * flash), core)
            c.circle(cx, cy, rc, fill=fill)
            g.circle(cx, cy, rc + 4, fill=mix(BLACK, color, core * (0.3 + 0.7 * flash)))
            if label:
                c.text((cx, cy + 0.5), label, "bold", round(rc), ink_on(fill), anchor="mm")

    def _draw_last_note(self, c, g, now, compact=False):
        """The last hit: its name landing with chromatic aberration, and its velocity on the reactor."""
        hit = self.bridge.last_hit
        age = (now - self.pop_start) / POP_TIME
        flash = max(0.0, 1 - age) if hit else 0.0
        if hit is None:
            if not compact:
                c.text((16, 62), "STANDBY", "display", 28, mix(BACKGROUND_TOP, self.hud, 0.6), anchor="lm")
                c.text((17, 90), "AWAITING INPUT " + ("_" if int(now * 2) % 2 else ""), "mono", 9, DIM_TEXT, anchor="lm")
            value, color, label = 0.0, self.hud, ""
        else:
            pad, notes, vel, name = hit
            color = neon(COLOR_RGB[self.bridge.pad_color(pad)])
            shown = vel * ease_out(age * 1.4)  # counts up
            value, label = shown / 127, str(round(shown))
            pop = 1.3 - 0.3 * ease_out_back(age)  # lands big, then settles
            caption = "NOTE" if len(notes) == 1 else "NOTES"
            if compact:
                face, size = self._title_font(c, name, round(26 * pop), 100)
                self._aberrated(c, g, (398, 54), name, face, size, color, flash, "rm")
                c.text((398, 80), f"{caption} {' '.join(map(str, notes))}", "mono", 8, DIM_TEXT, anchor="rm")
            else:
                face, size = self._title_font(c, name, round(46 * pop), 250)
                self._aberrated(c, g, (16, 66), name, face, size, color, flash, "lm")
                c.text((282, 46), caption, "mono", 8, DIM_TEXT, anchor="lm")
                c.text((282, 61), c.fit(" ".join(map(str, notes)), "bold", 14, 92), "bold", 14, TEXT, anchor="lm")
                c.text((282, 80), "CHANNEL", "mono", 8, DIM_TEXT, anchor="lm")
                c.text((282, 95), f"{self.bridge.channel + 1:02d}", "bold", 14, TEXT, anchor="lm")
        if now - self.boot_start >= HANDOFF:
            live = self.live if self.connected else None
            beat = max(0.0, 1 - (now - live.beat_at) / BEAT_GLOW) if live and live.playing else 0.0
            discharge = flash * clamp((hit[2] / 127 - 0.65) / 0.35) if hit else 0.0  # hard hits throw lightning
            if self.overdrive and random.Random(int(now * 5)).random() < 0.4:
                discharge = max(discharge, 0.5)  # and in overdrive it crackles by itself
            self._draw_reactor(c, g, *self._reactor_home(compact), color, value, min(1.0, flash + 0.5 * beat),
                               self._reactor_spin(now), label, now=now, discharge=discharge)

    def _draw_strip(self, c, g, now):
        """The touch strip while it's in use: its mode and the finger's position."""
        b = self.bridge
        fade = 1.0 if b.strip_value is not None else 1 - (now - self.strip_seen) / STRIP_FADE
        if fade <= 0:
            return
        pos = b.strip_value if b.strip_value is not None else b.strip_levels.get(b.strip_mode)
        color = neon(COLOR_RGB[b.strip_color()])
        y, left, right = 112, 70, 468
        bg = mix(BACKGROUND_TOP, BACKGROUND_BOTTOM, y / HEIGHT)
        c.text((14, y), b.strip_mode.upper(), "mono", 8, mix(bg, color, fade), anchor="lm")
        c.rect((left, y - 1, right, y + 1), fill=mix(bg, TRACK, fade))
        for q in range(5):
            x = left + (right - left) * q / 4
            c.rect((x - 0.5, y - 4, x + 0.5, y + 4), fill=mix(bg, TRACK, fade))
        if pos is None:
            return
        x = left + (right - left) * pos
        start = (left + right) / 2 if b.strip_mode == "pitch" else left
        if b.strip_mode != "notes":
            c.rect((min(start, x), y - 1.5, max(start, x), y + 1.5), fill=mix(bg, color, fade))
            g.rect((min(start, x), y - 2, max(start, x), y + 2), fill=mix(BLACK, color, 0.6 * fade))
        c.polygon([(x, y - 6), (x + 6, y), (x, y + 6), (x - 6, y)], fill=mix(bg, mix(color, WHITE, 0.5), fade))
        g.circle(x, y, 9, fill=mix(BLACK, color, fade))

    def _draw_clip(self, c, g, now):
        """The selected track's clip where the timeline goes: a MIDI clip's notes as a piano
        roll, an audio clip's waveform, with the playhead sweeping across while it plays."""
        live = self.live
        name, color = live.clip(*live.clip_key)[:2]
        color = neon(rgb(color))
        left, right, top, base = TIMELINE_LEFT, TIMELINE_RIGHT, TIMELINE_TOP + 8, TIMELINE_BASE
        width, length = right - left, max(live.clip_length, 0.25)
        frame = mix(BACKGROUND_BOTTOM, self.hud, 0.3)
        c.rect((left, base, right, base + 1), fill=frame)
        c.text((left, TIMELINE_TOP + 1), c.fit((name or "CLIP").upper(), "mono", 8, 300), "mono", 8, color, anchor="lm")
        position = live.clip_position % length if live.clip_position is not None and live.playing else None
        if position is not None:
            c.text((right, TIMELINE_TOP + 1), f"{int(position) // 4 + 1}.{int(position) % 4 + 1}", "mono", 8, DIM_TEXT,
                   anchor="rm")
        for beat in range(1, int(length)):  # the beats, bars stronger
            x = left + beat / length * width
            c.rect((x - 0.5, top, x + 0.5, base), fill=mix(BACKGROUND_BOTTOM, self.hud, 0.25 if beat % 4 == 0 else 0.1))
        if live.clip_audio:
            shape = self.waveforms.get(live.clip_file)
            mid, half = (top + base) / 2, (base - top) / 2 - 1
            if shape is None:
                c.text(((left + right) / 2, mid), "READING WAVEFORM" if live.clip_file else "AUDIO CLIP", "mono", 8,
                       DIM_TEXT, anchor="mm")
            else:
                played = (position or 0) / length * len(shape) if position is not None else -1
                for i, (low, high) in enumerate(shape):
                    x = left + i * width / len(shape)
                    shade = color if i <= played else mix(BACKGROUND_BOTTOM, color, 0.55)
                    c.rect((x, mid - high * half, x + 0.6, mid - low * half), fill=shade)
                    if i <= played and i > played - 12:
                        g.rect((x, mid - high * half, x + 1, mid - low * half), fill=mix(BLACK, color, 0.8))
        elif live.clip_notes:
            pitches = [n[0] for n in live.clip_notes]
            lo, hi = min(pitches), max(max(pitches), min(pitches) + 11)
            row = (base - top) / (hi - lo + 1)
            for pitch, start, span, velocity in live.clip_notes:
                x0 = left + start / length * width
                x1 = max(x0 + 1.5, left + (start + span) / length * width - 1)
                y = base - (pitch - lo + 1) * row
                box = (x0, y, x1, y + max(1.5, row - 0.5))
                sounding = position is not None and start <= position < start + span
                c.rect(box, fill=mix(color, WHITE, 0.6) if sounding else mix(BACKGROUND_BOTTOM, color, 0.45 + 0.4 * velocity / 127))
                if sounding:
                    g.rect(box, fill=color)
        else:
            c.text(((left + right) / 2, (top + base) / 2), "EMPTY CLIP", "mono", 8, DIM_TEXT, anchor="mm")
        if position is not None:
            x = left + position / length * width
            c.rect((x - 0.75, top - 2, x + 0.75, base + 1), fill=WHITE)
            g.rect((x - 2, top - 2, x + 2, base + 1), fill=self.hud)

    def _draw_timeline(self, c, g, now, marks):
        """Recent notes scrolling left over Live's beat grid, with a signal trace riding on
        them: yours rise from the baseline, the DAW's hang from the top."""
        top, base = TIMELINE_TOP, TIMELINE_BASE
        frame = mix(BACKGROUND_BOTTOM, self.hud, 0.3)
        c.rect((TIMELINE_LEFT, base, TIMELINE_RIGHT, base + 1), fill=frame)
        c.line([(TIMELINE_LEFT, top + 6), (TIMELINE_LEFT, top), (TIMELINE_LEFT + 6, top)], frame, 1)
        live = self.live
        if self.connected and live.playing:
            period, n = 60 / max(live.tempo, 1.0), 0
            while (x := TIMELINE_RIGHT - 4 - (now - live.beat_at + n * period) * TIMELINE_SPEED) >= TIMELINE_LEFT:
                downbeat = (live.beat - n) % 4 == 0
                c.rect((x - 0.5, top + 4, x + 0.5, base), fill=mix(BACKGROUND_BOTTOM, self.hud, 0.3 if downbeat else 0.12))
                if downbeat and x > TIMELINE_LEFT + 14:
                    c.text((x + 3, top + 5), str((live.beat - n) // 4 + 1), "mono", 7, self.hud_dim, anchor="lt")
                n += 1
        self._draw_signal(c, g, now, marks, (top + base) / 2)
        span = TIMELINE_RIGHT - TIMELINE_LEFT
        for start, color, strength, from_daw in marks:
            x = TIMELINE_RIGHT - 4 - (now - start) * TIMELINE_SPEED
            fade = 1 - 0.8 * (TIMELINE_RIGHT - x) / span  # older notes fade out to the left
            shade = mix((16, 12, 30), color, fade)
            fresh = max(0.0, 1 - (now - start) / 0.5)
            if from_daw:
                c.rect((x - 1.5, top, x + 1.5, top + 4 + 10 * strength), fill=shade)
            else:
                height = 5 + 22 * strength
                c.polygon([(x - 3, base), (x - 3, base - height + 2), (x - 1, base - height),
                           (x + 3, base - height), (x + 3, base)], fill=mix(shade, WHITE, 0.5 * fresh))
                if fresh:
                    g.rect((x - 4, base - height, x + 4, base), fill=mix(BLACK, color, fresh))
        c.rect((TIMELINE_RIGHT, top, TIMELINE_RIGHT + 1, base + 1), fill=self.hud)  # now
        c.polygon([(TIMELINE_RIGHT - 3.5, top - 5), (TIMELINE_RIGHT + 4.5, top - 5), (TIMELINE_RIGHT + 0.5, top)], fill=self.hud)
        g.rect((TIMELINE_RIGHT - 1, top, TIMELINE_RIGHT + 2, base), fill=mix(BLACK, self.hud, 0.6))

    def _draw_signal(self, c, g, now, marks, mid):
        """A signal trace across the timeline that swells where the notes are, and with the
        heat, splitting into magenta and cyan ghosts."""
        now = now if marks else self._tick(now)  # idle, it wobbles in steps
        heat = self.heat_now
        xs = np.linspace(TIMELINE_LEFT + 2, TIMELINE_RIGHT - 2, 150)
        envelope = np.full_like(xs, 1.2 + 4 * heat)
        for start, _, strength, _ in marks:
            x = TIMELINE_RIGHT - 4 - (now - start) * TIMELINE_SPEED
            envelope += 13 * strength * (1 + heat) * np.exp(-((xs - x) / 12) ** 2)
        envelope = np.minimum(envelope, 19) * (0.35 + 0.65 * (xs - TIMELINE_LEFT) / (TIMELINE_RIGHT - TIMELINE_LEFT))
        wave = np.sin(xs * 0.42 - now * (11 + 10 * heat)) * (0.6 + 0.4 * np.sin(xs * 0.11 + now * 3.1))
        if heat > 0.1:
            for color, shift in ((MAGENTA, -2.5 * heat), (HUD, 2.5 * heat)):
                c.line(list(zip((xs + shift).tolist(), (mid + envelope * wave).tolist())),
                       mix(BACKGROUND_BOTTOM, color, 0.6 * heat), 1)
        points = list(zip(xs.tolist(), (mid + envelope * wave).tolist()))
        c.line(points, mix(BACKGROUND_BOTTOM, mix(self.hud, WHITE, 0.3 * heat), 0.5 + 0.4 * heat), 1 + heat)
        g.line(points, mix(BLACK, self.hud, 0.45 + 0.4 * heat), 2 + 2 * heat)

    # --- knobs

    def _knob_view(self, k):
        """(label, value text or None, 0-1 position or None, colour, live style?) for knob k."""
        view = self.surface.knob_view(k) if self.surface else None
        if view is not None:
            label, text, fraction, led = view
            return label, text, fraction, COLOR_RGB[led], True
        value = self.bridge.knob_sent[k]
        cc = self.bridge.knob_cc(k) if hasattr(self.bridge, "knob_cc") else self.knob_ccs[k]
        return (f"CC {cc}", "-" if value is None else None,
                None if value is None else value / 127, COLOR_RGB[mk3.COLORS[2 * k]], False)

    def _sweep(self, k, now, shown):
        """The dials' power-on self-test: up to full, then back down to `shown`; None after it."""
        start = self.boot_start + IGNITION + (0.3 if k < 4 else 0.2) + 0.07 * (k % 4)
        u = (now - start) / 0.9
        if u >= 1:
            return None
        if u < 0.45:
            return ease_out(u / 0.45) if u > 0 else 0.0
        return shown + (1 - shown) * (1 - ease_in_out((u - 0.45) / 0.55))

    def _draw_rail(self, c, g, screen, now):
        """A pulse running along the line above the knobs (in the backdrop), across both screens."""
        y, bg = KNOB_Y, BACKGROUND_BOTTOM
        if self._ambient(now):
            head = (self._tick(now) % 6) / 6 * (2 * WIDTH + SCREEN_GAP + 200) - 100 - screen * (WIDTH + SCREEN_GAP)
            if -10 < head < WIDTH + 80:
                for j in range(8):  # a fading tail
                    x = head - j * 9
                    c.rect((x - 9, y - 0.5, x, y + 1.5), fill=mix(bg, mix(self.hud, WHITE, 0.5), 1 - j / 8))
                g.rect((head - 30, y - 2, head, y + 3), fill=self.hud)

    def _draw_knobs(self, c, g, knobs, dt, now):
        self._draw_rail(c, g, knobs[0] // 4, now)
        for i, k in enumerate(knobs):
            label, text, fraction, color, live_style = self._knob_view(k)
            color = neon(color)
            self.knob_shown[k] = approach(self.knob_shown[k], 127 * (fraction or 0), dt, KNOB_EASE)
            touched = 1.0 if k + 1 in self.touched else 0.0
            self.touch_glow[k] = approach(self.touch_glow[k], touched, dt, 0.08)
            glow = self.touch_glow[k]
            sweep = self._sweep(k, now, self.knob_shown[k] / 127 if fraction is not None else 0.0)
            shown = sweep if sweep is not None else self.knob_shown[k] / 127 if fraction is not None else None
            cx, cy, r = dial_place(i, live_style)
            self._draw_dial(c, g, now, cx, cy, r, shown, color, glow)
            label_color = mix(DIM_TEXT, WHITE, glow)
            if live_style:
                c.text((cx, 185), c.fit(label, "bold", 10, 112), "bold", 10, label_color, anchor="mm")
                c.text((cx, 257), c.fit(text, "bold", 11, 112), "bold", 11, TEXT, anchor="mm")
                if self.surface.knob_mode == "mixer":
                    self._draw_meter(c, g, cx + 38, cy, self.surface.group_bank + k)
            else:
                number = text if text is not None else str(round(127 * shown if sweep is not None else self.knob_shown[k]))
                c.text((cx, cy + 1), number, "bold", 17, TEXT if text is None else DIM_TEXT, anchor="mm")
                c.text((cx, 263), label, "mono", 8, label_color, anchor="mm")

    def _draw_dial(self, c, g, now, cx, cy, r, value, color, touch):
        """A dial (its unlit parts are in the backdrop): segments lit in `color` up to `value`
        (0-1, None: no value) with a white-hot head, and a ring spinning round it while touched."""
        bg = mix(BACKGROUND_TOP, BACKGROUND_BOTTOM, cy / HEIGHT)
        box = (cx - r, cy - r, cx + r, cy + r)
        width = 4 + touch
        if touch > 0.02:  # touched, it swells
            draw_dial_base(c, cx, cy, r, self.hud, width)
        lit = 27 * value if value is not None else 0.0
        for j in range(math.ceil(lit)):
            a0 = 135 + 10 * j
            head = j + 1 >= lit
            shade = mix(color, WHITE, 0.6) if head else mix(mix(bg, color, 0.55), color, j / lit)
            c.arc(box, a0, a0 + 7 * min(1.0, lit - j), shade, width + (1 if head else 0))
        if lit:
            g.arc(box, 135, 135 + 270 * value, mix(BLACK, color, 0.4 + 0.6 * touch), 7)
        if touch > 0.02:
            spin, ring = now * 240, r + 11
            for j in range(3):
                a = spin + j * 120
                c.arc((cx - ring, cy - ring, cx + ring, cy + ring), a, a + 50, mix(bg, self.hud, touch), 1.5)
                g.arc((cx - ring, cy - ring, cx + ring, cy + ring), a, a + 50, mix(BLACK, self.hud, touch), 3)

    def _draw_meter(self, c, g, x, cy, t):
        """A track's output level as a segmented LED column: green, then yellow, then red."""
        tracks = self.live.tracks
        level = tracks[t].meter if t < len(tracks) else 0.0
        bottom, step = cy + 20, 4
        for j in range(10):
            color = PLAY_COLOR if j < 7 else METRO_COLOR if j < 9 else REC_COLOR
            box = (x, bottom - (j + 1) * step + 1, x + 4, bottom - j * step)
            on = level * 10 > j + 0.05
            c.rect(box, fill=color if on else mix(PANEL, color, 0.15))
            if on:
                g.rect(box, fill=mix(BLACK, color, 0.7))
