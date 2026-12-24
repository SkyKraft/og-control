"""The built-in kit (mk3_kit.py, File): every kit's 16 drums and synth sound right, the mixer
plays and chokes them, and the bridge plays it from the pads. Writes a little beat on each
kit to tests/output/kit_<name>.wav to listen to."""
import time
import wave

import numpy as np

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet

import mk3_kit
import mk3_midi
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one

start = time.perf_counter()
kits = {style: mk3_kit.drums(style) for style in mk3_kit.KITS}
check(f"three kits of 16 drums, made quickly ({(time.perf_counter() - start) / 3 * 1000:.0f} ms a kit)",
      ({len(d) for d in kits.values()}, (time.perf_counter() - start) / 3 < 1.0), ({16}, True))
sane = all(np.isfinite(x).all() and 0.5 < np.max(np.abs(x)) <= 0.9 and len(x) > 1000 for d in kits.values() for x in d)
check("every drum: something there, nothing broken, no clipping", sane, True)
kick, hat = kits["808"][0], kits["808"][6]
spectrum = lambda x: np.abs(np.fft.rfft(x[:4096], 8192))
low = lambda x: spectrum(x)[:int(150 / 48000 * 8192)].sum() / spectrum(x).sum()
check(f"the kick is low ({low(kick):.2f} below 150 Hz), the hat isn't ({low(hat):.2f})", low(kick) > 0.5 > low(hat), True)
kit = mk3_kit.Kit(open_stream=False)
a, a2 = kit.sound(57, drum=False), kit.sound(69, drum=False)
pitch = lambda x: np.argmax(spectrum(x)) * 48000 / 8192
check(f"the synth plays the note: A2 {pitch(a):.0f} Hz, A3 {pitch(a2):.0f} Hz", abs(pitch(a2) / pitch(a) - 2) < 0.1, True)
check("each kit's own drums", len({kits[s][0].tobytes() for s in mk3_kit.KITS}), 3)

kit.play(36, 127, drum=True)
kit.play(38, 64, drum=True)
first = kit.mix(512)
check("hits play, louder ones louder", (np.max(np.abs(first)) > 0.5, len(kit.voices)), (True, 2))
for _ in range(200):
    kit.mix(512)
check("and end", kit.voices, [])
kit.play(46, 127, drum=True)
kit.play(42, 127, drum=True)
check("a closed hat chokes the open one", len(kit.voices), 1)
for n in range(40):
    kit.play(36 + n % 16, 100, drum=True)
check(f"at most {mk3_kit.VOICES} sounds at once", len(kit.voices), mk3_kit.VOICES)

# --- from the pads
RealKit = mk3_kit.Kit
mk3_kit.Kit = lambda: RealKit(open_stream=False)  # no audio device in the tests
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
with quiet():
    for ev in press("file"):
        bridge.handle(ev)
    bridge.handle(Event("pad", 12, "hit", 4000))  # bottom-left: the kick
check("File turns it on and lights", (bridge.kit_on, bridge.device.button("file")), (True, mk3_midi.LIGHT_ON))
check("a pad plays the kit (and still sends MIDI)", (len(bridge.kit.voices), midi.sent[-1][:2]), (1, [0x90, 36]))
check("the pads are named after its drums", bridge.pad_label(12), "KICK")
with quiet():
    for ev in [Event("button", "shift", "press"), *press("file"), Event("button", "shift", "release")]:
        bridge.handle(ev)
check("Shift + File: the next kit", bridge.kit_style, "HOUSE")
with quiet():
    for ev in [*press("file"), Event("pad", 12, "release"), Event("pad", 12, "hit", 4000)]:
        bridge.handle(ev)
check("File again: off, pads only send MIDI", (bridge.kit_on, len(bridge.kit.voices)), (False, 1))

# a beat on each kit, to listen to
for style in mk3_kit.KITS:
    kit = RealKit(open_stream=False)
    kit.choose(style)
    out, step = [], int(48000 * 60 / 120 / 4)
    pattern = {0: [36], 2: [42], 4: [38, 42], 6: [42], 8: [36], 10: [36, 46], 12: [39, 42], 14: [42]}
    melody = [48, 55, 51, 53]
    for bar in range(2):
        for s16 in range(16):
            for note in pattern.get(s16, []):
                kit.play(note, 110, drum=True)
            if s16 % 4 == 0:
                kit.play(melody[s16 // 4] + 12 * (bar % 2), 90, drum=False)
            out.append(kit.mix(step))
    samples = (np.concatenate(out) * 32767).astype("<i2")
    with wave.open(str(OUTPUT / f"kit_{style.lower()}.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes(samples.tobytes())

finish()
