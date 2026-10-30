"""Dancing to whatever the Mac is playing: a light show that follows the music.

app/audiotap (a little Swift program, built on first use from app/audiotap.swift) taps
everything the Mac plays through Core Audio and pipes it here. Listener turns it into a
Groove: a spectrum, the beat and its tempo, the kicks, snares and hi-hats apart, how
intense it is, and its breakdowns and drops. music_frame turns a Groove into lights; the
screens draw the same Groove (mk3_dashboard), and the built-in show makes one from its
score (score_groove), so both shows look alike.

Like a lighting rig at a gig: every 16 beats the pads move to another scene, picked for
how hard the music's going (an equalizer, shockwaves off the kicks, a rainbow rolling on
the beat, a strobe on the snares; a spiral or a slow breath when it's gentler). Over any
scene the kicks flash the strip, the snares strobe the white buttons from side to side,
the hats sparkle, the group buttons chase round on the beat and the display buttons show
the spectrum. When the kick drops out for a breakdown everything builds like a riser,
and when it comes back in, that's a drop: a white flash and a rainbow explosion.
"""
import math
import os
import random
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

import numpy as np

import mk3_platform
from mk3_lightshow import (COLORED, DISPLAYS, DISTANCE, ENCODER, GROUPS, PADS, PLACES, SINGLE, SPIRAL, STRIP,
                           WHITE, Frame, SCORE, chord_at, pitch_hue)

BANDS = 16              # spectrum bars, log-spaced from LOW_HZ to HIGH_HZ
LOW_HZ, HIGH_HZ = 40.0, 14000.0
BASS_HZ = 150.0         # kicks live below this
HOP = 512               # samples between analyses (~94 a second at 48 kHz)
WINDOW = 2048
SILENCE = 0.002         # RMS below this is silence
MUSIC_ON, MUSIC_OFF = 1.0, 3.0  # seconds of sound to count as music, and of silence to stop
MIN_BEAT = 0.27         # seconds: no faster than ~220 BPM
BEAT_MEMORY = 1.0       # seconds of beats a Groove carries
SCENE_BEATS = 16        # beats between scene changes
WAVE = 1024             # samples of the sound a Groove carries (as every 4th), for an oscilloscope
# The drums, by where they are in the spectrum: (bands, fewest seconds between hits)
KICK_BANDS, SNARE_BANDS, HAT_BANDS = slice(0, 4), slice(7, 13), slice(13, 16)  # <170 Hz, 0.5-4.6 kHz, above
KICK_GAP, SNARE_GAP, HAT_GAP = 0.2, 0.15, 0.07
BREAKDOWN_AFTER = 1.2   # seconds the kick's gone quiet before it counts as a breakdown
DROP_TIME = 2.0         # seconds a drop's explosion lasts
FAST, SLOW = 0.4, 8.0   # seconds: how quickly the short and long views of the bass follow it
KEY_MEMORY = 10.0       # seconds of harmony the key is judged on
KEY_WINDOW = 8192       # samples: a long look, to tell notes a semitone apart in the bass
KEY_SURE = 0.08         # how much better the best key must fit than the next to count
# Krumhansl-Kessler key profiles: how much each note of the scale is heard in a key
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
TEMPO_MEMORY = 8.0      # seconds of onsets the tempo is judged on
HEARD_MEMORY = 20.0     # seconds of what's been heard kept, for sampling it
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # audiotap.exe has no console to show
RESTART_AFTER = 5.0     # seconds before restarting audiotap if it stops, doubling up to
RESTART_MAX = 300.0     # this while it keeps failing (e.g. before macOS 14.2, which has no taps)
SOURCE = Path(__file__).resolve().parent / "app" / "audiotap.swift"


