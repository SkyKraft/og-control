"""A drum kit and a synth inside OG Kontrol, so the MK3 plays sounds with no DAW open.

Every sound is synthesized with numpy when a kit is chosen (no samples), and a small mixer
plays them through the Mac's output with a few milliseconds' latency (sounddevice). In
drum mode the pads are the kit's 16 drums (laid out like General MIDI from note 36, so
every bank repeats it); in Keyboard and Chords mode they play the kit's synth at the
note's pitch. File turns it on, Shift + File picks the next kit.

Its output can be played with: a low-pass filter (the touch strip in Perform mode), a
stutter repeating the last slice in time (hold Macro), and bounced to a WAV file
(Shift + Rec without Live) in ~/Music/OG Kontrol.
"""
import threading
import time
import wave
from pathlib import Path

import numpy as np

import mk3_platform

RATE = 48000
VOICES = 24              # most sounds playing at once; the oldest goes first
HISTORY = RATE           # samples of output kept, for the stutter to repeat
BOUNCES = Path.home() / "Music" / "OG Kontrol"
DRUMS = ["kick", "rim", "snare", "clap", "snare 2", "tom low", "hat", "tom low 2",
         "hat pedal", "tom mid", "hat open", "tom mid 2", "tom high", "crash", "tom high 2", "ride"]


def seconds(duration):
    return np.arange(int(duration * RATE)) / RATE


def noise(n, seed, colour=0):
    """White noise, brightened by differencing `colour` times."""
    out = np.random.default_rng(seed).standard_normal(n + colour)
    for _ in range(colour):
        out = np.diff(out)
    return out[:n]


def env(t, decay, attack=0.001):
    return np.minimum(1, t / attack) * np.exp(-t / decay)


def sweep(t, start, end, fall):
    """A sine falling from `start` to `end` Hz (a drum's pitch drop)."""
    freq = end + (start - end) * np.exp(-t / fall)
    return np.sin(2 * np.pi * np.cumsum(freq) / RATE)


def kick(punch, low, decay, click):
    t = seconds(decay * 4)
    return sweep(t, punch, low, 0.03) * env(t, decay) + click * noise(len(t), 1, 1) * env(t, 0.002)


def snare(tone, decay, crack):
    t = seconds(decay * 4)
    return (0.6 * sweep(t, tone * 1.6, tone, 0.01) * env(t, decay * 0.4)
            + crack * noise(len(t), 2, 1) * env(t, decay))


def clap(decay):
    t = seconds(decay * 4 + 0.03)
    bursts = sum(env(np.maximum(t - d, 0), 0.008) * (t >= d) for d in (0, 0.011, 0.022))
    return noise(len(t), 3, 1) * (bursts + 0.6 * env(np.maximum(t - 0.03, 0), decay) * (t >= 0.03))


def hat(decay, seed=4):
    t = seconds(decay * 5)
    metal = sum(np.sign(np.sin(2 * np.pi * f * t)) for f in (205, 304, 369, 522, 540, 800))
    return (0.5 * noise(len(t), seed, 2) + 0.12 * metal * noise(len(t), seed + 1, 1)) * env(t, decay)


def tom(pitch, decay):
    t = seconds(decay * 4)
    return sweep(t, pitch * 1.5, pitch, 0.05) * env(t, decay) + 0.05 * noise(len(t), 5) * env(t, 0.01)


def rim():
    t = seconds(0.08)
    return (np.sin(2 * np.pi * 1700 * t) + 0.6 * np.sin(2 * np.pi * 820 * t)) * env(t, 0.012) + 0.3 * noise(len(t), 6, 1) * env(t, 0.004)


def cymbal(decay, seed=7):
    t = seconds(decay * 3)
    return hat(decay, seed)[:len(t)] * 0.8 + 0.2 * noise(len(t), seed + 2, 1) * env(t, decay * 0.7)


