"""A light show on every light of the MK3, with its own soundtrack: ten seconds that play
when the bridge starts, then on a loop (silently) whenever nobody's touched the MK3 for a
minute. One score drives both, so the lights dance to the music, and it keeps in step with
the screens' power-on (mk3_dashboard): a heartbeat ripples out from the pads while the
panel breathes; the arpeggio draws the pads in one by one round a spiral as a scan sweeps
the panel; snares send shockwaves across it while the left-hand buttons check in one row
at a time and the display buttons count up; a snare roll charges everything; and after a
breath of darkness it drops into a white flash and a rainbow explosion, and the pads land
in their colours. Each time round the idle loop the colours move on and the pads mirror. With music playing on the Mac, the lights dance to that instead
(mk3_music).

The sound is synthesized with numpy (no samples), cached as a WAV and played with afplay.
"""
import bisect
import math
import random
import subprocess
import wave
from pathlib import Path
from typing import NamedTuple

import numpy as np

import mk3
import mk3_platform

LENGTH = 10.0        # seconds
BEAT = 0.5           # 120 BPM: five bars of 4/4
STEP = BEAT / 4      # a 16th
GAP = 7.875          # the breath before the drop: silence and darkness
DROP = 8.0
FPS = 50
IDLE_AFTER = 60.0    # seconds without a touch before the show loops
SOUND_LATENCY = 0.1  # afplay takes about this long to start making sound
SAMPLE_RATE = 44100
SOUND_VERSION = 1    # bump when the sound changes, so the cached WAV is redone
CACHE = mk3_platform.CACHE


# --- the score

class Note(NamedTuple):
    time: float
    kind: str           # kick, snare, hat, arp, stab, sparkle
    pitch: int = 0      # MIDI note (arp, sparkle)
    vel: float = 1.0
    step: int = 0       # arp and sparkle: which note of the run (and so which pad)
    chord: tuple = ()   # stab: the notes


CHORDS = ((2.0, (57, 60, 64)), (4.0, (53, 57, 60)), (5.0, (55, 59, 62)),  # Am, F, G,
          (6.0, (57, 60, 64)), (7.0, (52, 56, 59)))                        # Am, E
DROP_CHORD = (45, 57, 64, 69, 71, 72, 76)  # Am add9, wide
ARP = (0, 1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1)  # 12 steps over 16ths: it shifts against the bar
SPIRAL = (0, 1, 2, 3, 7, 11, 15, 14, 13, 12, 8, 4, 5, 6, 10, 9)  # pads, round and in


def chord_at(time):
    return [chord for start, chord in CHORDS if start <= time][-1]


def compose():
    notes = [Note(time, "kick", vel=vel) for time, vel in ((0.5, 0.8), (0.75, 0.55), (1.5, 0.9), (1.75, 0.65))]
    notes += [Note(2.0 + i * BEAT, "kick") for i in range(12)] + [Note(DROP, "kick")]
    steps = round((GAP - 2.0) / STEP)
    for i in range(steps):
        time = 2.0 + i * STEP
        if i % 4 == 2:
            notes.append(Note(time, "hat", vel=0.6))
        elif time >= 4.0 and i % 2:
            notes.append(Note(time, "hat", vel=0.28))
        root, third, fifth = chord_at(time)
        tones = (root, third, fifth, root + 12, third + 12, fifth + 12, root + 24)
        pitch = tones[ARP[i % len(ARP)]] + (12 if time >= 7.0 else 0)
        notes.append(Note(time, "arp", pitch, 1.0 if i % 4 == 0 else 0.75 if i % 2 == 0 else 0.55, i))
    for time in (4.5, 5.5):
        notes += [Note(time, "snare"), Note(time, "stab", chord=chord_at(time) + (chord_at(time)[0] + 12,))]
    time = 6.0
    while time < GAP - 1e-9:  # the roll: 8ths, 16ths, then 32nds
        notes.append(Note(time, "snare", vel=0.45 + 0.55 * (time - 6.0) / (GAP - 6.0)))
        time += 0.25 if time < 7.0 - 1e-9 else 0.125 if time < 7.5 - 1e-9 else 0.0625
    notes.append(Note(DROP, "stab", vel=1.0, chord=DROP_CHORD))
    for i, pitch in enumerate((81, 79, 76, 72, 69, 67, 64, 60)):  # a sparkle falling through the afterglow
        notes.append(Note(DROP + 0.25 + i * STEP, "sparkle", pitch, 0.55 - 0.04 * i, i))
    return sorted(notes)


