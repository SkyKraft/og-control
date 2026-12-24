"""The MIDI bridge without Live: pad modes, transport CCs, MIDI-in lights, touch strip,
Note Repeat, display buttons, MIDI channels, encoder tilts/lights, settings."""
import json
import threading
import time

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet, tap

import og_mk3 as mk3
import mk3_midi
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one


def make(**kw):
    device, midi = FakeDevice(), FakeMidi()
    return mk3_midi.MidiBridge(device, midi, **kw), device, midi


def run(bridge, midi, *events):
    midi.sent.clear()
    with quiet():
        for ev in events:
            if ev.kind == "encoder":
                bridge.flash_encoder(ev.value)
            bridge.handle(ev)
    return midi.sent


# --- drum mode
b, dev, midi = make(channel=9, aftertouch=True)
check("drum notes (top-left, top-right, bottom-left, bottom-right)", [b.pad_notes(p)[0] for p in (0, 3, 12, 15)], [48, 51, 36, 39])
check("hard hit, channel 10", run(b, midi, Event("pad", 12, "hit", 4095)), [[0x99, 36, 127]])
check("pad lit in its colour", dev.pad_leds[12], mk3.led_value(mk3.COLORS[12]))
check("aftertouch only when it changes", run(b, midi, Event("pad", 12, "pressure", 3200), Event("pad", 12, "pressure", 3201)), [[0xA9, 36, 100]])
check("release", run(b, midi, Event("pad", 12, "release")), [[0x89, 36, 0]])
check("light off after release", dev.pad_leds[12], 0)
check("soft hits still sound (0.5 curve)", run(b, midi, Event("pad", 5, "hit", 1)), [[0x99, 45, 2]])
check("release_all lets go of everything", (b.release_all() or None, midi.sent[-1]), (None, [0x89, 45, 0]))
run(b, midi, *press("arrow_right"))
check("right arrow: next 16 notes", (b.drum_base, b.pad_notes(12)), (52, [52]))
run(b, midi, *press("arrow_left"), *press("arrow_left"), *press("arrow_left"), *press("arrow_left"))
check("left arrow stops at the lowest bank (4-19)", b.drum_base, 4)

# --- keyboard and chords
b, dev, midi = make()
run(b, midi, *press("keyboard"))
check("C major from the bottom-left pad", [b.pad_notes(p)[0] for p in (12, 13, 14, 15, 8)], [60, 62, 64, 65, 67])
check("only the Keyboard light is on", [dev.button(n) for n in ("pad_mode", "keyboard", "chords")], [0, 127, 0])
check("idle pads dim, roots orange", (dev.pad_leds[12], dev.pad_leds[13], dev.pad_leds[11]),
      (mk3.led_value("orange", False), mk3.led_value("turquoise", False), mk3.led_value("orange", False)))
run(b, midi, *press("keyboard"))
check("Keyboard again: next scale (minor)", [b.pad_notes(p)[0] for p in (12, 13, 14)], [60, 62, 63])
run(b, midi, *press("arrow_right"), Event("button", "shift", "press"), *press("arrow_right"), *press("arrow_right"),
    Event("button", "shift", "release"))
check("octave up, then Shift + arrows: key of D", (b.describe_mode(), b.pad_notes(12)), ("keyboard: D minor, octave 4", [74]))
b, dev, midi = make()
run(b, midi, *press("chords"))
check("C major chords: I ii iii IV ... vii", [mk3_midi.chord_name(b.pad_notes(p)) for p in (12, 13, 14, 15, 10)],
      ["C", "Dm", "Em", "F", "Bdim"])
check("a chord pad sends 3 notes", run(b, midi, Event("pad", 12, "hit", 4095)), [[0x90, 60, 127], [0x90, 64, 127], [0x90, 67, 127]])
run(b, midi, *press("arrow_right"))
check("releasing after an octave change ends the notes it started", run(b, midi, Event("pad", 12, "release")),
      [[0x80, 60, 0], [0x80, 64, 0], [0x80, 67, 0]])