def drums(style):
    """The 16 drums for a kit style, in DRUMS order."""
    soft = style == "LOFI"
    k = {"808": kick(160, 48, 0.45, 0.2), "HOUSE": kick(220, 52, 0.28, 0.5), "LOFI": kick(120, 55, 0.22, 0.05)}[style]
    s = {"808": snare(190, 0.12, 0.8), "HOUSE": snare(210, 0.1, 1.0), "LOFI": snare(170, 0.09, 0.5)}[style]
    sounds = [k, rim(), s, clap(0.12 if style != "LOFI" else 0.08), snare(240, 0.08, 1.1),
              tom(80, 0.25), hat(0.03), tom(95, 0.25), hat(0.05, 8), tom(120, 0.22), hat(0.3, 9),
              tom(140, 0.22), tom(170, 0.2), cymbal(0.9), tom(200, 0.18), cymbal(0.5, 11)]
    if soft:  # dusty: everything darker and rounder
        sounds = [np.convolve(x, np.ones(6) / 6, "same") for x in sounds]
    return [normalise(x) for x in sounds]


def normalise(x, peak=0.9):
    top = np.max(np.abs(x)) or 1.0
    return (x * peak / top).astype(np.float32)


def midi_hz(note):
    return 440.0 * 2 ** ((note - 69) / 12)


def synth(style, note):
    """The kit's synth playing `note`: an 808 sub bass, a house organ stab, or a lo-fi
    electric piano."""
    f = midi_hz(note)
    if style == "808":
        t = seconds(1.2)
        x = np.sin(2 * np.pi * f * t + 2 * np.exp(-t / 0.02)) * env(t, 0.5, 0.003)
        x = np.tanh(2.5 * x)
    elif style == "HOUSE":
        t = seconds(0.5)
        x = sum(np.sin(2 * np.pi * f * h * t) / h ** 0.7 for h in (1, 2, 3, 4, 6, 8) if f * h < 16000)
        x = x * env(t, 0.16, 0.002)
    else:
        t = seconds(1.6)
        bell = np.sin(2 * np.pi * f * t + 1.5 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t / 0.3))
        x = (bell + 0.3 * np.sin(2 * np.pi * f * 3 * t) * np.exp(-t / 0.1)) * env(t, 0.6, 0.004)
        x = x * (1 + 0.15 * np.sin(2 * np.pi * 5 * t))  # a little tremolo
    return normalise(x, 0.6)


KITS = ["808", "HOUSE", "LOFI"]


def windows_stream(sounddevice, kind):
    """A stream's settings for WASAPI on Windows, whose default (MME) lags by a tenth of a
    second, converting to the device's own rate. Nothing elsewhere."""
    if not mk3_platform.WINDOWS:
        return {}
    for api in sounddevice.query_hostapis():
        if "WASAPI" in api["name"]:
            return {"device": api[f"default_{kind}_device"], "extra_settings": sounddevice.WasapiSettings(auto_convert=True)}
    return {}