class Groove(NamedTuple):
    """What the music's doing at a moment: the lights and the screens both draw this. The
    hits are (age in seconds, strength 0-1), newest last."""
    bands: tuple        # BANDS levels 0-1, low to high
    level: float        # overall loudness 0-1
    beats: tuple        # the beat (mostly kicks, but whatever drives the music)
    count: int          # beats so far
    bpm: float          # 0 if unknown
    hue: float          # the colour 0-16 of this part of the song
    title: str = "AUDIO REACTIVE"
    kicks: tuple = ()
    snares: tuple = ()
    hats: tuple = ()
    energy: float = 0.5   # how hard it's going lately, 0-1
    scene: int = 0        # which of SCENES
    building: float = None  # seconds into a breakdown, or None
    drop: float = None      # seconds since a drop, while it lasts, or None
    wave: tuple = ()        # the last few hundredths of a second of the sound itself, -1 to 1

    def pulse(self, decay=0.15):
        """How much the latest beat is still ringing, 0-1."""
        return ring(self.beats, decay)


def ring(hits, decay):
    """How much the latest of some hits is still ringing, 0-1."""
    return max((s * math.exp(-age / decay) for age, s in hits), default=0.0)


def tap_command():
    """The audiotap program to run, building it from source if needed; None if it can't."""
    if mk3_platform.WINDOWS:  # the built-in kit's sound is heard too: there's no leaving it out
        if getattr(sys, "frozen", False):
            path = Path(sys.executable).parent / "audiotap.exe"
            return [str(path)] if path.exists() else None
        return [sys.executable, str(Path(__file__).resolve().parent / "mk3_audiotap_win.py")]
    leave_out = ["--exclude", str(os.getpid())]  # our own sound: the built-in kit
    if getattr(sys, "frozen", False):
        path = Path(sys._MEIPASS) / "audiotap"
        return [str(path), *leave_out] if path.exists() else None
    path = SOURCE.parent.parent / "build" / "audiotap"
    if not path.exists() or path.stat().st_mtime < SOURCE.stat().st_mtime:
        path.parent.mkdir(exist_ok=True)
        try:
            subprocess.run(["swiftc", "-O", "-target", "arm64-apple-macos14.2", str(SOURCE), "-o", str(path)],
                           check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"Can't build audiotap, so no dancing to music: {e}")
            return None
    return [str(path), *leave_out]


class Onsets:
    """Hits in some bands of the spectrum: their flux (how much louder they got) over an
    adaptive threshold, at least `gap` seconds apart, and not much weaker than the strongest
    lately (so a loud kick spilling into the snare's bands isn't a snare)."""

    def __init__(self, bands, gap, rate, weights=None, floor=0.0):
        self.bands, self.gap, self.floor = bands, gap, floor  # floor: of the strongest lately
        self.weights = weights
        self.history = deque(maxlen=round(1.5 * rate / HOP))
        self.hits = deque()  # (time, strength)
        self.strongest = 0.0
        self.fade = 1 - HOP / rate / 4  # forgets the strongest over ~4 s

    def feed(self, rise, now, sound):
        """`rise`: each band's flux this hop. Returns the strength of a hit, or 0."""
        part = rise[self.bands]
        flux = float(np.sum(part * self.weights) if self.weights is not None else np.sum(part))
        history = np.array(self.history) if self.history else np.zeros(1)
        self.history.append(flux)
        self.strongest = max(flux, self.strongest * self.fade)
        threshold = max(history.mean() + 1.4 * history.std() + 0.3, self.floor * self.strongest)
        last = self.hits[-1][0] if self.hits else -1.0
        strength = 0.0
        if sound and len(history) > 20 and flux > threshold and now - last > self.gap:
            strength = min(1.0, 0.45 + 0.55 * (flux - threshold) / (threshold + 1e-9))
            self.hits.append((now, strength))
        while self.hits and now - self.hits[0][0] > BEAT_MEMORY:
            self.hits.popleft()
        return strength

    def recent(self, now):
        return tuple((now - t, s) for t, s in self.hits if now >= t)


