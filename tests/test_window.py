"""The app's window (mk3_window.py): a running dashboard's frames reach the view, the status
line and the "waiting" message follow the bridge, and it renders. Needs PyObjC,
which the app's Python has (build/venv/bin/python tests/test_window.py); skipped without it."""
import time

from helpers import FAKE_SCREENS, OUTPUT, FakeDevice, FakeMidi, check, finish, quiet, tap

try:
    import AppKit
except ImportError:
    print("no PyObjC here: run it with build/venv/bin/python")
    finish()

from PIL import Image, ImageStat

import mk3_midi
import mk3_window
from mk3_dashboard import Dashboard

AppKit.NSApplication.sharedApplication()
status = {"mk3": True, "live": True, "mode": "drums: notes 36-51"}
paused = False
abouts = []
window = mk3_window.ScreensWindow("OG Control", status, lambda: paused, lambda: abouts.append(1))
view = window.view

bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
dashboard = Dashboard(FAKE_SCREENS, bridge, mk3_midi.KNOB_CCS, mk3_midi.ENCODER_CC, mirror=window.mirror, boot=False)
with quiet():
    for event in tap(5):
        bridge.handle(event)
        dashboard.handle(event)
time.sleep(0.4)  # the dashboard's thread draws
window.tick()
check("the dashboard's frames reach the view, at 2x", [image.representations()[0].pixelsWide() for image in view.images], [960, 960])
check("connected: no message, green dots, the mode", (view.message, [text for _, text in view.status], view.mode),
      (None, ["MK3 connected", "Ableton Live connected"], "Drums: notes 36-51"))


def render(name):
    bounds = view.bounds()
    rep = view.bitmapImageRepForCachingDisplayInRect_(bounds)
    view.cacheDisplayInRect_toBitmapImageRep_(bounds, rep)
    data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None)
    path = OUTPUT / name
    data.writeToFile_atomically_(str(path), True)
    return Image.open(path).convert("RGB")


def left_screen(image):
    scale = image.width / mk3_window.WIDTH
    m = mk3_window.MARGIN * scale
    return ImageStat.Stat(image.crop((m, m, m + mk3_window.SCREEN_W * scale, m + mk3_window.SCREEN_H * scale)))


connected = render("window.png")
check("the left screen has a picture in it", max(left_screen(connected).stddev) > 10, True)
dashboard.close()
window.tick()
check("each frame is taken once: none wait after a tick", window.frames, [None, None])

status.update(mk3=False, live=False, mode="")
window.tick()
check("unplugged: the waiting message", view.message[0], "Waiting for the Maschine MK3")
check("unplugged: the last frames stay, dimmed", view.images[0] is not None, True)
waiting = render("window_waiting.png")
check("dimmed: darker than when live", sum(left_screen(waiting).mean) < sum(left_screen(connected).mean) / 2, True)

paused = True
window.tick()
check("paused: says so", view.message[0], "Paused")

view.setFrameSize_((mk3_window.WIDTH * 1.5, mk3_window.HEIGHT * 1.5))
check("renders at another size", render("window_big.png").width >= mk3_window.WIDTH * 1.5, True)

menu_titles = [window.menus.itemAtIndex_(i).submenu().title() for i in range(window.menus.numberOfItems())]
check("the Mac menu bar's menus", menu_titles, ["OG Control", "Window"])
about = window.menus.itemAtIndex_(0).submenu().itemAtIndex_(0)
AppKit.NSApplication.sharedApplication().sendAction_to_from_(about.action(), about.target(), about)
check("About in the menu reaches the app", abouts, [1])

finish()
