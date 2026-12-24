"""Opening, lighting, reading and unplugging an MK3, with a stand-in for the USB handle."""
import threading

from checks import check, finish

import og_mk3
from og_mk3 import BUTTON_LEDS, MK3, Event, led_value
from og_mk3 import controls

START = [1] + [0] * 41


class FakeHandle:
    """Plays hid.device(): `reports` are read in turn, then it's unplugged."""
    refuse, reports, baseline_fails = 0, [], False
    opened = []

    def open(self, vendor, product):
        if FakeHandle.refuse:
            FakeHandle.refuse -= 1
            raise OSError("open failed")
        self.wrote, self.closed, self.gone = [], False, False
        self.queue = list(FakeHandle.reports)
        FakeHandle.opened.append(self)

    def get_input_report(self, report_id, size):
        if FakeHandle.baseline_fails:
            raise OSError("read error")
        return START

    def read(self, size, timeout):
        if not self.queue:
            self.gone = True
            raise OSError("read error")
        return self.queue.pop(0)

    def write(self, data):
        self.wrote.append(data)
        return -1 if self.gone else len(data)

    def close(self):
        self.closed = True


controls.hid.device = FakeHandle
controls.time.sleep = lambda seconds: None

# lights
with MK3() as mk3:
    mk3.set_pad(3, "red")
    mk3.strip_leds[0] = led_value("cyan", False)
    mk3.show()
    sent = mk3.dev.wrote[-1]
    check("pads and strip: report 0x81, 25 strip lights then 16 pads", (len(sent), sent[0], sent[1], sent[26 + 3]),
          (42, 0x81, 36, 6))
    mk3.set_button("play", 127)
    mk3.show_buttons()
    sent = mk3.dev.wrote[-1]
    check("buttons: report 0x80, one byte each", (len(sent), sent[0], sent[1 + BUTTON_LEDS.index("play")]), (63, 0x80, 127))
    handle = mk3.dev
check("leaving `with` switches the lights off and closes it", (any(handle.wrote[-2][1:]), any(handle.wrote[-1][1:]), handle.closed),
      (False, False, True))

# events, then unplugged
play = list(START)
play[6] = 0x20
FakeHandle.reports = [play, [], START]
mk3, seen = MK3(), []
try:
    for event in mk3.events():
        seen.append(event)
except OSError:
    seen.append("unplugged")
check("events() gives each event, then raises when it's unplugged", seen,
      [Event("button", "play", "press"), Event("button", "play", "release"), "unplugged"])
check("and it knows", mk3.connected, False)
mk3.show()
check("lighting it then does nothing", mk3.dev.wrote, [])
mk3.close()
check("closing it is fine", mk3.dev.closed, True)

mk3 = MK3()
mk3.dev.gone = True
for attempt in ("raises", "is quiet"):
    try:
        mk3.show()
        got = "is quiet"
    except OSError:
        got = "raises"
    check(f"unplugged while lighting it: attempt {len(mk3.dev.wrote)} {attempt}", got, attempt)

# opening
FakeHandle.refuse = 1
try:
    og_mk3.connect()
    got = None
except OSError as e:
    got = "Is it plugged in" in str(e)
check("connect() raises OSError, with a hint, and doesn't quit the program", got, True)
FakeHandle.refuse, waits = 3, []
check("connect(wait=True) keeps trying", isinstance(og_mk3.connect(wait=True, on_wait=lambda: waits.append(1)), MK3), True)
check("and says it's waiting once", waits, [1])
stop = threading.Event()
FakeHandle.refuse = 99
check("until it's told to stop", og_mk3.connect(wait=True, stop=stop, on_wait=stop.set), None)
FakeHandle.refuse, FakeHandle.baseline_fails = 0, True
try:
    MK3()
except OSError:
    pass
check("one that opens but can't be read is let go of", FakeHandle.opened[-1].closed, True)

finish()