class Score:
    def __init__(self, notes):
        self.notes = notes
        self.kinds = {kind: [n for n in notes if n.kind == kind] for kind in {n.kind for n in notes}}
        self.times = {kind: [n.time for n in kind_notes] for kind, kind_notes in self.kinds.items()}

    def recent(self, kind, t, window):
        """(age, note) for the notes of a kind that started in the last `window` seconds."""
        times = self.times.get(kind, [])
        lo, hi = bisect.bisect_left(times, t - window), bisect.bisect_right(times, t)
        return [(t - n.time, n) for n in self.kinds[kind][lo:hi]]

    def env(self, kind, t, decay):
        """How loud a kind of note is ringing: its velocity, decaying exponentially."""
        return max((n.vel * math.exp(-age / decay) for age, n in self.recent(kind, t, 5 * decay)), default=0.0)

    def last(self, kind, t):
        """The index and note of the latest note of a kind started by t, or (-1, None)."""
        i = bisect.bisect_right(self.times.get(kind, []), t) - 1
        return (i, self.kinds[kind][i]) if i >= 0 else (-1, None)


SCORE = Score(compose())


# --- the sound

def midi_hz(pitch):
    return 440.0 * 2 ** ((pitch - 69) / 12)


def seconds(duration):
    return np.arange(int(duration * SAMPLE_RATE)) / SAMPLE_RATE


def pluck(pitch, vel, duration=0.45):
    """Additive synth with the high harmonics dying first: a plucked, filtered sound."""
    t, f = seconds(duration), midi_hz(pitch)
    out = sum(np.sin(2 * np.pi * h * f * t) * np.exp(-t * (5 + 10 * h)) / h for h in range(1, 11) if h * f < 16000)
    return 0.22 * vel * out * np.minimum(1, t / 0.003)


def stab(pitches, vel, duration=0.6, decay=0.22):
    """A detuned saw chord, brightest at the start."""
    t = seconds(duration)
    out = np.zeros_like(t)
    for pitch in pitches:
        for detune in (-0.07, 0.07):
            f = midi_hz(pitch + detune)
            out += sum(np.sin(2 * np.pi * h * f * t + h) * np.exp(-t * (1 + 1.2 * h) / decay / 4) / h
                       for h in range(1, 13) if h * f < 16000)
    return 0.07 * vel * out * np.exp(-t / decay) * np.minimum(1, t / 0.004)


def kick(vel):
    t = seconds(0.55)
    pitch = 46 + 130 * np.exp(-t / 0.032)
    body = np.sin(2 * np.pi * np.cumsum(pitch) / SAMPLE_RATE) * np.exp(-t / 0.26)
    click = np.random.default_rng(1).standard_normal(len(t)) * np.exp(-t / 0.0015)
    return 0.95 * vel * (body + 0.25 * click)


def snare(vel):
    t = seconds(0.35)
    noise = np.diff(np.random.default_rng(2).standard_normal(len(t) + 1))
    return 0.45 * vel * (0.55 * noise * np.exp(-t / 0.1) + np.sin(2 * np.pi * 186 * t) * np.exp(-t / 0.045))


def hat(vel):
    t = seconds(0.1)
    noise = np.diff(np.random.default_rng(3).standard_normal(len(t) + 2), 2)
    return 0.12 * vel * noise * np.exp(-t / 0.022)


def riser(duration, vel):
    """Noise that brightens and swells, over three rising sines."""
    t = seconds(duration)
    p = t / duration
    noise = np.random.default_rng(4).standard_normal(len(t))
    dark = np.convolve(noise, np.ones(24) / 24, "same")
    sweep = sum(np.sin(2 * np.pi * np.cumsum(base * 2 ** (2.5 * p)) / SAMPLE_RATE) for base in (220, 277, 330))
    return vel * p ** 2.2 * (0.35 * ((1 - p) * dark * 3 + p * noise) + 0.06 * sweep)


