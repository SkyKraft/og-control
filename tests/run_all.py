#!/usr/bin/env python3
"""Run every test: .venv/bin/python tests/run_all.py

Each test_*.py, here and in driver/tests, runs in its own process (they start fake servers and patch modules).
None of them touch the MK3 or Ableton; the Live tests use a fake AbletonOSC on
ports 12000/12001, so they can run while the real bridge is up.
"""
import subprocess
import sys
import time
from pathlib import Path

here = Path(__file__).resolve().parent
failed = []
for test in sorted(here.glob("test_*.py")) + sorted(here.parent.glob("driver/tests/test_*.py")):
    start = time.monotonic()
    result = subprocess.run([sys.executable, str(test)], capture_output=True, text=True, cwd=test.parent)
    checks = result.stdout.count("PASS ") + result.stdout.count("FAIL ")
    status = "ok" if result.returncode == 0 else "FAILED"
    print(f"{status:6} {test.name:20} {checks:3} checks  {time.monotonic() - start:5.1f}s")
    if result.returncode:
        failed.append(test.name)
        print("\n".join(line for line in (result.stdout + result.stderr).splitlines()
                        if not line.startswith("PASS")))
print(f"\n{'all passed' if not failed else 'failed: ' + ', '.join(failed)}  (previews in tests/output/)")
sys.exit(1 if failed else 0)
