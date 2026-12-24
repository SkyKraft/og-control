"""The arpeggiator (Auto): held pads play one note at a time in a pattern, at a rate, with
gaps between notes, and nothing left hanging when they're let go."""
import time

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet

import mk3_midi
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one


def play(bridge, *events):
    with quiet():
        for ev in events:
            bridge.handle(ev)


def run_for(bridge, midi, seconds):
    """Tick the bridge like its loop does for `seconds`; the note-ons sent, in order."""
    midi.sent.clear()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        bridge.tick()
        time.sleep(0.002)
    return [m[1] for m in midi.sent if m[0] & 0xF0 == 0x90 and m[2]]


midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
play(bridge, *press("keyboard"))
play(bridge, *press("auto"))
check("Auto turns it on, and lights", (bridge.arp, bridge.device.button("auto")), (True, mk3_midi.LIGHT_ON))
midi.sent.clear()
play(bridge, Event("pad", 12, "hit", 3000), Event("pad", 13, "hit", 3000), Event("pad", 15, "hit", 3000))
check("hitting pads doesn't play them at once", [m for m in midi.sent if m[0] & 0xF0 == 0x90], [])
notes = run_for(bridge, midi, 0.8)  # 1/16 at 120 BPM: a note every 0.125 s
held = sorted(n for ns in bridge.held.values() for n in ns)
check(f"held, they play one at a time, upwards ({notes})", notes[:4], held + held[:1])
check(f"at the rate: about 6 in 0.8 s ({len(notes)})", 5 <= len(notes) <= 8, True)
offs = [m for m in midi.sent if m[0] & 0xF0 == 0x80]
check("each note ends before the next (a gap: the gate)", len(offs) >= len(notes) - 1, True)

play(bridge, Event("button", "shift", "press"), *press("auto"), Event("button", "shift", "release"))
check("Shift + Auto: the next pattern", bridge.arp_label(), "ARP DOWN 1/16")
check("down", run_for(bridge, midi, 0.45)[:3], sorted(held, reverse=True))

play(bridge, Event("button", "auto", "press"), Event("encoder", "", "turn", -1), Event("button", "auto", "release"))
check("Auto + encoder: the rate", bridge.arp_label(), "ARP DOWN 1/8T")

play(bridge, Event("pad", 12, "release"), Event("pad", 13, "release"), Event("pad", 15, "release"))
run_for(bridge, midi, 0.3)
check("let go: it stops, nothing left sounding", (bridge.arp_sounding, run_for(bridge, midi, 0.3)), (None, []))

play(bridge, Event("pad", 12, "hit", 3000))
run_for(bridge, midi, 0.1)
play(bridge, *press("auto"))
check("turning it off silences it", (bridge.arp, bridge.arp_sounding), (False, None))
midi.sent.clear()
play(bridge, Event("pad", 13, "hit", 3000))
check("and pads play straight away again", [m[1] for m in midi.sent if m[0] & 0xF0 == 0x90], bridge.held[13])

finish()