def drone(duration, kicks):
    """A low A and E, swelling in, ducked by every kick so it pumps."""
    t = seconds(duration)
    out = sum(np.sin(2 * np.pi * h * f * t) * (0.6 ** h) for f in (55.0, 82.41) for h in range(1, 7))
    duck = np.ones_like(t)
    for start in kicks:
        after = t - start
        duck -= 0.75 * np.where(after >= 0, np.exp(-np.maximum(after, 0) / 0.16), 0)
    swell = np.minimum(1, t / 2.0) ** 1.5 * np.minimum(1, (duration - t) / 0.03)
    return 0.32 * out * np.clip(duck, 0.15, 1) * swell


def impact():
    t = seconds(2.4)
    sub = np.sin(2 * np.pi * np.cumsum(30 + 30 * np.exp(-t / 0.25)) / SAMPLE_RATE) * np.exp(-t / 0.8)
    crash = np.diff(np.random.default_rng(5).standard_normal(len(t) + 1)) * np.exp(-t / 0.45)
    return 0.9 * sub + 0.3 * crash


def place(bus, start, sound, pan=0.0):
    """Mix a mono sound into a stereo bus at `start` seconds, panned -1 (left) to 1."""
    i = int(start * SAMPLE_RATE)
    sound = sound[:max(0, len(bus) - i)]
    angle = (pan + 1) * math.pi / 4
    bus[i:i + len(sound)] += np.outer(sound, (math.cos(angle), math.sin(angle)))


def reverb(bus, seconds_long=2.2, decay=0.5):
    """Convolution with decaying noise, different on each side: a wide, dark hall."""
    n = int(seconds_long * SAMPLE_RATE)
    rng = np.random.default_rng(6)
    t = np.arange(n) / SAMPLE_RATE
    size = 1 << (len(bus) + n).bit_length()
    out = np.zeros_like(bus)
    for side in (0, 1):
        ir = np.convolve(rng.standard_normal(n), np.ones(8) / 8, "same") * np.exp(-t / decay)
        wet = np.fft.irfft(np.fft.rfft(bus[:, side], size) * np.fft.rfft(ir / np.sqrt(np.sum(ir ** 2)), size), size)
        out[:, side] = wet[:len(bus)]
    return out


def render():
    """The soundtrack, as float stereo samples."""
    dry = np.zeros((int(LENGTH * SAMPLE_RATE), 2))
    send = np.zeros_like(dry)  # what goes to the reverb
    kicks = [n.time for n in SCORE.kinds["kick"]]
    place(dry, 0.0, drone(GAP, kicks))
    place(send, 0.0, riser(2.0, 0.45))
    place(dry, 6.0, riser(GAP - 6.0, 1.0))
    place(dry, DROP, impact())
    place(send, DROP, impact() * 0.5)
    for n in SCORE.notes:
        if n.kind == "kick":
            place(dry, n.time, kick(n.vel))
        elif n.kind == "snare":
            place(dry, n.time, snare(n.vel), 0.1)
            place(send, n.time, snare(n.vel) * 0.7)
        elif n.kind == "hat":
            place(dry, n.time, hat(n.vel), -0.3 if n.time % BEAT < STEP * 2.5 else 0.3)
        elif n.kind in ("arp", "sparkle"):
            sound = pluck(n.pitch, n.vel, 0.9 if n.kind == "sparkle" else 0.45)
            pan = -0.65 if n.step % 2 else 0.65  # ping-pong
            place(dry, n.time, sound, pan)
            place(send, n.time, sound * 0.6, pan)
        elif n.kind == "stab":
            long = n.time >= DROP
            sound = stab(n.chord, n.vel, 2.0 if long else 0.6, 0.9 if long else 0.22)
            place(dry, n.time, sound)
            place(send, n.time, sound)
    mix = dry + 0.55 * reverb(send)
    mix[int(GAP * SAMPLE_RATE):int(DROP * SAMPLE_RATE)] *= 0.05  # the breath: (almost) silence
    mix = np.tanh(1.6 * mix) / np.tanh(1.6)                      # a little glue
    fade = np.minimum(1, (LENGTH - np.arange(len(mix)) / SAMPLE_RATE) / 0.6)
    mix *= np.minimum(1, np.arange(len(mix)) / 200)[:, None] * fade[:, None]
    return 0.89 * mix / np.max(np.abs(mix))


