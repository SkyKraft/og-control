"""The Windows parts that run anywhere: finding loopback MIDI ports, audiotap's mixing down,
and the Tk windows (skipped without Tk: build/venv/bin/python has it)."""
import sys
import time
from types import SimpleNamespace

from helpers import check, finish, quiet

import numpy as np

import mk3_midi
from og_mk3 import screens as mk3_screens


class FakePort:
    names = []
    opened = []

    def __init__(self):
        self.closed = False

    def get_ports(self):
        return self.names

    def open_port(self, number):
        self.opened.append(self.names[number])

    def send_message(self, message):
        self.sent = message

    def get_message(self):
        return ([144, 60, 100], 0.0)

    def close_port(self):
        self.closed = True


mk3_midi.PORT_LOOK = 0.0
port = mk3_midi.LoopbackPort(FakePort, "OG Control")
FakePort.names = ["Microsoft GS Wavetable Synth 0", "OG Control Return 1"]
port.send_message([144, 60, 100])
check("no port of that name: nothing's opened, and MIDI goes nowhere", (FakePort.opened, port.port), ([], None))
check("no port, no messages", port.get_message(), None)
FakePort.names = ["OG Control Return 1", "OG Control 2"]
with quiet():
    port.send_message([144, 60, 100])
check("made while running: found, with Windows' number after its name", FakePort.opened, ["OG Control 2"])
check("and used", port.port.sent, [144, 60, 100])
check("messages come through", port.get_message()[0], [144, 60, 100])
port.close_port()
check("closed", port.port, None)
check("NoScreens takes what the dashboard does", [mk3_screens.NoScreens().show(0, None), mk3_screens.NoScreens().clear(),
                                                  mk3_screens.NoScreens().reopen(), mk3_screens.NoScreens().close()], [None] * 4)

sys.modules.setdefault("pyaudiowpatch", SimpleNamespace())  # only its mono() is used here
import mk3_audiotap_win  # noqa: E402
left_right = np.array([1.0, 0.0, 0.5, 0.5], np.float32).tobytes()
check("audiotap mixes down to mono", np.frombuffer(mk3_audiotap_win.mono(left_right, 2), np.float32).tolist(), [0.5, 0.5])

try:
    import tkinter
    root = tkinter.Tk()
except Exception:  # not built with Tk, or no display
    print("no Tk here: run it with build/venv/bin/python")
    finish()

from PIL import Image  # noqa: E402

import mk3_window_tk  # noqa: E402

root.withdraw()
status = {"mk3": True, "live": False, "mode": "drums: notes 36-51", "midi": SimpleNamespace(port=None), "screens": False}
paused = False
window = mk3_window_tk.ScreensWindow(root, "OG Control", status, lambda: paused)
check("starts hidden", window.visible, False)
window.show()
root.update()
check("shows", window.visible, True)
message, line, mode = window.state()
check("connected: no message, and the mode", (message, mode), (None, "Drums: notes 36-51"))
check("says what's missing", [text for _, text in line], ["MK3 connected", "Ableton Live not connected",
                                                          'No "OG Control" MIDI port: make it in loopMIDI',
                                                          "MK3 screens need WinUSB (see the README)"])
window.mirror(0, Image.new("RGB", (960, 544), "red"))
window.mirror(1, Image.new("RGB", (960, 544), "blue"))
deadline = time.monotonic() + 1
while window.photos[1] is None and time.monotonic() < deadline:
    root.update()
check("the dashboard's frames reach the window", [photo is not None for photo in window.photos], [True, True])
paused = True
check("paused says so", window.state()[0][0], "Paused")
window.window.withdraw()
check("closing hides it", window.visible, False)

toggles = {"sound": True, "idle": False, "music": True, "ripples": False}
app = SimpleNamespace(toggle_state=toggles.get, set_toggle=toggles.__setitem__)
options = {"theme": "PHOSPHOR"}
reported = {"settings": {"kit_style": "808", "pattern_genre": "HOUSE", "channel": 3, "curve": 0.7,
                         "profiles": {"Default": {"knobs": list(range(14, 22))}, "Live": {"knobs": list(range(30, 38))}}}}
settings = mk3_window_tk.SettingsWindow(root, app, options, reported, lambda: {"Spotify", "Live"})
settings.show()
root.update()
check("shows what the bridge reports", (settings.vars["theme"].get(), settings.vars["channel"].get(), settings.vars["curve"].get()),
      ("Phosphor", "4", 0.7))
check("toggles", [settings.vars[key].get() for key in toggles], list(toggles.values()))
check("apps without a mapping can have one", list(settings.controls["add"]["values"]), ["Spotify"])
settings.vars["channel"].set("5")
settings.controls["channel"].event_generate("<<ComboboxSelected>>")
root.update()
check("a change goes to the bridge", options["requests"].pop(), ("channel", 4))
settings.vars["profile"].set("Live")
settings._chose_profile()
check("a profile's knobs", settings.knob_vars[0].get(), "30")
settings.knob_vars[0].set("200")
settings._typed_cc(None)
check("typed CCs are kept in range", options["requests"].pop(), ("knobs", "Live", [127, *range(31, 38)]))
settings._remove_profile()
check("removing a mapping", options["requests"].pop(), ("remove_profile", "Live"))
root.destroy()
finish()
