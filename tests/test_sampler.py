"""Sampling (mk3_sampler.py): chopping what the Mac played onto the pads in time with its
beat, recording from the input onto a pad, samples played by the kit in place of drums
and pitched across Keyboard, and kept between runs."""
import numpy as np

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet

import mk3_kit
import mk3_midi
import mk3_sampler
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one
RealKit = mk3_kit.Kit
mk3_kit.Kit = lambda: RealKit(open_stream=False)  # no audio device in the tests
mk3_sampler.FOLDER = OUTPUT / "samples"
mk3_sampler.FOLDER.mkdir(exist_ok=True)
mk3_sampler.forget()  # a clean slate: the last run's samples are saved in the background
RATE = 44100

# a song at 120 BPM heard at 44.1 kHz: a click on every beat, and a tone that changes each beat
beat = 0.5
t = np.arange(int(10 * RATE)) / RATE
song = 0.3 * np.sin(2 * np.pi * (220 + 20 * (t // beat)) * t)
for b in np.arange(0, 10, beat):
    song[int(b * RATE):int(b * RATE) + 200] += 0.9
end = 100.0 + 10.0               # its last sample came at monotonic 110
clock = (120.0, 100.0 + 9.5)     # the latest beat it heard

slices, description = mk3_sampler.chop(song.astype(np.float32), RATE, end, clock)
check("two bars, chopped in 16", (len(slices), description), (16, "2 BARS AT 120 BPM"))
check("each an 8th note long, at the kit's rate", {len(x) for x in slices} <= {12000, 12001, 11999}, True)
click = [float(np.max(np.abs(x[:600])) / np.max(np.abs(x[2000:]))) for x in slices]  # its start, against the rest
check("every other slice starts on a beat (the click)", all(click[i] > 1.5 * click[i + 1] for i in range(0, 16, 2)), True)
check("faded at the ends, no clicks", max(abs(float(x[0])) for x in slices), 0.0)
loose, description = mk3_sampler.chop(song.astype(np.float32), RATE, end)
check("no tempo: the last four seconds", (len(loose), description), (16, "LAST 4 SECONDS"))

take = np.concatenate([np.zeros(4800, np.float32), 0.5 * np.ones(4800, np.float32)])
check("a recording starts at its first sound", len(mk3_sampler.trim(take)), 4800 + 240)
up = mk3_sampler.pitched(np.ones(48000, np.float32), 12)
check("an octave up is half as long", abs(len(up) - 24000) <= 1, True)

mk3_sampler.save(3, slices[3], mk3_sampler.FOLDER)
back = mk3_sampler.load(mk3_sampler.FOLDER)
check("saved and loaded again", (back[3] is not None, back[0] is None, np.allclose(back[3], slices[3], atol=1e-3)),
      (True, True, True))
mk3_sampler.forget(mk3_sampler.FOLDER)
check("and forgotten", mk3_sampler.load(mk3_sampler.FOLDER)[3], None)

# --- from the MK3
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
bridge.heard = lambda: (song.astype(np.float32), RATE, end)
bridge.music_clock = lambda: clock
with quiet():
    for ev in press("browser"):
        bridge.handle(ev)
check("Browser: the Mac sampled onto the pads, kit on, drum mode",
      (bridge.kit_on, bridge.mode, bridge.sample_names[0], bridge.notice[1]), (True, "drums", "SLICE 1", "SAMPLED"))
with quiet():
    bridge.handle(Event("pad", 12, "hit", 4000))  # bottom-left: slice 1
voice = bridge.kit.voices[-1][0]
check("a pad plays its slice", voice is bridge.kit.samples[0], True)
check("and it's named after it", bridge.pad_label(12), "SLICE 1")
with quiet():
    for ev in [Event("pad", 12, "release"), *press("keyboard"), Event("pad", 12, "hit", 4000)]:
        bridge.handle(ev)
check("Keyboard's root plays the last sample hit as it is", bridge.kit.voices[-1][0] is bridge.kit.samples[0], True)
with quiet():
    bridge.handle(Event("pad", 15, "hit", 4000))  # the bottom row's last pad, up the scale
up = bridge.held[15][0] - 60
check(f"and the other pads play it pitched ({up} semitones up: shorter)",
      abs(len(bridge.kit.voices[-1][0]) / len(bridge.kit.samples[0]) - 2 ** (-up / 12)) < 0.01, True)


class FakeRecorder:
    recording, error = False, None

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False
        return mk3_sampler.tidy(0.4 * np.sin(np.arange(24000) / 7).astype(np.float32))

    def too_long(self, now):
        return False


bridge.recorder = FakeRecorder()
with quiet():
    for ev in [Event("pad", 12, "release"), Event("pad", 15, "release"), *press("pad_mode"), Event("button", "select", "press"),
               Event("pad", 0, "hit", 3000)]:
        bridge.handle(ev)
check("Select + pad: recording from the input", (bridge.recorder.recording, bridge.notice[1]), (True, "RECORDING"))
midi.sent.clear()
with quiet():
    bridge.handle(Event("pad", 0, "release"))
index = bridge.sample_index(0)
check("let go: the take's on that pad", (bridge.sample_names[index], len(bridge.kit.samples[index])),
      (f"REC {index + 1}", 24000))
check("and recording sent no MIDI", midi.sent, [])
with quiet():
    for ev in [Event("button", "select", "release"), Event("button", "shift", "press"), *press("browser"),
               Event("button", "shift", "release")]:
        bridge.handle(ev)
check("Shift + Browser: back to the kit's drums", (bridge.sample_names, bridge.kit.samples), ([None] * 16, [None] * 16))

finish()
