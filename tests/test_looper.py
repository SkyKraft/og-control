"""The looper (Sampling): recording, a loop of whole beats playing round and round,
overdubbing layers that join in from the next time round, taking layers off, and the
bridge recording what the pads play."""
import time

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet

import mk3_looper
import mk3_midi
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one


def run(looper, start, end, step=0.01):
    """Tick from `start` to `end`: [(time, status, note)] played."""
    out, t = [], start
    while t <= end + 1e-9:
        out += [(round(t, 1), s, n) for s, n, _, _ in looper.tick(t)]
        t += step
    return out


loop = mk3_looper.Looper()
check("empty to begin with", (loop.state, loop.tick(0.0)), ("empty", []))
loop.press(10.0, tempo=120)  # beats of 0.5 s
loop.record(0x90, 36, 100, 10.0)
loop.record(0x80, 36, 0, 10.1)
loop.record(0x90, 38, 90, 10.5)  # held over the end
loop.press(11.9, tempo=120)
check("stopping recording sets the length in whole bars (1.9 s: 4 beats)", (loop.state, loop.length), ("playing", 2.0))
bars = mk3_looper.Looper()
bars.press(0.0, tempo=120)
bars.press(2.5, tempo=120)  # 5 beats played: a bar, not 5 beats
check("5 beats played: a bar", bars.length, 2.0)
bars = mk3_looper.Looper()
bars.press(0.0, tempo=120)
bars.press(3.2, tempo=120)  # 6.4 beats: two bars
check("6.4 beats played: two bars", bars.length, 4.0)
played = run(loop, 11.9, 15.95)
kicks = [t for t, s, n in played if n == 36 and s == 0x90]
check(f"it plays round and round, on time ({kicks})", kicks, [11.9, 13.9, 15.9])
snare = [(t, s) for t, s, n in played if n == 38]
check("a note held over the end is let go at the end", snare[:2], [(12.4, 0x90), (13.9, 0x80)])

loop.press(16.0, tempo=120)
check("again: overdub", loop.state, "overdub")
loop.record(0x90, 42, 80, 16.4)  # 0.5 s into the loop
loop.record(0x80, 42, 0, 16.45)
check("an overdub doesn't play straight back", [n for t, s, n in run(loop, 16.0, 17.8)].count(42), 0)
check("it joins in the next time round", [(t, n) for t, s, n in run(loop, 17.81, 18.5) if s == 0x90 and n == 42],
      [(18.4, 42)])
loop.press(18.6, tempo=120)
check("again: back to playing, two layers", (loop.state, len(loop.layers)), ("playing", 2))
offs = loop.press(18.7, tempo=120, shift=True)
check("Shift: the last layer comes off", (len(loop.layers), [n for t, s, n in run(loop, 18.7, 20.6)].count(42)), (1, 0))
loop.press(20.7, tempo=120, shift=True)
check("and with none left, it's empty", (loop.state, loop.tick(21.0)), ("empty", []))

# --- the bridge: Sampling records what the pads play, and plays it back
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
with quiet():
    for ev in press("sampling"):
        bridge.handle(ev)
    bridge.handle(Event("pad", 12, "hit", 3000))
    bridge.handle(Event("pad", 12, "release"))
time.sleep(0.45)
with quiet():
    for ev in press("sampling"):
        bridge.handle(ev)
check("Sampling twice: a loop of a beat at 120 BPM", (bridge.looper.state, bridge.looper.length), ("playing", 0.5))
midi.sent.clear()
end = time.monotonic() + 0.9  # from the loop's start: a beat, and round again half a second on
while time.monotonic() < end:
    bridge.tick()
    time.sleep(0.003)
ons = [m[1] for m in midi.sent if m[0] & 0xF0 == 0x90 and m[2]]
check(f"it plays the pad back, every beat ({ons})", ons, [36, 36])
check("the screens hear about it", bridge.looper.describe(time.monotonic()).startswith("LOOP"), True)
with quiet():
    bridge.release_all()
check("letting go of everything silences it", bridge.looper.sounding, set())

finish()
