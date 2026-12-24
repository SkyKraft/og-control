"""A tiny check() reporter for the tests, which are plain scripts: python tests/test_decoder.py"""
import sys

_results = []


def check(name, got, expected):
    ok = got == expected
    print(("PASS" if ok else "FAIL"), name, "" if ok else f"\n    got      {got!r}\n    expected {expected!r}")
    _results.append(ok)


def finish():
    print("ALL PASS" if all(_results) else f"{_results.count(False)} FAILED")
    sys.exit(0 if all(_results) else 1)
