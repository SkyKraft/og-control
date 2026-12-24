"""Song mode (mk3_song.py, Arranger): keeping loops on the pads, moving between them when
the loop comes round, a song of them in order, and exporting it as a WAV and a MIDI file."""
import struct
import wave

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet

import mk3_kit
import mk3_midi
import mk3_patterns
import mk3_song
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one
RealKit = mk3_kit.Kit
mk3_kit.Kit = lambda open_stream=False: RealKit(open_stream=False)  # no audio device in the tests
mk3_song.EXPORTS = OUTPUT / "exports"

midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)


def handle(*events):
    with quiet():
        for ev in events:
            bridge.handle(ev)


def pad_for(slot):
    """The pad that holds `slot` (slots count from the bottom-left)."""
    return next(p for p in range(16) if mk3_midi.pad_step(p) == slot)


handle(*press("pattern"))  # a house beat in the looper
handle(*press("arranger"))
check("Arranger: song mode, lit", (bridge.song_mode, bridge.device.button("arranger")), (True, mk3_midi.LIGHT_ON))
midi.sent.clear()
handle(Event("pad", pad_for(0), "hit", 3000))
check("an empty pad keeps the loop playing", (bridge.song.label(0), bridge.song.playing, midi.sent),
      ("HOUSE", 0, []))
handle(Event("button", "shift", "press"), *press("pattern"), Event("button", "shift", "release"))  # techno
handle(Event("pad", pad_for(1), "hit", 3000))
check("another pad, another loop", (bridge.song.label(1), bridge.pad_label(pad_for(1))), ("TECHNO", "TECHNO"))
handle(Event("pad", pad_for(0), "hit", 3000))
check("a kept pad: it's next, when the loop comes round", (bridge.song.queued, bridge.looper.next is not None),
      (0, True))
bridge.looper.start -= bridge.looper.length  # a loop's time later
bridge.looper.position = bridge.looper.length - 0.01
with quiet():
    bridge.tick()
check("then it plays", (bridge.looper.title, bridge.song.playing, bridge.song.queued), ("HOUSE", 0, None))

handle(Event("button", "shift", "press"), Event("pad", pad_for(0), "hit", 3000), Event("pad", pad_for(1), "hit", 3000),
       Event("pad", pad_for(1), "hit", 3000), Event("button", "shift", "release"))
check("Shift + pads: a song", (bridge.song.chain, bridge.song.label(1)), ([0, 1, 1], "TECHNO #2,3"))
bridge.looper.start -= bridge.looper.length
bridge.looper.position = bridge.looper.length - 0.01
with quiet():
    bridge.tick()
check("which plays in order", (bridge.song.playing, bridge.looper.title), (1, "TECHNO"))

notes, length, beat = mk3_song.events(bridge.song.sections())
check("the song's notes in a row: three loops long", round(length / beat), 3 * 8)
midi_bytes = mk3_song.midi_file(bridge.song.sections())
header, chunk = midi_bytes[:14], midi_bytes[14:22]
check("a MIDI file: a header and one track", (header[:4], struct.unpack(">IHHH", header[4:]), chunk[:4]),
      (b"MThd", (6, 0, 1, 480), b"MTrk"))
check("drums on channel 10", any(b == 0x99 for b in midi_bytes), True)

handle(Event("button", "shift", "press"), *press("arranger"), Event("button", "shift", "release"))
for _ in range(200):  # it exports in the background
    if bridge.notice and bridge.notice[1] == "EXPORTED":
        break
    import time
    time.sleep(0.05)
check("Shift + Arranger: exported", bridge.notice[1], "EXPORTED")
wav = sorted(mk3_song.EXPORTS.glob("*.wav"))[-1]
with wave.open(str(wav)) as f:
    seconds = f.getnframes() / f.getframerate()
check(f"a WAV the song's length ({seconds:.1f} s)", abs(seconds - length - mk3_song.TAIL) < 0.1, True)
check("and the .mid beside it", wav.with_suffix(".mid").exists(), True)

handle(Event("button", "select", "press"), Event("pad", pad_for(1), "hit", 3000), Event("button", "select", "release"))
check("Select + pad empties it, and takes it out of the song", (bridge.song.slots[1], bridge.song.chain), (None, [0]))
handle(*press("arranger"))
check("Arranger again: the pads play again", bridge.song_mode, False)
handle(*press("scene"), *press("sampling"))
check("Sampling in Scene mode: the pads go to drums, to play what's looped", (bridge.mode, bridge.notice[1]),
      ("drums", "PAD MODE"))
check("a variable-length number", mk3_song.variable(480), bytes([0x83, 0x60]))
check("parts are made for the song too", len(mk3_patterns.PARTS), 3)

finish()