SCENES_HARD = ("shockwaves", "rainbow", "strobe", "equalizer")
SCENES_SOFT = ("spiral", "breathe", "equalizer")


class Analyser:
    """Samples in, Grooves out: the spectrum; the beat (spectral flux weighted to the
    bass) and the tempo from the gaps between beats; kicks, snares and hats apart; how
    intense it is; breakdowns (the bass dropping away) and drops (it coming back)."""

    def __init__(self, rate):
        self.rate = rate
        self.buffer = np.zeros(WINDOW, np.float32)
        self.window = np.hanning(WINDOW).astype(np.float32)
        freqs = np.fft.rfftfreq(WINDOW, 1 / rate)
        edges = np.geomspace(LOW_HZ, HIGH_HZ, BANDS + 1)
        self.band_bins = [np.nonzero((freqs >= lo) & (freqs < hi))[0] for lo, hi in zip(edges, edges[1:])]
        self.band_bins = [bins if len(bins) else np.array([np.argmin(abs(freqs - lo))])
                          for bins, lo in zip(self.band_bins, edges)]
        self.peaks = np.full(BANDS, 1e-3)  # each band's recent loudest, for auto gain
        self.previous = None
        self.beat = Onsets(slice(0, BANDS), MIN_BEAT, rate, np.where(edges[:-1] < BASS_HZ, 3.0, 1.0))
        self.kick = Onsets(KICK_BANDS, KICK_GAP, rate, floor=0.3)
        self.snare = Onsets(SNARE_BANDS, SNARE_GAP, rate, floor=0.55)  # kicks spill into its bands
        self.hat = Onsets(HAT_BANDS, HAT_GAP, rate, floor=0.3)
        self.level = 0.0
        self.peak_level = 1e-3
        self.energy = 0.5
        self.loudness = 0.0  # a second's average RMS, and its loudest lately, for energy
        self.loudest = 1e-3
        self.bands = np.zeros(BANDS)
        self.count = 0
        self.gaps = deque(maxlen=12)
        self.onsets = deque(maxlen=round(TEMPO_MEMORY * rate / HOP))  # how much louder each hop got
        self.bass_fast = self.bass_slow = 0.0
        self.quiet_bass_since = None   # when the bass dropped away
        self.breakdown_since = None
        self.drop_at = None
        self.scene, self.scene_from, self.scene_turn = "equalizer", 0, 0
        self.hue = 0.0
        long_freqs = np.fft.rfftfreq(KEY_WINDOW, 1 / rate)
        pitched = (long_freqs > 80) & (long_freqs < 4000)  # each bin's note name (pitch class)
        classes = (np.round(12 * np.log2(np.maximum(long_freqs, 1) / 440)).astype(int) + 9) % 12  # A is 9
        self.chroma_map = np.zeros((12, len(long_freqs)), np.float32)
        self.chroma_map[classes[pitched], np.nonzero(pitched)[0]] = 1
        self.chroma = np.zeros(12)
        self.long = np.zeros(KEY_WINDOW, np.float32)
        self.long_window = np.hanning(KEY_WINDOW).astype(np.float32)
        self.hops = 0
        self.sound_since = None    # when the current stretch of sound began
        self.quiet_since = 0.0
        self.music = False

    def feed(self, samples, now):
        """A hop of samples, arriving at `now`."""
        self.buffer = np.concatenate((self.buffer[len(samples):], samples))
        rms = float(np.sqrt(np.mean(samples ** 2)))
        sound = rms > SILENCE
        if sound:
            self.quiet_since = None
            self.sound_since = self.sound_since or now
        else:
            self.quiet_since = self.quiet_since or now
        if self.music:
            self.music = not (self.quiet_since and now - self.quiet_since > MUSIC_OFF)
        else:
            self.music = bool(self.sound_since and not self.quiet_since and now - self.sound_since > MUSIC_ON)
        if self.quiet_since:
            self.sound_since = None
        spectrum = np.abs(np.fft.rfft(self.buffer * self.window))
        energy = np.array([np.sqrt(np.mean(spectrum[bins] ** 2)) for bins in self.band_bins])
        self.peaks = np.maximum(energy, self.peaks * 0.9985)  # forgets a loud bit over ~10 s
        target = np.clip(energy / self.peaks, 0, 1) ** 0.8
        self.bands = np.where(target > self.bands, target, self.bands * 0.86)  # jump up, fall back
        self.peak_level = max(rms, self.peak_level * 0.9993)
        self.level = max(min(1.0, rms / self.peak_level), self.level * 0.9)
        dt = HOP / self.rate
        self.loudness += (rms - self.loudness) * dt / 1.0
        self.loudest = max(self.loudness, self.loudest * (1 - dt / 20))  # forgets over ~20 s
        self.energy = min(1.0, self.loudness / self.loudest)
        self.long = np.concatenate((self.long[len(samples):], samples))
        self.hops += 1
        if sound and self.hops % 4 == 0:  # the harmony, for the key, a few times a second
            notes = self.chroma_map @ np.abs(np.fft.rfft(self.long * self.long_window))
            self.chroma += (notes / (notes.sum() or 1) - self.chroma) * 4 * HOP / self.rate / KEY_MEMORY
        compressed = np.log1p(100 * energy / self.peaks)
        if self.previous is None:  # nothing to compare the first hop with
            self.previous = compressed
        rise = np.maximum(0, compressed - self.previous)
        self.previous = compressed
        last = self.beat.hits[-1][0] if self.beat.hits else -1.0
        self.onsets.append(float(np.sum(rise[self.beat.bands] * self.beat.weights)))
        if self.beat.feed(rise, now, sound):
            if last > 0 and now - last < 2.0:
                self.gaps.append(now - last)
            self.count += 1
            if self.count - self.scene_from >= SCENE_BEATS:
                self._next_scene()
        kick = self.kick.feed(rise, now, sound)
        self.snare.feed(rise, now, sound)
        self.hat.feed(rise, now, sound)
        self._sections(float(np.sum(energy[KICK_BANDS])), kick, now, dt)

    def _sections(self, bass, kick, now, dt):
        """Breakdowns (the bass gone for a while) and drops (the kick coming back in hard)."""
        self.bass_fast += (bass - self.bass_fast) * dt / FAST
        self.bass_slow += (bass - self.bass_slow) * dt / SLOW
        if self.breakdown_since and kick:  # the kick's back: the drop
            self.breakdown_since = self.quiet_bass_since = None
            self.drop_at = now
            self.hue = (self.hue + 5) % 16  # a new part of the song: new colours
            self._next_scene(hard=True)
        elif self.bass_fast < 0.3 * self.bass_slow and self.music:
            self.quiet_bass_since = self.quiet_bass_since or now
            if now - self.quiet_bass_since > BREAKDOWN_AFTER and not self.breakdown_since:
                self.breakdown_since = self.quiet_bass_since
        else:
            self.quiet_bass_since = None
            if self.breakdown_since and self.bass_fast > 0.6 * self.bass_slow:
                self.breakdown_since = None  # it came back gently: no drop

    def _next_scene(self, hard=None):
        """Every SCENE_BEATS beats (and on a drop), another scene, suiting how hard it's going."""
        hard = self.energy > 0.6 if hard is None else hard
        pool = SCENES_HARD if hard else SCENES_SOFT
        self.scene_turn += 1
        choice = pool[self.scene_turn % len(pool)]
        if choice == self.scene:
            choice = pool[(self.scene_turn + 1) % len(pool)]
        self.scene, self.scene_from = choice, self.count
        if self.scene_turn % 2 == 0:
            self.hue = (self.hue + 3) % 16

    def key(self):
        """The song's key as (root 0-11, minor?, how sure 0-1), or None if it isn't clear."""
        if not self.music or not self.chroma.any():
            return None
        fits = []
        for root in range(12):
            heard = np.roll(self.chroma, -root)
            for minor, profile in ((False, MAJOR_PROFILE), (True, MINOR_PROFILE)):
                fits.append((float(np.corrcoef(heard, profile)[0, 1]), root, minor))
        fits.sort(reverse=True)
        best, root, minor = fits[0]
        relative = ((root + 3) % 12, False) if minor else ((root + 9) % 12, True)  # the same notes
        second = next(fit for fit, r, m in fits[1:] if (r, m) != relative)
        return (root, minor, best - second) if best - second >= KEY_SURE * best else None

    def clock(self):
        """(BPM, when the last beat was) for playing in time with the music, or None."""
        bpm = self.bpm()
        if not self.music or not bpm or not self.beat.hits:
            return None
        return bpm, self.beat.hits[-1][0]

    def bpm(self):
        """The tempo: how often the music's onsets repeat (their autocorrelation, leaning
        towards the tempos songs usually have), once there are a few seconds; until then from
        the gaps between beats, folded into 80-170 BPM; 0 if unsure."""
        if len(self.onsets) >= self.onsets.maxlen // 2:
            envelope = np.array(self.onsets) - np.mean(self.onsets)
            hop = HOP / self.rate
            lags = np.arange(int(60 / 180 / hop), int(60 / 70 / hop) + 1)
            strength = np.array([np.dot(envelope[:-lag], envelope[lag:]) / (len(envelope) - lag) for lag in lags])
            bpms = 60 / (lags * hop)
            likely = strength * np.exp(-0.5 * (np.log2(bpms / 120) / 0.5) ** 2)  # around 120, an octave either way
            if likely.max() > 0:
                best = int(np.argmax(likely))
                if 0 < best < len(lags) - 1:  # between lags, for a steadier number
                    a, b, c = likely[best - 1:best + 2]
                    shift = 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0.0
                    return 60 / ((lags[best] + shift) * hop)
                return float(bpms[best])
        if len(self.gaps) < 4:
            return 0.0
        gap = float(np.median(self.gaps))
        while gap > 60 / 80:
            gap /= 2
        while gap < 60 / 170:
            gap *= 2
        return 60 / gap

    def groove(self, now):
        drop = now - self.drop_at if self.drop_at and now - self.drop_at < DROP_TIME else None
        building = now - self.breakdown_since if self.breakdown_since else None
        return Groove(tuple(float(b) for b in self.bands), self.level, self.beat.recent(now), self.count, self.bpm(),
                      (self.hue + now * 0.15) % 16, kicks=self.kick.recent(now), snares=self.snare.recent(now),
                      hats=self.hat.recent(now), energy=self.energy, scene=SCENES.index(self.scene),
                      building=building, drop=drop,
                      wave=tuple(float(v) for v in np.clip(self.buffer[-WAVE:] / (2 * self.peak_level), -1, 1)[::4]))