def sound_file():
    """The soundtrack as a WAV, made once and cached."""
    path = CACHE / f"intro-{SOUND_VERSION}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        samples = (render() * 32767).astype("<i2")
        temporary = path.with_suffix(".tmp")
        with wave.open(str(temporary), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(SAMPLE_RATE)
            f.writeframes(samples.tobytes())
        temporary.replace(path)
    return path


class WindowsSound:
    """The soundtrack, playing through Windows; stops like afplay's process does."""

    def __init__(self, path):
        import winsound
        self.winsound = winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def terminate(self):
        self.winsound.PlaySound(None, self.winsound.SND_PURGE)


def play_sound():
    """Start the soundtrack; returns the player (to stop it), or None if it can't play."""
    if mk3_platform.WINDOWS:
        try:
            return WindowsSound(sound_file())
        except RuntimeError:
            return None
    try:
        return subprocess.Popen(["afplay", str(sound_file())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


# --- the lights: every one of them, placed roughly where it sits on the MK3 (x 0-100
# left to right, y 0-60 top to bottom)

BUTTON_PLACES = {
    "channel": (4, 6), "plugin": (11, 6), "arranger": (4, 10), "mixer": (11, 10),
    "browser": (4, 14), "sampling": (11, 14), "arrow_left": (4, 18), "arrow_right": (11, 18),
    "file": (4, 22), "settings": (11, 22), "auto": (4, 26), "macro": (11, 26),
    **{f"display_{n}": (20 + (n - 1) * 8.3, 3) for n in range(1, 9)},
    "volume": (86, 6), "swing": (86, 10), "tempo": (86, 14), "note_repeat": (94, 8), "lock": (94, 14),
    "encoder_up": (90, 19), "encoder_left": (87, 22), "encoder_right": (93, 22), "encoder_down": (90, 25),
    "pitch": (4, 33), "mod": (9, 33), "perform": (14, 33), "notes": (19, 33),
    "restart": (4, 42), "erase": (10, 42), "tap": (4, 47), "follow": (10, 47),
    "play": (4, 52), "rec": (10, 52), "stop": (4, 57), "shift": (10, 57),
    **{f"group_{g}": (18 + 6 * (i % 4), 46 + 6 * (i // 4)) for i, g in enumerate("abcdefgh")},
    "fixed_vel": (48, 34), "pad_mode": (58, 34), "keyboard": (67, 34), "chords": (76, 34), "step": (85, 34),
    **{name: (48, 38 + 3 * i) for i, name in enumerate(("scene", "pattern", "events", "variation",
                                                         "duplicate", "select", "solo", "mute"))},
}
COLOR_BUTTONS = {"browser", "encoder_up", "encoder_left", "encoder_right", "encoder_down",
                 *(f"group_{g}" for g in "abcdefgh")}  # indexed colours; the rest are white, 0-127
PADS = range(16)
STRIP = range(16, 41)
BUTTONS = range(41, 41 + len(mk3.BUTTON_LEDS))
PLACES = ([(58 + 10 * (p % 4), 40 + 6.5 * (p // 4)) for p in PADS]
          + [(3 + 1.6 * i, 37) for i in range(25)]
          + [BUTTON_PLACES[name] for name in mk3.BUTTON_LEDS])
COLORED = [True] * 41 + [name in COLOR_BUTTONS for name in mk3.BUTTON_LEDS]
SINGLE = [i for i in BUTTONS if not COLORED[i]]
GROUPS = [41 + mk3.BUTTON_LEDS.index(f"group_{g}") for g in "abcdhgfe"]  # round the 2x4 block
ENCODER = [41 + mk3.BUTTON_LEDS.index(f"encoder_{d}") for d in ("up", "right", "down", "left")]
DISPLAYS = [41 + mk3.BUTTON_LEDS.index(f"display_{n}") for n in range(1, 9)]
PAD_CENTER = (73, 49.75)
DISTANCE = [math.dist(place, PAD_CENTER) for place in PLACES]
WHITE = -1  # a hue: the MK3's white
HAT_LIGHTS = [random.Random(i).choice(SINGLE) for i in range(len(SCORE.kinds["hat"]))]


def pitch_hue(pitch):
    """Round the colour wheel by fifths, so neighbouring chord notes get distinct colours."""
    return (pitch % 12) * 7 % 12 * 16 / 12


CHECKLIST = [[41 + mk3.BUTTON_LEDS.index(name) for name in row] for row in
             (("channel", "plugin"), ("arranger", "mixer"), ("browser", "sampling"), ("arrow_left", "arrow_right"),
              ("file", "settings"), ("auto", "macro"))]  # the left-hand buttons, a row at a time
CHECK_IN = 4.4         # when the first row checks in, with the screens' diagnostics
CHECK_EVERY = 0.2


class Frame:
    """Every light's colour (a hue 0-16 round the MK3's 16 colours, or WHITE) and level (0-1).
    Where effects overlap, the brightest wins. `shift` moves every colour round the wheel."""

    def __init__(self, shift=0.0):
        self.level = [0.0] * len(PLACES)
        self.hue = [0.0] * len(PLACES)
        self.shift = shift

    def light(self, i, hue, level):
        if level > self.level[i]:
            self.level[i], self.hue[i] = min(level, 1.0), hue if hue == WHITE else (hue + self.shift) % 16

    def scale(self, amount):
        self.level = [level * amount for level in self.level]

    def mirror(self):
        """Left for right: the pads' columns and the strip."""
        for values in (self.level, self.hue):
            values[:16] = [values[p // 4 * 4 + 3 - p % 4] for p in PADS]
            values[16:41] = values[16:41][::-1]

    def encode(self):
        """The MK3's values: (strip, pads, buttons) for MaschineMK3.show_frame."""
        values = []
        for i, (level, hue) in enumerate(zip(self.level, self.hue)):
            if not COLORED[i]:
                values.append(round(127 * level ** 1.8))
            elif level < 0.1:
                values.append(0)
            else:
                index = 17 if hue == WHITE else round(hue) % 16 + 1  # white follows the 16 hues (seen on the MK3)
                values.append(4 * index + (2 if level >= 0.5 else 0))
        return values[16:41], values[:16], values[41:]


def frame(t, variant=0):
    """The lights `t` seconds into the show; `variant` (the idle loop's count) moves the
    colours on and mirrors every other time round."""
    f = Frame(shift=variant * 5 % 16)
    if t < 2.0:
        ignition(f, t)
    elif t < 4.0:
        spiral(f, t)
    elif t < 6.0:
        rainbow(f, t)
    elif t < GAP:
        build(f, t)
    elif t >= DROP:
        drop(f, t)
    if variant % 2:
        f.mirror()
    return f.encode()


OUTER_PADS = [p for p in PADS if p not in (5, 6, 9, 10)]
ANGLE = [math.atan2(y - PAD_CENTER[1], x - PAD_CENTER[0]) for x, y in PLACES]


def ignition(f, t):
    """Power on: a white flash rings out from the pads across the whole panel, then a
    heartbeat, each beat rippling out from the middle pads, while a radar sweeps round the
    panel, the outer pads sparkle, the group buttons chase, the strip glows open from the
    middle and the display buttons fill like a loading bar."""
    if t < 0.45:  # the power-on flash, racing out from the pads
        radius = t * 260
        for i, d in enumerate(DISTANCE):
            closeness = 1 - abs(d - radius) / 16
            if closeness > 0:
                f.light(i, WHITE if t < 0.25 else 9, closeness * (1 - t / 0.45) ** 0.5)
    for i, d in enumerate(DISTANCE):
        beat = SCORE.env("kick", t - d * 0.006, 0.2)
        f.light(i, 0 if d < 12 else 13, beat * (1.1 - d / 110) * (1.0 if COLORED[i] else 1.5))
    sweep = t * 2 * math.pi * 1.25  # the radar, round the pads' centre
    for i in range(len(PLACES)):
        if i in PADS:
            continue
        behind = (sweep - ANGLE[i]) % (2 * math.pi)
        if behind < 1.2:
            f.light(i, 9 if COLORED[i] else 0, 0.85 * (1 - behind / 1.2) * min(1.0, t / 0.3))
    for n, pad in enumerate(OUTER_PADS):  # sparkles round the edge, a new few each 16th
        flicker = random.Random(int(t / STEP) * 31 + n).random()
        if flicker < 0.3:
            f.light(pad, (n * 3 + int(t / STEP)) % 16, 0.45)
    chase(f, t, 0.0, hue_speed=6, level=0.8)
    swell = min(1.0, 0.35 + t / 2.0)
    for j, i in enumerate(STRIP):
        if abs(j - 12) < swell * 13:
            f.light(i, swell * 1.5, 0.45 + 0.55 * swell * (1 - abs(j - 12) / 13))
    for n, i in enumerate(DISPLAYS):
        f.light(i, 0, 0.8 * min(1, max(0, t / 2.0 * 8 - n)))
    for i in ENCODER:
        f.light(i, 0, SCORE.env("kick", t, 0.2))
    breath = SCORE.env("kick", t, 0.35)
    for i in SINGLE:  # the whole panel breathes with the heartbeat
        f.light(i, 0, 0.25 + 0.6 * breath)


def drawn_pads(f, t, level=0.4):
    """The pads the arpeggio has drawn in so far, round the spiral, staying lit: the pad
    grid assembling, as the screens draw their wireframes."""
    for k, n in enumerate(SCORE.kinds["arp"][:16]):
        if n.time <= t:
            f.light(SPIRAL[k], pitch_hue(n.pitch), level)


def scan(f, t, start, period=BEAT, width=10):
    """A band of light sweeping the white buttons left to right, once a beat."""
    front = ((t - start) % period) / period * 115 - 8
    for i in SINGLE:
        closeness = 1 - abs(PLACES[i][0] - front) / width
        if closeness > 0:
            f.light(i, 0, 0.95 * closeness)


def checklist(f, t, level=0.75):
    """The left-hand buttons checking in a row at a time, the newest flashing."""
    for row, lights in enumerate(CHECKLIST):
        begin = CHECK_IN + CHECK_EVERY * row
        if t >= begin:
            fresh = math.exp(-(t - begin) / 0.15)
            for i in lights:
                f.light(i, 0, level + (1 - level) * fresh)


def counter(f, t, start=4.2):
    """The display buttons filling up as the screens' boot counter climbs to 100."""
    progress = min(1.0, max(0.0, (t - start) / (GAP - 0.15 - start)))
    for n, i in enumerate(DISPLAYS):
        if n < progress * 8:
            f.light(i, 0, 0.8)


def arp_on_pads(f, t, scale=1.0):
    for age, n in SCORE.recent("arp", t, 0.6):
        f.light(SPIRAL[n.step % 16], pitch_hue(n.pitch), scale * n.vel * math.exp(-age / 0.22))


def chase(f, t, start, hue_speed=4.0, level=0.9):
    """One group button lit going round the block every 16th, a dimmer one behind; the
    encoder's four lights spin."""
    step = int((t - start) / STEP)
    for back, amount in ((0, level), (1, level * 0.45)):
        f.light(GROUPS[(step - back) % 8], ((step - back) * 2 + t * hue_speed) % 16, amount)
    f.light(ENCODER[step % 4], (t * 8) % 16, 1.0)


def spiral(f, t):
    """The arpeggio spirals round the pads in its notes' colours, kicks flash the strip and
    the group buttons, and every hat twinkles a random button."""
    arp_on_pads(f, t)
    drawn_pads(f, t)
    scan(f, t, 2.0)
    hue = pitch_hue(chord_at(t)[0])
    kick_level = SCORE.env("kick", t, 0.12)
    for i in STRIP:
        f.light(i, hue, kick_level)
    head = 12 + 12 * math.sin((t - 2.0) * math.pi * 2)  # a comet bouncing along the strip
    for j, i in enumerate(STRIP):
        f.light(i, (hue + 6) % 16, max(0, 1 - abs(j - head) / 3.5))
    for i in GROUPS:
        f.light(i, hue + 8, 0.7 * kick_level)
    chase(f, t, 2.0)
    for age, n in SCORE.recent("hat", t, 0.3):
        index = SCORE.kinds["hat"].index(n)
        f.light(HAT_LIGHTS[index], 0, n.vel * 1.6 * math.exp(-age / 0.08))
    _, note = SCORE.last("arp", t)
    if note:
        f.light(DISPLAYS[note.step % 8], 0, 0.6)


def shockwave(f, t, kind, speed=160, width=12):
    """Rings racing out from the pads across the whole panel, white at first."""
    for age, n in SCORE.recent(kind, t, 0.7):
        radius = age * speed
        for i, d in enumerate(DISTANCE):
            closeness = 1 - abs(d - radius) / width
            if closeness > 0:
                f.light(i, WHITE if age < 0.12 else pitch_hue(chord_at(n.time)[0]) + 4, n.vel * closeness * (1 - age / 0.7))


def rainbow(f, t):
    """A rainbow scrolls diagonally over the pads and along the strip, bands of light sweep
    across the buttons, and each snare (with its chord) fires a shockwave."""
    kick_level = SCORE.env("kick", t, 0.12)
    for p in PADS:
        f.light(p, ((p % 4 + p // 4) * 2 + (t - 4) * 12) % 16, 0.4)
    arp_on_pads(f, t)
    for j, i in enumerate(STRIP):
        f.light(i, (j * 0.64 + (t - 4) * 16) % 16, 0.35 + 0.65 * kick_level)
    front = ((t - 4) % 1.0) * 140 - 20
    for i in BUTTONS:
        f.light(i, (PLACES[i][0] / 6 + t * 6) % 16, max(0.04, 1 - abs(PLACES[i][0] - front) / 16) ** 2)
    chase(f, t, 4.0, hue_speed=10)
    shockwave(f, t, "snare")
    checklist(f, t)
    counter(f, t)


def build(f, t):
    """Everything climbs: the strip fills from blue to red, the pads fill round the spiral,
    the snare roll strobes the panel left and right, the encoder spins faster and faster."""
    p = (t - 6.0) / (GAP - 6.0)
    roll = SCORE.env("snare", t, 0.06)
    index, _ = SCORE.last("snare", t)
    lit = p * 25
    for j, i in enumerate(STRIP):
        if j < lit:
            f.light(i, 10 - 10 * p, 1.0 if j + 1 >= lit else 0.55)
    for k in range(int(p * 16) + 1):
        f.light(SPIRAL[k], (8 + k) % 16, 0.45 + 0.55 * roll)
    arp_on_pads(f, t)
    left = index % 2 == 0
    for i in SINGLE:
        if (PLACES[i][0] < 50) == left:
            f.light(i, 0, (0.55 + 0.45 * roll) * (0.5 + 0.5 * p))
    for n, i in enumerate(GROUPS):
        f.light(i, (n * 2 + (t - 6) * 40) % 16, 0.55 + 0.45 * roll)
    spin = int(10 * (t - 6.0) ** 2 + 4 * (t - 6.0))
    f.light(ENCODER[spin % 4], (spin * 3) % 16, 1.0)
    for n, i in enumerate(DISPLAYS):
        f.light(i, 0, 0.8 if n < p * 8 else 0)
    checklist(f, t, 0.5 + 0.5 * roll)  # everything checked in, charging with the roll
    counter(f, t)


def drop(f, t):
    """A white flash on every light, then a rainbow explosion out from the pads that fades
    as a sparkle falls through it."""
    age = t - DROP
    if age < 0.12:
        for i in range(len(PLACES)):
            f.light(i, WHITE, 1.0)
        return
    radius = age * 95
    for i, d in enumerate(DISTANCE):
        if d < radius:
            f.light(i, (d * 0.22 + age * 6) % 16, max(0, 1 - (radius - d) / 70))
    for j, i in enumerate(STRIP):
        if abs(j - 12) < 13 * (1 - age / 2):
            f.light(i, (abs(j - 12) + age * 10) % 16, 0.6)
    for age_note, n in SCORE.recent("sparkle", t, 0.8):
        f.light(15 - n.step * 2 if n.step < 8 else 0, pitch_hue(n.pitch), 2 * n.vel * math.exp(-age_note / 0.3))
    f.scale(max(0.0, 1 - age / (LENGTH - DROP - 0.1)) ** 1.1)
    land = min(1.0, max(0.0, (age - 0.5) / 0.4))
    fade = min(1.0, max(0.0, (LENGTH - 0.15 - t) / 0.5))
    if land > 0:  # the pads land in their own colours, the HUD online, round the spiral, then go
        for k, pad in enumerate(SPIRAL):
            if land * 16 > k:
                f.light(pad, pad, 0.9 * fade)


# --- playing it

MUSIC_AFTER = 10.0   # seconds without a touch before the lights dance to music the Mac plays


class LightShow:
    """Plays the show on the MK3, a frame at a time from the bridge's loop. While it plays,
    the bridge's own light changes are only remembered (mk3.MaschineMK3.lights_held), and
    any touch stops it and puts them back.

    With music playing on the Mac (mk3_music), the lights dance to it instead, MUSIC_AFTER
    seconds after the last touch, until it stops.

    `options`: sound (play the soundtrack at startup), idle_after (seconds untouched before
    the show loops; None never) and music (dance to the Mac's music). A dict, so it can be
    changed while running."""

    def __init__(self, device, options=None):
        self.device = device
        self.options = options if options is not None else {"sound": True, "idle_after": IDLE_AFTER, "music": True}
        self.start_time = None  # when frame 0 is (monotonic), while playing
        self.loop = False
        self.dancing = False    # to the Mac's music, rather than the built-in show
        self.screens = True     # whether the screens dance along, rather than power on with it
        self.power_up = None    # called with the start of each play the screens power on with,
                                # and with None if the music cuts one off (mk3_dashboard)
        self.player = None
        self.listener = None    # mk3_music.Listener, while options["music"]
        self.next_frame = 0.0
        self.rounds = 0
        self.last_activity = 0.0

    @property
    def playing(self):
        return self.start_time is not None

    def start(self, now, sound=False, loop=False, dance=False, screens=True):
        """Play the show (or, `dance`, dance to the Mac's music) from `now`; `screens`: the
        screens dance along, rather than playing the power-on in time with it."""
        self.stop(now)
        self.device.lights_held = True
        self.loop, self.dancing, self.screens, self.next_frame = loop, dance, screens, 0.0
        self.rounds = 1 if loop else 0  # times round the idle loop: each looks a little different
        self.player = play_sound() if sound and self.options.get("sound") else None
        self.start_time = now + (SOUND_LATENCY if self.player else 0.0)
        self._power_up()

    def _power_up(self, cut_off=False):
        if self.power_up and not self.screens and not self.dancing:
            self.power_up(None if cut_off else self.start_time)

    def stop(self, now):
        if self.player:
            self.player.terminate()
            self.player = None
        if self.playing:
            self.start_time = None
            self.dancing = False
            self.last_activity = now
            self.device.lights_held = False
            self.device.show()
            self.device.show_buttons()

    def close(self):
        if self.listener:
            self.listener.close()
            self.listener = None

    def activity(self, now):
        """Someone touched the MK3 (or the DAW played it a note)."""
        self.last_activity = now
        self.stop(now)

    def groove(self, now):
        """What the screens should dance to (an mk3_music.Groove), or None if no show is on."""
        import mk3_music
        if not self.screens:
            return None
        if self.dancing and self.listener:
            return self.listener.groove(now)
        if self.playing and not self.dancing:
            return mk3_music.score_groove((now - self.start_time) % LENGTH if self.loop else now - self.start_time, now)
        return None

    def _music(self):
        """Whether the Mac's playing music, listening for it while that's switched on."""
        import mk3_music
        if self.options.get("music") and not self.listener:
            self.listener = mk3_music.Listener()
        elif not self.options.get("music") and self.listener:
            self.close()
        return bool(self.listener and self.listener.music)

    def step(self, now, busy=False):
        """Call often. Starts the idle loop or the dance to music when it's time (not while
        `busy`, e.g. Live playing), and sends the next frame when one is due."""
        import mk3_music
        music = self._music() and not busy
        untouched = now - self.last_activity
        if not self.playing:
            if music and untouched >= MUSIC_AFTER:
                self.start(now, loop=True, dance=True)
            elif (idle_after := self.options.get("idle_after")) and not busy and untouched >= idle_after:
                self.start(now, loop=True, screens=False)  # the screens power on, over and over
            else:
                return
        elif self.dancing and not music:
            self.stop(now)
            return
        elif busy and self.loop:
            self.stop(now)
            return
        elif music and self.loop and not self.dancing:  # the idle loop gives way to the music
            self._power_up(cut_off=True)
            self.start(now, loop=True, dance=True)
        if self.dancing:
            if now >= self.next_frame and (groove := self.listener.groove(now)):
                self.next_frame = now + 1 / FPS
                self.device.show_frame(*mk3_music.music_frame(groove, now))
            return
        t = now - self.start_time
        if t >= LENGTH:
            if not self.loop:
                self.stop(now)
                return
            self.start_time += LENGTH * (t // LENGTH)
            self.rounds += int(t // LENGTH)
            t %= LENGTH
            self._power_up()
        if now >= self.next_frame:
            self.next_frame = now + 1 / FPS
            self.device.show_frame(*frame(max(t, 0.0), self.rounds if self.loop else 0))