class Kit:
    """Plays the kit's sounds through the Mac's output. play() is safe from any thread."""

    def __init__(self, open_stream=True):
        self.style = KITS[0]
        self.drums = drums(self.style)
        self.melodic = {}
        self.samples = [None] * 16  # sampled pads, in place of drums (mk3_sampler)
        self.keys_sample = None     # the sample Keyboard and Chords play pitched, or None
        self.keys_cache = {}
        self.voices = []          # [samples, position, gain]
        self.lock = threading.Lock()
        self.stream = None
        self.error = None
        self.cutoff = 1.0         # the filter, 0 (closed) to 1 (open)
        self.lows = [0.0, 0.0]    # its two stages' last outputs
        self.history = np.zeros(HISTORY, np.float32)
        self.stutter = None       # [the slice being repeated, position in it]
        self.bounce = None        # blocks of output, while bouncing
        if open_stream:
            self._open()

    def _open(self):
        try:
            import sounddevice
            self.stream = sounddevice.OutputStream(samplerate=RATE, channels=2, blocksize=128, latency="low",
                                                   dtype="float32", callback=self._callback,
                                                   **windows_stream(sounddevice, "output"))
            self.stream.start()
        except Exception as e:  # no PortAudio, no output device: say so, and stay quiet
            self.error = str(e)
            print(f"The built-in kit can't play: {e}")

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None

    def choose(self, style):
        if style != self.style:
            self.style, self.drums, self.melodic = style, drums(style), {}

    def set_sample(self, pad_index, samples):
        """Put a sample on a drum's place (0-15: as notes 36-51), or None to take it off."""
        self.samples[pad_index] = samples
        if samples is None and self.keys_sample is not None and not any(s is not None for s in self.samples):
            self.play_keys(None)

    def play_keys(self, samples):
        """Play `samples` pitched in Keyboard and Chords (None: the synth again)."""
        if samples is not self.keys_sample:
            self.keys_sample, self.keys_cache = samples, {}

    def sound(self, note, drum):
        """The samples for a note: a drum or sample (by its place in the 16), or the synth
        (or the chosen sample, pitched) at its pitch."""
        if drum:
            sample = self.samples[(note - 36) % 16]
            return sample if sample is not None else self.drums[(note - 36) % 16]
        if self.keys_sample is not None:
            if note not in self.keys_cache:
                import mk3_sampler
                self.keys_cache[note] = mk3_sampler.pitched(self.keys_sample, note - 60)
            return self.keys_cache[note]
        if note not in self.melodic:
            self.melodic[note] = synth(self.style, note)
        return self.melodic[note]

    def play(self, note, velocity, drum):
        samples = self.sound(note, drum)
        gain = (velocity / 127) ** 1.5
        with self.lock:
            if drum and (note - 36) % 16 in (6, 8):  # a closed hat chokes the open one
                open_hat = self.drums[10]
                self.voices = [v for v in self.voices if v[0] is not open_hat]
            self.voices.append([samples, 0, gain])
            del self.voices[:-VOICES]

    def mix(self, frames):
        """The next `frames` samples of everything playing, mono."""
        out = np.zeros(frames, np.float32)
        with self.lock:
            for voice in self.voices:
                samples, position, gain = voice
                part = samples[position:position + frames]
                out[:len(part)] += gain * part
                voice[1] += frames
            self.voices = [v for v in self.voices if v[1] < len(v[0])]
        out = self._filter(np.tanh(out))  # several loud hits at once: round off instead of clipping
        self.history = np.concatenate((self.history[frames:], out))
        if self.stutter:  # play the slice over and over instead
            piece, position = self.stutter
            index = (position + np.arange(frames)) % len(piece)
            out = piece[index]
            self.stutter[1] = (position + frames) % len(piece)
        if self.bounce is not None:
            self.bounce.append(out.copy())
        return out

    def _filter(self, x):
        """Two one-pole low-passes in a row, at the cutoff (80 Hz to 20 kHz); open, nothing."""
        if self.cutoff >= 0.99:
            self.lows = [float(x[-1])] * 2 if len(x) else self.lows
            return x
        hz = 80 * 2 ** (self.cutoff * 8)
        a = min(0.95, 1 - np.exp(-2 * np.pi * hz / RATE))
        b = 1 - a
        powers = b ** np.arange(1, len(x) + 1)  # one-pole, done for the whole block at once
        for stage in range(2):
            x = powers * (self.lows[stage] + a * np.cumsum(x / powers))
            self.lows[stage] = float(x[-1])
        return x.astype(np.float32)

    def start_stutter(self, seconds):
        """Repeat the last `seconds` of output until stop_stutter()."""
        n = max(64, min(HISTORY, int(seconds * RATE)))
        self.stutter = [self.history[-n:].copy(), 0]

    def stop_stutter(self):
        self.stutter = None

    def start_bounce(self):
        self.bounce = []

    def stop_bounce(self):
        """Stop bouncing: the WAV file written, or None if nothing was."""
        blocks, self.bounce = self.bounce, None
        if not blocks:
            return None
        BOUNCES.mkdir(parents=True, exist_ok=True)
        path = BOUNCES / time.strftime("OG Kontrol %Y-%m-%d %H.%M.%S.wav")
        samples = (np.clip(np.concatenate(blocks), -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(samples.tobytes())
        return path

    def _callback(self, outdata, frames, time_info, status):
        mono = self.mix(frames)
        outdata[:, 0] = mono
        outdata[:, 1] = mono


def describe(note):
    return DRUMS[(note - 36) % 16]