class Listener:
    """Runs audiotap and an Analyser on a thread. `music` says whether something's playing
    (sound for MUSIC_ON seconds, until MUSIC_OFF seconds of silence)."""

    def __init__(self, command=None):
        self.command = command or tap_command()
        self.analyser = None
        self.process = None
        self.running = True
        self.lock = threading.Lock()
        self.heard_blocks = deque()  # what's been heard, for sampling it
        self.heard_at = 0.0
        self.thread = threading.Thread(target=self._run, daemon=True)
        if self.command:
            self.thread.start()

    @property
    def music(self):
        return bool(self.analyser and self.analyser.music)

    def key(self):
        with self.lock:
            return self.analyser.key() if self.analyser else None

    def clock(self):
        with self.lock:
            return self.analyser.clock() if self.analyser else None

    def heard(self):
        """The last HEARD_MEMORY seconds of the Mac's sound: (mono samples, their rate, the
        monotonic time of the last one), or None before anything's been heard."""
        with self.lock:
            if not self.analyser or not self.heard_blocks:
                return None
            return np.concatenate(self.heard_blocks), self.analyser.rate, self.heard_at

    def groove(self, now):
        with self.lock:
            return self.analyser.groove(now) if self.analyser else None

    def close(self):
        self.running = False
        if self.process:
            self.process.terminate()

    def _run(self):
        delay = RESTART_AFTER
        while self.running:
            try:
                self.process = subprocess.Popen(self.command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                                creationflags=NO_WINDOW)
                line = self.process.stdout.readline().decode().split()
                if len(line) != 2 or line[0] != "rate":
                    raise OSError(self.process.stderr.read().decode().strip() or "audiotap didn't start")
                with self.lock:
                    self.analyser = Analyser(int(line[1]))
                delay = RESTART_AFTER
                while self.running:
                    data = self.process.stdout.read(HOP * 4)
                    if len(data) < HOP * 4:
                        raise OSError(self.process.stderr.read().decode().strip() or "audiotap stopped")
                    samples = np.frombuffer(data, np.float32)
                    with self.lock:
                        now = time.monotonic()
                        self.analyser.feed(samples, now)
                        self.heard_blocks.append(samples)
                        self.heard_at = now
                        if len(self.heard_blocks) * HOP > HEARD_MEMORY * self.analyser.rate:
                            self.heard_blocks.popleft()
            except OSError as e:
                if self.running:
                    print(f"Listening to the Mac's sound: {e}; trying again in {delay:.0f} s")
            finally:
                with self.lock:
                    self.analyser = None
                if self.process:
                    self.process.terminate()
                    self.process.wait()
            if self.running:
                time.sleep(delay)
                delay = min(RESTART_MAX, delay * 2)


