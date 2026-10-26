#!/usr/bin/env python3
"""Starter driver for the Native Instruments Maschine MK3, talking to it directly over USB HID.

Reads pads, buttons, knobs and the main encoder, and lights each pad when you hit it.

    .venv/bin/python mk3.py          # print events, light pads
    .venv/bin/python mk3.py --raw    # also print raw reports (for working out unknown bytes)
    .venv/bin/python mk3.py --pressure  # also print pad pressure while pads are held

Close Maschine and other Native Instruments software first: only one program can own the device.

Pads are numbered 0-15 from the top-left, row by row:
     0  1  2  3
     4  5  6  7
     8  9 10 11
    12 13 14 15

Protocol layout comes from the device's HID report descriptor plus community
reverse-engineering (Drachenkaetzchen/cabl, srose-io/maschine3-hal).
"""
import argparse
import time
from typing import NamedTuple

import hid

VID, PID = 0x17CC, 0x1600

REPORT_CONTROLS = 0x01  # in: buttons, knobs, encoder, touch strip, analog pots (42 bytes)
REPORT_PADS = 0x02      # in: up to 21 pad events of 3 bytes (64 bytes)
REPORT_BUTTON_LEDS = 0x80  # out: one byte per button light (63 bytes)
REPORT_PAD_LEDS = 0x81  # out: 25 touch strip LEDs + 16 pad LEDs (42 bytes)

# Report 0x01, bytes 1-10, bit 0 first. None = not yet identified.
BUTTON_BITS = [
    ["encoder_push", "pedal_connected", "encoder_up", "encoder_right",
     "encoder_down", "encoder_left", "shift", "display_8"],
    ["group_a", "group_b", "group_c", "group_d", "group_e", "group_f", "group_g", "group_h"],
    ["notes", "volume", "swing", "tempo", "note_repeat", "lock", None, None],
    ["pad_mode", "keyboard", "chords", "step", "fixed_vel", "scene", "pattern", "events"],
    ["mic_connected", "variation", "duplicate", "select", "solo", "mute", "pitch", "mod"],
    ["perform", "restart", "erase", "tap", "follow", "play", "rec", "stop"],
    ["macro", "settings", "arrow_right", "sampling", "mixer", "plugin", None, None],
    ["channel", "arranger", "browser", "arrow_left", "file", "auto", None, None],
    ["display_1", "display_2", "display_3", "display_4",
     "display_5", "display_6", "display_7", "encoder_touch"],
    ["knob_8_touch", "knob_7_touch", "knob_6_touch", "knob_5_touch",
     "knob_4_touch", "knob_3_touch", "knob_2_touch", "knob_1_touch"],
]
STATUS_BITS = {"pedal_connected", "mic_connected"}

# Report 0x80, bytes 1-62. Single-colour lights take a brightness (0-127); the browser,
# group and encoder-direction lights take an indexed colour (led_value).
BUTTON_LEDS = (
    ["channel", "plugin", "arranger", "mixer", "browser", "sampling", "arrow_left", "arrow_right",
     "file", "settings", "auto", "macro"]
    + [f"display_{n}" for n in range(1, 9)]
    + ["volume", "swing", "note_repeat", "tempo", "lock", "pitch", "mod", "perform", "notes"]
    + [f"group_{g}" for g in "abcdefgh"]
    + ["restart", "erase", "tap", "follow", "play", "rec", "stop", "shift",
       "fixed_vel", "pad_mode", "keyboard", "chords", "step", "scene", "pattern", "events",
       "variation", "duplicate", "select", "solo", "mute",
       "encoder_up", "encoder_left", "encoder_right", "encoder_down"]
)

POTS = ["mic_gain", "headphones", "master"]  # 12-bit analog pots, bytes 36-41
POT_DEADBAND = 32                            # ignore ADC noise below this

# Touch strip, report 0x01: bytes 28-29 just count up (a timestamp); 30-31 are finger 1's
# position and 32-33 finger 2's, from 1 at the far left to STRIP_RANGE at the far right
# (0 = not touched). Found by sliding fingers along it.
STRIP_FINGERS = {1: 30, 2: 32}
STRIP_RANGE = 1024

KNOB_RANGE = 1000     # the 8 knobs are endless pots reporting 0-999 and wrapping
KNOB_MIN_UNTOUCHED = 5  # untouched knobs drift a little; only count bigger jumps

# Pad entry types (high nibble of each entry's 2nd byte). A press starts with a hit,
# or with a soft touch if it starts gently (value 0-100), then sends pressure while held.
# Releases come as touch_release after a soft touch, release after a hit. A report's list
# of entries ends at the first all-zero slot; anything after it is stale.
PAD_SOFT_TOUCH, PAD_HIT, PAD_TOUCH_RELEASE, PAD_RELEASE, PAD_PRESSURE = range(5)

