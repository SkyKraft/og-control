"""The clip view (the right screen, with Live): the selected track's clip is followed outside
step mode, a MIDI clip drawn as a piano roll and an audio clip as its file's waveform
(mk3_waveform), with the playhead. Renders tests/output/clipview_preview.png."""
import time
import wave

import numpy as np

import fake_live
from helpers import FAKE_PORTS, OUTPUT, FakeDevice, FakeMidi, check, finish, quiet, save_sheet, still_dashboard

import mk3_live
import mk3_midi
import mk3_waveform

# an audio file for the Vox clip: a vocal-ish swell and a few hits
path = OUTPUT / "vox_clip.wav"
t = np.arange(48000 * 2) / 48000
audio = 0.6 * np.sin(2 * np.pi * 220 * t) * np.sin(np.pi * t / 2) ** 2
for hit in (0.25, 1.0, 1.5):
    i = int(hit * 48000)
    audio[i:i + 4800] += 0.9 * np.exp(-np.arange(4800) / 900) * np.sin(np.arange(4800) / 3)
with wave.open(str(path), "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(48000)
    f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())

shape = mk3_waveform.read(path)
check("a file's waveform: a min and max for each column, its peak at 1",
      (shape.shape, round(float(np.max(np.abs(shape))), 2)), ((mk3_waveform.COLUMNS, 2), 1.0))
check("quiet where the file is quiet, loud where it's loud", float(shape[2, 1]) < 0.2 < float(shape[200, 1]), True)
check("an unreadable file: no waveform, no crash", mk3_waveform.read(OUTPUT / "nope.wav"), None)

fake_live.AUDIO_FILES[(3, 1)] = str(path)
fake_live.start(*FAKE_PORTS)
bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
live = mk3_live.Live(*FAKE_PORTS)
surface = bridge.surface = mk3_live.LiveSurface(live, bridge)
dash = still_dashboard(bridge, surface)


def run(seconds):
    with quiet():
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            surface.update(live.poll())
            time.sleep(0.005)


run(1.5)
check("the selected track's clip is followed", (live.clip_key, live.clip_audio), ((1, 0), False))
check("a MIDI clip: its notes", len(live.clip_notes), 3)
shots = [(dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic()))]
live.send("/live/view/set/selected_track", 3)
live.send("/live/view/set/selected_scene", 1)
run(1.0)
check("an audio clip: its file", (live.clip_key, live.clip_audio, live.clip_file), ((3, 1), True, str(path)))
dash.draw(1, time.monotonic())  # starts reading it
time.sleep(0.5)
live.playing, live.clip_position = True, 2.5
shots.append((dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic())))
save_sheet(shots, "clipview_preview.png")
strip = shots[1][1].crop((20, 130, 460, 165))
check("the waveform's on screen", strip.convert("L").getextrema()[1] > 150, True)

finish()