# --- the built-in show's music, as a Groove

def score_groove(t, now):
    """The built-in show `t` seconds in, as the screens see music: its kicks are the beats,
    the drums the lows and mids, the arpeggio and hats the highs; the roll is a build-up
    and the drop's a drop."""
    kick, snare = SCORE.env("kick", t, 0.18), SCORE.env("snare", t, 0.12)
    hat, stab = SCORE.env("hat", t, 0.05), SCORE.env("stab", t, 0.3)
    bands = [0.0] * BANDS
    for i in range(BANDS):
        low = kick * max(0, 1 - i / 4)
        mid = max(snare, stab) * max(0, 1 - abs(i - 7) / 5)
        high = hat * max(0, 1 - abs(i - 13) / 3)
        bands[i] = min(1.0, max(low, mid, high))
    for age, n in SCORE.recent("arp", t, 0.4):  # each arp note lights its bar
        i = min(BANDS - 1, max(0, (n.pitch - 45) // 3))
        bands[i] = max(bands[i], n.vel * math.exp(-age / 0.15))
    if t >= 8.0:  # the drop: everything, fading
        fade = max(0.0, 1 - (t - 8.0) / 2.0)
        bands = [max(b, fade * (0.9 - 0.03 * i)) for i, b in enumerate(bands)]
    hits = lambda kind: tuple((age, n.vel) for age, n in SCORE.recent(kind, t, BEAT_MEMORY))
    count = sum(1 for n in SCORE.kinds["kick"] if n.time <= t)
    return Groove(tuple(bands), max(bands), hits("kick"), count, 120.0, pitch_hue(chord_at(max(t, 2.0))[0]),
                  "LIGHT SHOW", kicks=hits("kick"), snares=hits("snare"), hats=hits("hat"), energy=0.7,
                  building=t - 6.0 if 6.0 <= t < 8.0 else None, drop=t - 8.0 if t >= 8.0 else None)


# --- the lights

def music_frame(groove, now):
    """The lights for a Groove: (strip, pads, buttons) for MaschineMK3.show_frame."""
    f = Frame()
    pulse = groove.pulse()
    hue = groove.hue
    if groove.drop is not None:
        explosion(f, groove, now)
    elif groove.building is not None:
        riser(f, groove, now)
    else:
        SCENE_DRAW[SCENES[groove.scene]](f, groove, pulse, hue, now)
        meter(f, groove, hue)
    chase(f, groove, pulse, hue)
    drums(f, groove, hue, now)
    for n, i in enumerate(DISPLAYS):  # the spectrum, two bands a button
        f.light(i, 0, max(groove.bands[2 * n], groove.bands[2 * n + 1]) ** 1.5)
    return f.encode()


def equalizer(f, groove, pulse, hue, now):
    """The pads as a 4-band equalizer, bass on the left, rising from the bottom row; a
    kick flashes the lot white."""
    for column in range(4):
        level = max(groove.bands[column * 4:column * 4 + 4])
        height = level * 4
        for row in range(4):  # row 0 is the top
            fill = height - (3 - row)
            if fill > 0:
                f.light(row * 4 + column, (hue + column * 3 + (3 - row)) % 16, 0.35 + 0.65 * min(1.0, fill))
    kick = ring(groove.kicks, 0.1)
    for p in PADS:
        f.light(p, WHITE, 0.7 * kick ** 3)


def shockwaves(f, groove, pulse, hue, now):
    """Every kick fires a ring out from the pads across the whole panel; the pads glow with
    the bass in between."""
    bass = max(groove.bands[:4])
    for p in PADS:
        f.light(p, (hue + DISTANCE[p] * 0.1) % 16, 0.15 + 0.5 * bass)
    for age, strength in groove.kicks or groove.beats:
        radius = age * 150
        for i, d in enumerate(DISTANCE):
            closeness = 1 - abs(d - radius) / 12
            if closeness > 0:
                f.light(i, WHITE if age < 0.08 else (hue + 4) % 16, strength * closeness * (1 - age / BEAT_MEMORY))


def rainbow(f, groove, pulse, hue, now):
    """A rainbow rolling diagonally over the pads, a step on every beat, bright on the kick."""
    kick = ring(groove.kicks or groove.beats, 0.15)
    for p in PADS:
        row, column = divmod(p, 4)
        f.light(p, (hue + (row + column) * 2 + groove.count * 2) % 16, 0.35 + 0.65 * kick)


def strobe(f, groove, pulse, hue, now):
    """The snares strobe the pads white, left half then right; the kicks light the middle
    four in the song's colour; the hats flick random pads."""
    for n, (age, strength) in enumerate(groove.snares):
        if age < 0.1:
            side = (len(groove.snares) - n + groove.count) % 2
            for p in PADS:
                if (p % 4 < 2) == bool(side):
                    f.light(p, WHITE, strength)
    kick = ring(groove.kicks or groove.beats, 0.12)
    for p in (5, 6, 9, 10):
        f.light(p, hue, kick)
    for age, strength in groove.hats:
        if age < 0.08:
            f.light(random.Random(round(age * 1e6) ^ groove.count).choice(PADS), (hue + 8) % 16, 0.5 * strength)


def spiral(f, groove, pulse, hue, now):
    """A comet stepping round the pads, one pad a beat, its tail in the music's colours."""
    for back in range(6):
        pad = SPIRAL[(groove.count - back) % 16]
        f.light(pad, (hue + back * 2) % 16, (1.0 if back == 0 else 0.7 - 0.1 * back) * (0.5 + 0.5 * pulse))
    mids = sum(groove.bands[5:11]) / 6
    for p in PADS:
        f.light(p, (hue + 8) % 16, 0.3 * mids)


def breathe(f, groove, pulse, hue, now):
    """Gentle: the pads breathe slowly in a gradient of the song's colour, swelling with it."""
    breath = 0.5 + 0.5 * math.sin(now * 1.6)
    for p in PADS:
        row, column = divmod(p, 4)
        f.light(p, (hue + (row + column) * 0.7) % 16, 0.2 + 0.5 * breath * (0.5 + groove.level))


SCENES = ("equalizer", "shockwaves", "rainbow", "strobe", "spiral", "breathe")
SCENE_DRAW = {name: globals()[name] for name in SCENES}


def riser(f, groove, now):
    """A breakdown: everything builds. The strip fills from blue to red, the pads fill
    round the spiral, the buttons strobe faster and faster and the encoder spins up."""
    p = min(1.0, groove.building / 8.0)  # most build-ups are eight bars or so: say eight seconds
    lit = 2 + p * 23
    for j, i in enumerate(STRIP):
        if j < lit:
            f.light(i, 10 - 10 * p, 1.0 if j + 1 >= lit else 0.55)
    breath = 0.5 + 0.5 * math.sin(now * (3 + 12 * p))
    for k in range(int(p * 16) + 1):
        f.light(SPIRAL[k], (groove.hue + k) % 16, 0.4 + 0.6 * breath * groove.level)
    rate = 2 + 14 * p * p  # flashes a second
    if int(now * rate) % 2:
        for i in SINGLE:
            if (PLACES[i][0] < 50) == bool(int(now * rate / 2) % 2):
                f.light(i, 0, 0.3 + 0.7 * p)
    spin = int(now * (4 + 30 * p))
    f.light(ENCODER[spin % 4], (spin * 3) % 16, 1.0)


def explosion(f, groove, now):
    """A drop: a white flash on every light, then a rainbow explosion out from the pads,
    fading, with the kicks still firing shockwaves through it."""
    age = groove.drop
    if age < 0.12:
        for i in range(len(PLACES)):
            f.light(i, WHITE, 1.0)
        return
    radius = age * 110
    fade = max(0.0, 1 - age / DROP_TIME) ** 0.6
    for i, d in enumerate(DISTANCE):
        if d < radius:
            f.light(i, (d * 0.22 + age * 6 + groove.hue) % 16, fade * max(0.6, 1 - (radius - d) / 120))
    for j, i in enumerate(STRIP):
        f.light(i, (abs(j - 12) + age * 10 + groove.hue) % 16, 0.9 * fade)
    shockwaves(f, groove, 0.0, groove.hue, now)


def drums(f, groove, hue, now):
    """Over any scene: kicks flash the strip, snares strobe the white buttons from side to
    side, hats sparkle on them."""
    kick = ring(groove.kicks, 0.1)
    if kick > 0.3 and groove.building is None:
        for i in STRIP:
            f.light(i, hue, kick)
    for n, (age, strength) in enumerate(groove.snares):
        side = (len(groove.snares) - n) % 2
        for i in SINGLE:
            if (PLACES[i][0] < 50) == bool(side):
                f.light(i, 0, strength * math.exp(-age / 0.08))
    for age, strength in groove.hats:
        rng = random.Random(round((now - age) * 1000))  # each hat its own few buttons
        for _ in range(3):
            f.light(rng.choice(SINGLE), 0, 0.8 * strength * math.exp(-age / 0.06))


def meter(f, groove, hue):
    """The touch strip: a level meter opening out from the middle, hotter as it's louder."""
    half = groove.level * 12.5
    for j, i in enumerate(STRIP):
        distance = abs(j - 12)
        if distance < half:
            f.light(i, (hue + distance * 0.5) % 16, 0.5 + 0.5 * (1 - distance / 13))


def chase(f, groove, pulse, hue):
    """A group button lit going round the block on every beat, the encoder spinning."""
    step = groove.count
    for back, amount in ((0, 0.6 + 0.4 * pulse), (1, 0.35)):
        f.light(GROUPS[(step - back) % 8], (hue + (step - back) * 2) % 16, amount)
    f.light(ENCODER[step % 4], (hue + 8) % 16, 0.6 + 0.4 * pulse)
    for i in range(len(PLACES)):
        if COLORED[i] and i not in GROUPS and i not in ENCODER and i >= 41:
            f.light(i, hue, 0.4 * pulse)  # the browser button