# --- transport CCs and lights from MIDI coming back
b, dev, midi = make()
check("Play: CC 102 pressed / released", run(b, midi, *press("play")), [[0xB0, 102, 127], [0xB0, 102, 0]])
check("Rec, Stop, Restart, Tap: CC 103-106",
      [m[1] for m in run(b, midi, *press("rec"), *press("stop"), *press("restart"), *press("tap")) if m[2] == 127], [103, 104, 105, 106])
check("feedback CC 102 lights Play", (b.handle_midi([0xB0, 102, 127]), dev.button("play")), (True, 127))
check("a note from the DAW lights its pad", (b.handle_midi([0x90, 36, 100]), b.pad_state(12)), (True, "playing"))
check("note-on velocity 0 counts as off", (b.handle_midi([0x90, 36, 0]), dev.pad_leds[12]), (True, 0))
b.handle_midi([0x91, 40, 90])
check("all-notes-off clears them", (b.handle_midi([0xB0, 123, 0]), len(b.playing)), (True, 0))
check("clock and other CCs are ignored", (b.handle_midi([0xF8]), b.handle_midi([0xB0, 7, 100])), (False, False))

# --- touch strip
b, dev, midi = make()
check("Pitch: centre = no bend", run(b, midi, Event("strip", 1, "touch", 512)), [[0xE0, 0, 64]])
check("Pitch: far right = full bend", run(b, midi, Event("strip", 1, "move", 1024)), [[0xE0, 127, 127]])
lit = [i for i, v in enumerate(dev.strip_leds) if v]
check("lights from the centre to the finger", (lit[0], lit[-1]), (12, 24))
check("springs back on release", run(b, midi, Event("strip", 1, "release", 0)), [[0xE0, 0, 64]])
check("second finger ignored", run(b, midi, Event("strip", 2, "touch", 700)), [])
run(b, midi, *press("mod"))
check("Mod: CC 1 follows the finger", run(b, midi, Event("strip", 1, "touch", 256), Event("strip", 1, "move", 260),
                                          Event("strip", 1, "move", 1024)), [[0xB0, 1, 32], [0xB0, 1, 127]])
check("Mod stays after release", (run(b, midi, Event("strip", 1, "release", 0)), sum(1 for v in dev.strip_leds if v)), ([], 25))
run(b, midi, *press("perform"))
check("Perform: CC 11", run(b, midi, Event("strip", 1, "touch", 512)), [[0xB0, 11, 64]])
run(b, midi, Event("strip", 1, "release", 0), *press("notes"))
check("Notes: a C major harp from C3", run(b, midi, Event("strip", 1, "touch", 1), Event("strip", 1, "move", 40), Event("strip", 1, "move", 70),
                                          Event("strip", 1, "move", 1000)),
      [[0x90, 60, 100], [0x80, 60, 0], [0x90, 62, 100], [0x80, 62, 0], [0x90, 86, 100]])
check("Notes: release ends the note", run(b, midi, Event("strip", 1, "release", 0)), [[0x80, 86, 0]])

# --- Note Repeat (no Live: 120 BPM) and Fixed Vel
b, dev, midi = make()
run(b, midi, *press("fixed_vel"), Event("button", "note_repeat", "press"), Event("pad", 12, "hit", 1000))
midi.sent.clear()
end = time.monotonic() + 0.6
while time.monotonic() < end:
    b.tick()
    time.sleep(0.005)
ons = [m for m in midi.sent if m[0] & 0xF0 == 0x90]
check("1/16 rolls at 120 BPM: ~4-5 in 0.6 s, all at velocity 127", (3 <= len(ons) <= 6, {m[2] for m in ons}), (True, {127}))
run(b, midi, Event("encoder", "main", "turn", -2))
check("encoder while holding Note Repeat: two clicks down from 1/16 = 1/8", b.repeat_label(), "1/8")
run(b, midi, Event("pad", 12, "release"), Event("button", "note_repeat", "release"))

