"""Unplugging the MK3: writes go quiet after the first failure, held notes are released,
the bridge picks up a new device, and the screens come back on their own."""
import time

from helpers import FakeDevice, FakeMidi, check, finish, quiet

import mk3
import mk3_midi
from mk3_dashboard import Dashboard


class Unplugged:
    """A USB handle whose device has gone."""

    def __init__(self):
        self.writes = 0

    def write(self, data):
        self.writes += 1
        return -1

    def read(self, size, timeout):
        raise OSError("read error")

    def close(self):
        pass


def gone_device():
    d = mk3.MaschineMK3.__new__(mk3.MaschineMK3)
    d.dev, d.connected, d.lights_held = Unplugged(), True, False
    d.strip_leds, d.pad_leds, d.button_leds = [0] * 25, [0] * 16, [0] * len(mk3.BUTTON_LEDS)
    return d


d = gone_device()
try:
    d.show()
    check("the first failed write raises", "no error", "OSError")
except OSError:
    check("the first failed write raises, and marks it unplugged", d.connected, False)
d.show()
d.show_buttons()
check("later writes do nothing", d.dev.writes, 1)
d2 = gone_device()
try:
    d2.poll()
except OSError:
    pass
check("a failed read marks it unplugged", d2.connected, False)
d.close()
check("closing an unplugged device is fine", True, True)

# reconnect(): notes released, the new device takes over
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(d, midi)
with quiet():
    bridge.handle(mk3.Event("pad", 12, "hit", 3000))
bridge.strip_mode, bridge.strip_note, bridge.strip_value = "notes", 64, 0.5
fresh = FakeDevice()
mk3.connect = lambda wait=False, stop=None: fresh
midi.sent.clear()
with quiet():
    device = mk3_midi.reconnect(bridge)
check("the held pad and the strip's note are released", sorted(m for m in midi.sent if m[0] & 0xF0 == 0x80),
      [[0x80, 36, 0], [0x80, 64, 0]])
check("the bridge uses the new device and redraws its lights", (device is fresh, bridge.device is fresh, fresh.shows >= 2),
      (True, True, True))


class FlakyScreens:
    """Screens that fail, stay gone for one retry, then come back."""

    def __init__(self):
        self.gone, self.reopened, self.frames = True, 0, 0

    def show(self, display, image):
        if self.gone:
            raise OSError("USB gone")
        self.frames += 1

    def reopen(self):
        self.reopened += 1
        if self.reopened < 2:
            raise OSError("still gone")
        self.gone = False

    def clear(self):
        pass

    def close(self):
        pass


screens = FlakyScreens()
dash = Dashboard(screens, bridge, mk3_midi.KNOB_CCS, mk3_midi.ENCODER_CC)
time.sleep(3)
check("the screen thread survived, retried, and drew again", (dash.thread.is_alive(), screens.reopened, screens.frames >= 1),
      (True, 2, True))
dash.close()

finish()
