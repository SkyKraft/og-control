"""audiotap on Windows (the Mac's is app/audiotap.swift): hears what Windows plays, through
WASAPI loopback, with no loopback driver. Writes the sample rate on a line ("rate 48000"),
then mono float32 samples to stdout until stdout closes.

Windows sends nothing at all while nothing's playing, so silence is filled in, the way the
Mac's tap would give it. After a long silence it exits so that mk3_music.Listener starts it
again on what's then the default output, in case that has changed.
"""
import collections
import sys
import threading
import time

import numpy as np
import pyaudiowpatch

TICK = 0.02        # seconds between writes
SILENCE_AFTER = 0.25  # seconds without sound before silence is written
RESTART_AFTER = 60.0  # seconds of silence before starting over


def mono(data, channels):
    """Interleaved float32 bytes as one mono block of float32 bytes."""
    return np.frombuffer(data, np.float32).reshape(-1, channels).mean(axis=1).astype(np.float32).tobytes()


def main():
    audio = pyaudiowpatch.PyAudio()
    try:
        device = audio.get_default_wasapi_loopback()
    except OSError:
        device = None
    if not device:
        sys.exit("No output device to listen to")
    channels, rate = device["maxInputChannels"], int(device["defaultSampleRate"])
    blocks = collections.deque()
    lock = threading.Lock()

    def heard(data, frames, timing, flags):
        with lock:
            blocks.append(data)
        return None, pyaudiowpatch.paContinue

    stream = audio.open(format=pyaudiowpatch.paFloat32, channels=channels, rate=rate, input=True,
                        input_device_index=device["index"], frames_per_buffer=512, stream_callback=heard)
    out = sys.stdout.buffer
    out.write(f"rate {rate}\n".encode())
    out.flush()
    last = last_sound = time.monotonic()
    try:
        while time.monotonic() - last_sound < RESTART_AFTER:
            time.sleep(TICK)
            now = time.monotonic()
            with lock:
                got = list(blocks)
                blocks.clear()
            if got:
                out.write(b"".join(mono(block, channels) for block in got))
                last = last_sound = now
            elif now - last > SILENCE_AFTER:
                out.write(bytes(int((now - last) * rate) * 4))
                last = now
            else:
                continue
            out.flush()
    except OSError:
        pass  # stdout closed: the app has gone
    stream.close()
    audio.terminate()


if __name__ == "__main__":
    main()
