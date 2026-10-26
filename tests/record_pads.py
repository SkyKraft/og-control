#!/usr/bin/env python3
"""Record raw pad reports from the real MK3, for test_pad_capture.py to replay.

    .venv/bin/python tests/record_pads.py 30     # seconds; stop the bridge first

Tap pads softly and hard, hold some, play several at once. Saves tests/data/pad_capture.txt.
"""
import sys
import time
from pathlib import Path

import hid

seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 30
out = Path(__file__).resolve().parent / "data" / "pad_capture.txt"
out.parent.mkdir(exist_ok=True)
device = hid.device()
device.open(0x17CC, 0x1600)
print(f"Recording pads for {seconds:.0f} s: tap away...")
lines, start = [], time.monotonic()
while (t := time.monotonic() - start) < seconds:
    report = device.read(64, 50)
    if report and report[0] == 0x02:
        lines.append(f"{t:.3f} {bytes(report).hex(' ')}")
device.close()
out.write_text("\n".join(lines) + "\n")
print(f"Saved {len(lines)} pad reports to {out}")