# --- display buttons, MIDI channels, encoder tilts and lights (no Live)
b, dev, midi = make()
b.refresh_buttons()
check("drums: display buttons pick drum banks", b.display_buttons()[:3], [("4-19", False), ("20-35", False), ("36-51", True)])
check("display lights: active bright, others dim, unused off",
      (dev.button("display_3"), dev.button("display_1"), dev.button("display_8")), (127, mk3_midi.LIGHT_DIM, 0))
run(b, midi, *press("display_4"), *press("keyboard"), *press("display_5"))
check("display 4 -> bank 52-67; in keyboard mode display 5 -> minor pentatonic", (b.drum_base, b.scale), (52, 4))
run(b, midi, *press("group_c"))
check("without Live, Group C = MIDI channel 3", (b.channel, dev.lit("group_c"), dev.lit("group_a")), (2, "bright", "dim"))
check("notes go out on channel 3", run(b, midi, *tap(12))[0][0], 0x92)
check("keyboard: all four encoder arrows available", [dev.lit(f"encoder_{d}") for d in ("up", "down", "left", "right")], ["dim"] * 4)
run(b, midi, Event("button", "encoder_right", "press"))
check("tilt right: octave up, arrow bright while held", (b.octave, dev.lit("encoder_right")), (4, "bright"))
run(b, midi, Event("button", "encoder_right", "release"), *press("encoder_up"))
check("tilt up: key up", (b.root, dev.lit("encoder_right")), (1, "dim"))
run(b, midi, Event("encoder", "main", "turn", -1))
check("a turn flashes the arrow that way", dev.lit("encoder_left"), "bright")
time.sleep(0.2)
b.tick()
check("...and the flash fades", dev.lit("encoder_left"), "dim")
run(b, midi, *press("pad_mode"), *press("display_7"))
check("top drum bank: no right arrow", (b.drum_base, dev.lit("encoder_right"), dev.lit("encoder_left")), (100, "off", "dim"))

# --- settings
b.scale, b.root, b.octave, b.strip_mode, b.fixed_velocity, b.channel = 5, 7, 2, "mod", True, 3
b.knob_levels[2], b.knob_sent[2] = 77.4, 77
mk3_midi.save_settings(mk3_midi.settings_snapshot(b))
b2, _, _ = make()
mk3_midi.load_settings(b2)
check("settings come back", (b2.mode, b2.scale, b2.root, b2.octave, b2.strip_mode, b2.fixed_velocity, b2.channel,
                             b2.drum_base, b2.knob_sent[2]), ("drums", 5, 7, 2, "mod", True, 3, 100, 77))
mk3_midi.SETTINGS_FILE.write_text(json.dumps({"bridge": {"mode": "banana", "scale": 99, "octave": 3, "knob_sent": [1]}}))
b3, _, _ = make()
mk3_midi.load_settings(b3)
check("bad values skipped, good ones kept", (b3.mode, b3.scale, b3.octave, b3.knob_sent), ("drums", 0, 3, [None] * 8))
mk3_midi.SETTINGS_FILE.write_text("{ not json")
mk3_midi.load_settings(make()[0])
check("a broken settings file doesn't crash", True, True)

# CoreMIDI: asked directly before rtmidi (which aborts the process if CoreMIDI refuses)
check("CoreMIDI takes a client here", mk3_midi.coremidi_ready(), True)
answers = iter([False, False, True])
real_ready = mk3_midi.coremidi_ready
mk3_midi.coremidi_ready = lambda: next(answers)
mk3_midi.COREMIDI_WAIT = 0.01
with quiet():
    check("while it refuses, the bridge waits, then carries on", mk3_midi.wait_for_coremidi(), True)
mk3_midi.coremidi_ready = lambda: False
stop = threading.Event()
stop.set()
with quiet():
    check("and gives up if it's told to stop", mk3_midi.wait_for_coremidi(stop), False)
mk3_midi.coremidi_ready = real_ready

finish()
