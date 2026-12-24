"""The Settings window (mk3_settings_window.py): it shows what the bridge reports, and its
changes reach the bridge as requests the bridge applies. Renders
tests/output/settings_window.png. Needs PyObjC (build/venv/bin/python); skipped without it."""
from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, quiet

try:
    import AppKit
except ImportError:
    print("no PyObjC here: run it with build/venv/bin/python")
    finish()

import mk3_midi
import mk3_settings_window

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one
AppKit.NSApplication.sharedApplication()


class FakeApp:
    def __init__(self):
        self.toggles = {"sound": True, "idle": True, "music": False, "ripples": True}

    def toggle_state(self, key):
        return self.toggles[key]

    def set_toggle(self, key, on):
        self.toggles[key] = on


bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
bridge.profiles["Logic Pro"] = mk3_midi.default_mapping()
bridge.profiles["Logic Pro"]["knobs"][0] = 74
options = {"theme": "CRIMSON GOLD"}
status = {"settings": bridge.public_settings()}
app = FakeApp()
window = mk3_settings_window.SettingsController.alloc().initWithApp_options_status_(app, options, status)
window.show()
controls = window.controls
check("the toggles show the app's", [controls[k].state() for k, _ in mk3_settings_window.TOGGLES], [1, 1, 0, 1])
check("the theme, kit and genre", [str(controls[k].titleOfSelectedItem()) for k in ("theme", "kit_style", "pattern_genre")],
      ["Crimson Gold", "808", "House"])
check("the mappings: Default first, then the apps", [str(t) for t in controls["profile"].itemTitles()],
      ["Default", "Logic Pro"])
check("Default's knob CCs", [str(f.stringValue()) for f in window.knob_fields], [str(cc) for cc in range(14, 22)])
controls["profile"].selectItemWithTitle_("Logic Pro")
window.choseProfile_(controls["profile"])
check("choosing an app shows its own", str(window.knob_fields[0].stringValue()), "74")

controls["kit_style"].selectItemWithTitle_("Lofi")
window.chose_(controls["kit_style"])
controls["channel"].selectItemAtIndex_(9)
window.chose_(controls["channel"])
window.knob_fields[2].setStringValue_("71")
window.typedCC_(window.knob_fields[2])
controls["music"].setState_(1)
window.toggled_(controls["music"])
check("changes become requests", options["requests"],
      [("kit_style", "LOFI"), ("channel", 9), ("knobs", "Logic Pro", [74, 15, 71, 17, 18, 19, 20, 21])])
check("the toggles go to the app", app.toggles["music"], True)
with quiet():
    while options["requests"]:
        bridge.apply(options["requests"].pop(0))
check("and the bridge applies them", (bridge.kit_style, bridge.channel, bridge.profiles["Logic Pro"]["knobs"][2]),
      ("LOFI", 9, 71))
window.request("add_profile", "Serum")
window.request("remove_profile", "Logic Pro")
with quiet():
    while options["requests"]:
        bridge.apply(options["requests"].pop(0))
check("mappings added and removed", sorted(bridge.profiles), ["Default", "Serum"])

view = window.window.contentView()
rep = view.bitmapImageRepForCachingDisplayInRect_(view.bounds())
view.cacheDisplayInRect_toBitmapImageRep_(view.bounds(), rep)
data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
data.writeToFile_atomically_(str(OUTPUT / "settings_window.png"), True)
check("it renders", (OUTPUT / "settings_window.png").stat().st_size > 5000, True)

finish()
