"""Sampling onto the pads: chop whatever the Mac is playing (Browser), or record from the
audio input (hold Select and a pad). The samples play through the built-in kit in place
of its drums, and in Keyboard mode the last one hit plays pitched across the pads.

Sample the Mac takes the last two bars before the music's latest beat (mk3_music hears
the tempo; without one, the last four seconds) and cuts them into 16 equal slices, bottom
left first. Samples are kept as WAVs in the app's settings folder and come back next time.
"""
import threading
import time
import wave
from pathlib import Path

import numpy as np

import mk3_platform
from mk3_kit import RATE, windows_stream

FOLDER = mk3_platform.SUPPORT / "samples"
BARS = 2
FADE = int(0.003 * RATE)     # samples faded in and out of each slice, against clicks
LONGEST_TAKE = 10.0          # seconds of recording onto a pad at most
QUIET = 0.02                 # a recording starts at the first sound louder than this


def resample(samples, rate, to=RATE):
    if rate == to or not len(samples):
        return samples.astype(np.float32)
    positions = np.arange(0, len(samples) - 1, rate / to)
    return np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)


def tidy(samples, peak=0.85):
    """Faded at both ends and brought up to `peak`."""
    out = samples.astype(np.float32).copy()
    n = min(FADE, len(out) // 2)
    if n:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        out[:n] *= ramp
        out[-n:] *= ramp[::-1]
    top = float(np.max(np.abs(out))) if len(out) else 0.0
    return out * (peak / top) if top > 1e-4 else out


def chop(audio, rate, end, clock=None):
    """16 slices of the `audio` (mono, at `rate`, its last sample at monotonic time `end`):
    with `clock` (BPM, a beat's time), the two bars up to the latest beat; else the last
    four seconds. Returns (slices at RATE, description)."""
    if clock:
        bpm, beat_at = clock
        beat = 60 / bpm
        last = beat_at + int((end - beat_at) / beat) * beat  # the latest beat that's been heard
        stop = len(audio) - int((end - last) * rate)
        length = int(BARS * 4 * beat * rate)
        description = f"{BARS} BARS AT {bpm:.0f} BPM"
    else:
        stop, length = len(audio), int(4.0 * rate)
        description = "LAST 4 SECONDS"
    start = max(0, stop - length)
    piece = audio[start:stop]
    if len(piece) < 16:
        return [], description
    size = len(piece) // 16
    return [tidy(resample(piece[i * size:(i + 1) * size], rate)) for i in range(16)], description


def trim(samples, quiet=QUIET):
    """A recording from its first sound."""
    loud = np.nonzero(np.abs(samples) > quiet)[0]
    if not len(loud):
        return samples[:0]
    return samples[max(0, loud[0] - int(0.005 * RATE)):]


def pitched(samples, semitones):
    """The sample played `semitones` higher (or lower), by playing it faster (or slower)."""
    if semitones == 0:
        return samples
    return resample(samples, RATE * 2 ** (semitones / 12))


def save(pad, samples, folder=None):
    folder = folder or FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / f"pad_{pad + 1:02d}.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def forget(folder=None):
    for path in (folder or FOLDER).glob("pad_*.wav"):
        path.unlink()


def load(folder=None):
    """The saved samples: a list of 16, None where a pad has none."""
    folder = folder or FOLDER
    samples = [None] * 16
    for pad in range(16):
        path = folder / f"pad_{pad + 1:02d}.wav"
        try:
            with wave.open(str(path)) as f:
                data = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32767
                samples[pad] = resample(data, f.getframerate())
        except (OSError, wave.Error, EOFError):
            pass
    return samples


class Recorder:
    """Records from the Mac's audio input (a mic or a line in on your interface) while a
    pad's held. The first time, macOS asks to allow the microphone."""

    def __init__(self):
        self.stream = None
        self.blocks = []
        self.started = 0.0
        self.error = None

    @property
    def recording(self):
        return self.stream is not None

    def start(self):
        try:
            import sounddevice
            self.blocks, self.started = [], time.monotonic()
            self.stream = sounddevice.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                                  callback=lambda data, *_: self.blocks.append(data[:, 0].copy()),
                                                  **windows_stream(sounddevice, "input"))
            self.stream.start()
        except Exception as e:  # no input device, or not allowed
            self.stream, self.error = None, str(e)
            print(f"Can't record from the input: {e}")

    def stop(self):
        """Stop: the take, from its first sound, or None if nothing was heard."""
        if not self.stream:
            return None
        self.stream.stop()
        self.stream.close()
        self.stream = None
        take = trim(np.concatenate(self.blocks)[:int(LONGEST_TAKE * RATE)] if self.blocks else np.zeros(0))
        return tidy(take) if len(take) > RATE // 50 else None

    def too_long(self, now):
        return self.recording and now - self.started > LONGEST_TAKE


def in_background(work, done):
    """Run `work` on a thread, then `done` with its result (saving WAVs mustn't stall the pads)."""
    threading.Thread(target=lambda: done(work()), daemon=True).start()
