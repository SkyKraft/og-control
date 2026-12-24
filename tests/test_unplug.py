"""Unplugging the MK3: held notes are released, the bridge picks up a new device,
and the screens come back on their own."""
import time

from helpers import FakeDevice, FakeMidi, check, finish, quiet

import og_mk3 as mk3
import mk3_midi
from mk3_dashboard import Dashboard


# reconnect(): notes released, the new device takes over
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
with quiet():
    bridge.handle(mk3.Event("pad", 12, "hit", 3000))
bridge.strip_mode, bridge.strip_note, bridge.strip_value = "notes", 64, 0.5
fresh = FakeDevice()
mk3.connect = lambda **_: fresh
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
