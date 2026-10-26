"""mk3.py's report decoding, on reports shaped like the ones recorded from the real MK3."""
from helpers import check, finish

import mk3
from mk3 import Event

PRESSURE, HIT, SOFT, TOUCH_RELEASE, RELEASE = mk3.PAD_PRESSURE, mk3.PAD_HIT, mk3.PAD_SOFT_TOUCH, mk3.PAD_TOUCH_RELEASE, mk3.PAD_RELEASE


def decoder():
    m = mk3.MaschineMK3.__new__(mk3.MaschineMK3)  # no USB: just the decoding state
    m._last_controls, m.pads_down = None, set()
    m._decode_controls(BASE)
    return m


def pads(*entries, stale=()):
    """A pad report: (pad, entry type, value) entries, an all-zero end marker, then stale leftovers."""
    report = [2] + [0] * 63
    slots = list(entries) + ([(0, 0, 0)] + list(stale) if stale else [])
    for i, (pad, kind, value) in enumerate(slots):
        report[1 + 3 * i:4 + 3 * i] = [pad, kind << 4 | value >> 8, value & 255]
    return report


BASE = [1] + [0] * 41
for k, pos in enumerate([723, 169, 688, 795, 6, 551, 913, 597]):  # knob positions from the real device
    BASE[12 + 2 * k], BASE[13 + 2 * k] = pos & 255, pos >> 8
BASE[36:42] = [0x72, 0x09, 0xC3, 0x09, 0xF3, 0x05]  # mic gain, headphones, master pots


def controls(**bytes_):
    report = list(BASE)
    for name, value in bytes_.items():
        report[int(name[1:])] = value
    return report


# --- pads
m = decoder()
check("soft touch starts a press (value 0-100)", m.decode(pads((11, SOFT, 62))), [Event("pad", 11, "hit", 62)])
check("pressure while held", m.decode(pads((11, PRESSURE, 379))), [Event("pad", 11, "pressure", 379)])
check("touch release ends it", m.decode(pads((11, TOUCH_RELEASE, 0))), [Event("pad", 11, "release")])
check("hard hit", m.decode(pads((10, HIT, 3782))), [Event("pad", 10, "hit", 3782)])
check("a repeated start entry while held is not a new hit", m.decode(pads((10, HIT, 3782))), [])
check("release", m.decode(pads((10, RELEASE, 0))), [Event("pad", 10, "release")])
check("pressure and releases on idle pads are ignored", m.decode(pads((3, PRESSURE, 25), (4, TOUCH_RELEASE, 0))), [])
check("two pads in one report", m.decode(pads((5, HIT, 400), (9, SOFT, 20))),
      [Event("pad", 5, "hit", 400), Event("pad", 9, "hit", 20)])
m.decode(pads((5, RELEASE, 0), (9, TOUCH_RELEASE, 0)))
check("quick tap: hit and release in one report", m.decode(pads((2, HIT, 256), (2, RELEASE, 0))),
      [Event("pad", 2, "hit", 256), Event("pad", 2, "release")])

# The bug that left a pad stuck on: entries after the end-of-list marker are stale copies.
m.decode(pads((7, HIT, 2098)))
check("release, then a stale copy of the hit after the end marker: just the release",
      m.decode(pads((7, RELEASE, 0), stale=[(7, HIT, 2098)])), [Event("pad", 7, "release")])
check("stale leftovers behind another pad's hit are ignored",
      m.decode(pads((6, HIT, 286), stale=[(7, HIT, 2098)])), [Event("pad", 6, "hit", 286)])
check("pad 7 really is up", 7 in m.pads_down, False)

# --- buttons, encoder, knobs, pots
m = decoder()
check("first report after the baseline: nothing changed", m.decode(BASE), [])
check("Play pressed (byte 6 bit 5)", m.decode(controls(b6=0x20)), [Event("button", "play", "press")])
check("...and released", m.decode(BASE), [Event("button", "play", "release")])
check("Shift + Stop at once", m.decode(controls(b1=0x40, b6=0x80)),
      [Event("button", "shift", "press"), Event("button", "stop", "press")])
m.decode(BASE)
check("mic plugged in is a status, not a button", m.decode(controls(b5=0x01)), [Event("status", "mic_connected", "on")])
m.decode(BASE)
m.decode(controls(b11=15))
check("encoder 15 -> 0 is +1", m.decode(controls(b11=0)), [Event("encoder", "main", "turn", 1)])
check("encoder 0 -> 14 is -2", m.decode(controls(b11=14)), [Event("encoder", "main", "turn", -2)])
m.decode(BASE)
k1 = 723 + 3
check("knob 1 touched and turned +3", m.decode(controls(b10=0x80, b12=k1 & 255, b13=k1 >> 8)),
      [Event("touch", "knob_1_touch", "press"), Event("knob", 1, "turn", 3)])
k1 += 2
check("untouched drift of 2 is ignored", m.decode(controls(b12=k1 & 255, b13=k1 >> 8)),
      [Event("touch", "knob_1_touch", "release")])
k1 += 40
check("a fast untouched turn still counts", m.decode(controls(b12=k1 & 255, b13=k1 >> 8)), [Event("knob", 1, "turn", 40)])
m.decode(controls(b10=0x80, b12=999 & 255, b13=999 >> 8))
check("knob wraps 999 -> 3 as +4", m.decode(controls(b10=0x80, b12=3, b13=0)), [Event("knob", 1, "turn", 4)])
m.decode(BASE)
check("pot noise ignored", m.decode(controls(b40=0xF3 + 8)), [])
check("master pot moved", m.decode(controls(b40=0x10, b41=0x07)), [Event("pot", "master", "set", 0x0710)])

# --- touch strip
m = decoder()
clock = [0]


def strip(f1, f2=0):
    clock[0] += 16  # bytes 28-29 count up all the time, finger or not
    return controls(b28=clock[0] & 255, b29=clock[0] >> 8 & 255, b30=f1 & 255, b31=f1 >> 8, b32=f2 & 255, b33=f2 >> 8)


events = []
for f1, f2 in [(532, 0), (482, 0), (482, 0), (0, 0), (1, 0), (0, 0), (1024, 0), (447, 764), (10, 456), (0, 0)]:
    events += m.decode(strip(f1, f2))
check("strip touches, moves, releases, second finger", events, [
    Event("strip", 1, "touch", 532), Event("strip", 1, "move", 482), Event("strip", 1, "release", 0),
    Event("strip", 1, "touch", 1), Event("strip", 1, "release", 0), Event("strip", 1, "touch", 1024),
    Event("strip", 1, "move", 447), Event("strip", 2, "touch", 764), Event("strip", 1, "move", 10),
    Event("strip", 2, "move", 456), Event("strip", 1, "release", 0), Event("strip", 2, "release", 0)])
check("the counter bytes alone produce nothing", m.decode(strip(0)), [])

finish()