# Indexed LED colours: 4 values per hue starting at 4, +2 for full brightness.
COLORS = ["red", "orange", "light_orange", "warm_yellow", "yellow", "lime", "green", "mint",
          "cyan", "turquoise", "blue", "plum", "violet", "purple", "magenta", "fuchsia"]


def led_value(color, bright=True):
    return 4 * (COLORS.index(color) + 1) + (2 if bright else 0)


class Event(NamedTuple):
    kind: str       # button, touch, status, encoder, knob, pot, pad, strip
    target: object  # control name, knob number 1-8, pad number 0-15 or strip finger 1-2
    action: str     # press/release, on/off, turn, set, for pads hit/pressure/release,
                    # for the strip touch/move/release
    value: int = 0  # turn amount, pot level, pad velocity/pressure (0-4095) or strip position


class MaschineMK3:
    def __init__(self):
        self.dev = hid.device()
        self.dev.open(VID, PID)
        self.strip_leds = [0] * 25
        self.pad_leds = [0] * 16
        self.button_leds = [0] * len(BUTTON_LEDS)
        self.lights_held = False  # a light show has the lights: show() and show_buttons() only remember
        self.knob_pos = None  # last reported position of each knob
        self.pot_levels = None
        self.pads_down = set()
        self._last_controls = None
        self.last_report = None  # most recent raw report read by poll()
        self.connected = True    # False once a read or write fails: unplugged
        # The device only reports changes, so ask for the current state as the baseline.
        self._decode_controls(self.dev.get_input_report(REPORT_CONTROLS, 42))

    def close(self):
        if self.connected:
            try:
                self.clear()
            except OSError:
                pass
        self.dev.close()

    def poll(self, timeout_ms=100):
        """Wait up to timeout_ms for one report and return the events in it."""
        try:
            report = self.dev.read(64, timeout_ms)
        except OSError:
            self.connected = False
            raise
        if not report:
            return []
        self.last_report = report
        return self.decode(report)

    def decode(self, report):
        if report[0] == REPORT_CONTROLS:
            return self._decode_controls(report)
        if report[0] == REPORT_PADS:
            return self._decode_pads(report)
        return []

    def _decode_controls(self, r):
        prev, self._last_controls = self._last_controls, r
        knobs = [r[12 + 2 * k] | r[13 + 2 * k] << 8 for k in range(8)]
        pots = [r[36 + 2 * p] | r[37 + 2 * p] << 8 for p in range(3)]
        if prev is None:  # baseline from __init__
            self.knob_pos, self.pot_levels = knobs, pots
            return []

        events = []
        for i, names in enumerate(BUTTON_BITS, start=1):
            changed = prev[i] ^ r[i]
            for bit, name in enumerate(names):
                if not changed >> bit & 1:
                    continue
                down = r[i] >> bit & 1
                name = name or f"unknown_{i}.{bit}"
                if name in STATUS_BITS:
                    events.append(Event("status", name, "on" if down else "off"))
                elif name.endswith("_touch"):
                    events.append(Event("touch", name, "press" if down else "release"))
                else:
                    events.append(Event("button", name, "press" if down else "release"))

        step = ((r[11] & 0x0F) - (prev[11] & 0x0F) + 8) % 16 - 8
        if step:
            events.append(Event("encoder", "main", "turn", step))

        for k, pos in enumerate(knobs):
            delta = (pos - self.knob_pos[k] + KNOB_RANGE // 2) % KNOB_RANGE - KNOB_RANGE // 2
            touched = r[10] >> (7 - k) & 1
            if delta and (touched or abs(delta) >= KNOB_MIN_UNTOUCHED):
                events.append(Event("knob", k + 1, "turn", delta))
            self.knob_pos[k] = pos

        for p, level in enumerate(pots):
            if abs(level - self.pot_levels[p]) >= POT_DEADBAND:
                events.append(Event("pot", POTS[p], "set", level))
                self.pot_levels[p] = level

        for finger, offset in STRIP_FINGERS.items():
            pos, before = r[offset] | r[offset + 1] << 8, prev[offset] | prev[offset + 1] << 8
            if pos != before:
                action = "release" if not pos else "touch" if not before else "move"
                events.append(Event("strip", finger, action, pos))

        return events

    def _decode_pads(self, r):
        """One hit per press (value 0-4095 = strike strength), pressure while held, one release."""
        events = []
        for i in range(1, len(r) - 2, 3):
            pad, hi, lo = r[i], r[i + 1], r[i + 2]
            if not (pad or hi or lo):
                break  # end of the list: later slots hold leftovers from earlier reports
            entry, value = hi >> 4, (hi & 0x0F) << 8 | lo
            if entry in (PAD_SOFT_TOUCH, PAD_HIT):
                if pad not in self.pads_down:
                    self.pads_down.add(pad)
                    events.append(Event("pad", pad, "hit", value))
            elif entry in (PAD_TOUCH_RELEASE, PAD_RELEASE):
                if pad in self.pads_down:
                    self.pads_down.discard(pad)
                    events.append(Event("pad", pad, "release"))
            elif entry == PAD_PRESSURE and pad in self.pads_down:
                events.append(Event("pad", pad, "pressure", value))
        return events

    def set_pad(self, pad, color=None, bright=True):
        """Set one pad's colour (None = off). Call show() to send it."""
        self.pad_leds[pad] = led_value(color, bright) if color else 0

    def show(self):
        if not self.lights_held:
            self._write(bytes([REPORT_PAD_LEDS, *self.strip_leds, *self.pad_leds]))

    def set_button(self, name, value):
        """Set one button light (see BUTTON_LEDS). Call show_buttons() to send it."""
        self.button_leds[BUTTON_LEDS.index(name)] = value

    def show_buttons(self):
        if not self.lights_held:
            self._write(bytes([REPORT_BUTTON_LEDS, *self.button_leds]))

    def show_frame(self, strip, pads, buttons):
        """Send a light show's frame (25 strip, 16 pad and 62 button values) as it is,
        leaving the remembered lights alone."""
        self._write(bytes([REPORT_PAD_LEDS, *strip, *pads]))
        self._write(bytes([REPORT_BUTTON_LEDS, *buttons]))

    def _write(self, report):
        """Send an output report. Once the MK3 is gone, writes do nothing (and the first
        failure raises, so the caller notices)."""
        if not self.connected:
            return
        try:
            if self.dev.write(report) < 0:
                raise OSError("write failed")
        except OSError:
            self.connected = False
            raise

    def clear(self):
        self.lights_held = False
        self.strip_leds = [0] * 25
        self.pad_leds = [0] * 16
        self.button_leds = [0] * len(BUTTON_LEDS)
        self.show()
        self.show_buttons()

    def sweep(self, delay=0.04):
        """Light pads 0-15 in order, then clear: a quick check that LEDs and pad order are right."""
        for pad in range(16):
            self.set_pad(pad, COLORS[pad])
            self.show()
            time.sleep(delay)
        time.sleep(0.3)
        self.clear()


def present():
    """Is an MK3 plugged in? Cheap enough to ask every second."""
    return bool(hid.enumerate(VID, PID))


def connect(wait=False, stop=None):
    """Open the MK3, or exit with a hint if that fails. With wait=True, keep trying
    (once a second) until it's plugged in and free, or until `stop` (an Event) is set,
    which returns None."""
    waiting = False
    while not (stop and stop.is_set()):
        try:
            return MaschineMK3()
        except OSError as e:
            if not wait:
                raise SystemExit(f"Couldn't open the Maschine MK3 ({e}). "
                                 "Is it plugged in, and is Maschine / Native Instruments software closed?")
            if not waiting:
                print("Waiting for the Maschine MK3: plug it in (and close Native Instruments software)...")
                waiting = True
            time.sleep(1)
    return None


def main():
    parser = argparse.ArgumentParser(description="Read the Maschine MK3 and light pads you hit.")
    parser.add_argument("--raw", action="store_true",
                        help="also print each raw report that differs from the previous one")
    parser.add_argument("--pressure", action="store_true",
                        help="also print pad pressure (aftertouch) updates while pads are held")
    args = parser.parse_args()

    mk3 = connect()
    print("Connected. Hit pads, press buttons, turn knobs. Ctrl+C to quit.")
    last_raw = {}
    try:
        mk3.sweep()
        while True:
            events = mk3.poll()
            report = mk3.last_report
            if args.raw and report and last_raw.get(report[0]) != report:
                print("raw", bytes(report).hex(" "))
                last_raw[report[0]] = report
            for ev in events:
                if ev.action != "pressure" or args.pressure:
                    print(f"{ev.kind:8} {ev.target!s:15} {ev.action:13} {ev.value or ''}")
                if ev.kind == "pad" and ev.action == "hit":
                    mk3.set_pad(ev.target, COLORS[ev.target])
                    mk3.show()
                elif ev.kind == "pad" and ev.action == "release":
                    mk3.set_pad(ev.target, None)
                    mk3.show()
    except KeyboardInterrupt:
        print()
    finally:
        mk3.close()


if __name__ == "__main__":
    main()
