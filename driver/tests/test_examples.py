"""The MIDI and OSC examples' messages, with no MK3, MIDI port or network."""
import pathlib
import sys

from checks import check, finish

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "examples"))
import midi  # noqa: E402
import osc  # noqa: E402

from og_mk3 import KNOB_RANGE, STRIP_RANGE, Event  # noqa: E402

check("notes go up from the bottom left pad", [midi.pad_note(p) for p in (12, 15, 8, 0, 3)], [36, 39, 40, 48, 51])
check("each pad has its own note", sorted(map(midi.pad_note, range(16))), list(range(36, 52)))
check("hardest hit", midi.midi_message(Event("pad", 12, "hit", 4095)), [0x90, 36, 127])
check("softest hit still sounds", midi.midi_message(Event("pad", 12, "hit", 0)), [0x90, 36, 1])
check("pressure", midi.midi_message(Event("pad", 12, "pressure", 4095)), [0xA0, 36, 127])
check("release", midi.midi_message(Event("pad", 12, "release")), [0x80, 36, 0])
check("a knob starts in the middle", midi.midi_message(Event("knob", 1, "turn", 8)), [0xB0, 16, 65])
check("and stops at the top", midi.midi_message(Event("knob", 1, "turn", KNOB_RANGE)), [0xB0, 16, 127])
check("and turns back from there at once", midi.midi_message(Event("knob", 1, "turn", -8)), [0xB0, 16, 125])
check("and stops at the bottom", midi.midi_message(Event("knob", 8, "turn", -KNOB_RANGE)), [0xB0, 23, 0])
check("the strip's right end", midi.midi_message(Event("strip", 1, "move", STRIP_RANGE)), [0xB0, 1, 127])
check("letting go of the strip leaves it there", midi.midi_message(Event("strip", 1, "release")), None)
check("buttons send nothing", midi.midi_message(Event("button", "play", "press")), None)
check("OSC", osc.osc_message(Event("knob", 3, "turn", -12)), ("/mk3/knob/3/turn", -12))

finish()
