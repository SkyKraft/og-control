"""Replays a real pad recording (tests/data/pad_capture.txt, made with record_pads.py)
through the decoder and the bridge. Without a recording there's nothing to check."""
from pathlib import Path

from helpers import FakeDevice, FakeMidi, check, finish, quiet

import mk3
import mk3_midi

capture = Path(__file__).resolve().parent / "data" / "pad_capture.txt"
if not capture.exists():
    print("no recording yet: make one with tests/record_pads.py")
    finish()

reports = [list(bytes.fromhex(line.split(" ", 1)[1])) for line in capture.read_text().splitlines() if line]
decoder = mk3.MaschineMK3.__new__(mk3.MaschineMK3)
decoder.pads_down = set()
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
down, problems, hits, releases = set(), [], 0, 0
with quiet():
    for report in reports:
        for ev in decoder.decode(report):
            if ev.action == "hit":
                hits += 1
                if ev.target in down:
                    problems.append(f"pad {ev.target} hit while already down")
                down.add(ev.target)
            elif ev.action == "release":
                releases += 1
                down.discard(ev.target)
            bridge.handle(ev)
ons = sum(1 for m in midi.sent if m[0] & 0xF0 == 0x90)
offs = sum(1 for m in midi.sent if m[0] & 0xF0 == 0x80)
print(f"{len(reports)} reports: {hits} presses, {releases} releases, {len(down)} still held at the end")
check("no pad pressed twice without a release", problems, [])
check("every press is a note-on, every release a note-off", (ons, offs), (hits, releases))
check("releases match presses (bar pads still held when the recording stopped)", hits - releases, len(down))
finish()
