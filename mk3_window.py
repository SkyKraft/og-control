"""The app's window: the MK3's two screens, live, so whatever's tapped, turned or launched on
the MK3 shows on the Mac too. The dashboard draws its frames at 2x, so they're sharp here.

The dashboard hands frames over on its own thread (ScreensWindow.mirror); a timer on the main
thread puts the newest ones on screen.
"""
import io
import threading

import AppKit
import objc

FPS = 30
SCREEN_W, SCREEN_H = 480, 272  # points: one MK3 screen at 100%
MARGIN, GAP, STATUS_H = 24, 20, 44
WIDTH = 2 * SCREEN_W + GAP + 2 * MARGIN  # the content at 100%; it scales with the window
HEIGHT = MARGIN + SCREEN_H + STATUS_H
BACKGROUND = (0.075, 0.075, 0.09)
TEXT = (0.62, 0.62, 0.68)
GREEN, AMBER, GREY = (0.3, 0.85, 0.45), (1.0, 0.7, 0.2), (0.42, 0.42, 0.47)


def color(rgb, alpha=1.0):
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, alpha)


def ns_image(image):
    """A PIL image as an NSImage, by way of BMP (a third of a millisecond at 960x544)."""
    buffer = io.BytesIO()
    image.save(buffer, "BMP")
    data = buffer.getvalue()
    rep = AppKit.NSBitmapImageRep.imageRepWithData_(AppKit.NSData.dataWithBytes_length_(data, len(data)))
    rep = rep.bitmapImageRepByRetaggingWithColorSpace_(AppKit.NSColorSpace.sRGBColorSpace())
    result = AppKit.NSImage.alloc().initWithSize_(rep.size())
    result.addRepresentation_(rep)
    return result


def draw_text(text, size, weight, fill, x, y, align="left"):
    """Draw text with its middle at y; returns its width. (Not a ScreensView method:
    PyObjC would take a name with underscores for an Objective-C selector.)"""
    attributes = {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(size, weight),
                  AppKit.NSForegroundColorAttributeName: fill}
    string = AppKit.NSAttributedString.alloc().initWithString_attributes_(text, attributes)
    width, height = string.size()
    x -= {"left": 0, "center": width / 2, "right": width}[align]
    string.drawAtPoint_((x, y - height / 2))
    return width


class ScreensView(AppKit.NSView):
    """Both screens side by side in their bezels, a status line under them, and a message
    over them while there's nothing live to show. Drawn at 100% and scaled to fit."""

    def initWithFrame_(self, frame):
        self = objc.super(ScreensView, self).initWithFrame_(frame)
        if self is not None:
            self.images = [None, None]
            self.message = None  # (title, detail) over the screens
            self.status = ()     # (dot colour, text) along the bottom left
            self.mode = ""       # bottom right
        return self

    def isFlipped(self):
        return True

    def isOpaque(self):
        return True

    def drawRect_(self, rect):
        bounds = self.bounds()
        color(BACKGROUND).setFill()
        AppKit.NSRectFill(bounds)
        w, h = bounds.size.width, bounds.size.height
        scale = min(w / WIDTH, h / HEIGHT)
        transform = AppKit.NSAffineTransform.transform()
        transform.translateXBy_yBy_((w - WIDTH * scale) / 2, (h - HEIGHT * scale) / 2)
        transform.scaleBy_(scale)
        transform.concat()

        for screen in (0, 1):
            box = ((MARGIN + screen * (SCREEN_W + GAP), MARGIN), (SCREEN_W, SCREEN_H))
            bezel = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                AppKit.NSInsetRect(box, -6, -6), 10, 10)
            color((0, 0, 0)).setFill()
            bezel.fill()
            color((1, 1, 1), 0.09).setStroke()
            bezel.stroke()
            if self.images[screen] is not None:
                self.images[screen].drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                    box, AppKit.NSZeroRect, AppKit.NSCompositingOperationSourceOver,
                    0.22 if self.message else 1.0, True, None)
        if self.message:
            title, detail = self.message
            middle = MARGIN + SCREEN_H / 2
            draw_text(title, 24, AppKit.NSFontWeightSemibold, color((1, 1, 1), 0.92), WIDTH / 2, middle - 16, "center")
            draw_text(detail, 13, AppKit.NSFontWeightRegular, color(TEXT), WIDTH / 2, middle + 18, "center")

        y = MARGIN + SCREEN_H + STATUS_H / 2 + 2
        x = MARGIN
        for dot, text in self.status:
            color(dot).setFill()
            AppKit.NSBezierPath.bezierPathWithOvalInRect_(((x, y - 4), (8, 8))).fill()
            x += 14 + draw_text(text, 12, AppKit.NSFontWeightMedium, color(TEXT), x + 14, y) + 24
        draw_text(self.mode, 12, AppKit.NSFontWeightMedium, color(TEXT), WIDTH - MARGIN, y, "right")


class WindowEvents(AppKit.NSObject):
    """The window's delegate, and the target of its frame timer."""

    def windowWillClose_(self, notification):
        self.owner.closed()

    def tick_(self, timer):
        self.owner.tick()

    def about_(self, sender):
        self.owner.about()


class ScreensWindow:
    def __init__(self, title, status, paused, about):
        """`status` is the bridge's status dict, `paused` says whether it's paused, and
        `about` shows the About box."""
        self.status, self.paused, self.about = status, paused, about
        self.lock = threading.Lock()
        self.frames = [None, None]  # the newest frames from the dashboard, not yet shown
        style = (AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable
                 | AppKit.NSWindowStyleMaskMiniaturizable | AppKit.NSWindowStyleMaskResizable)
        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (WIDTH, HEIGHT)), style, AppKit.NSBackingStoreBuffered, False)
        self.window.setTitle_(title)
        self.window.setReleasedWhenClosed_(False)
        self.window.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameDarkAqua))
        self.window.setBackgroundColor_(color(BACKGROUND))
        self.window.setContentAspectRatio_((WIDTH, HEIGHT))
        self.window.setContentMinSize_((WIDTH / 2, HEIGHT / 2))
        self.view = ScreensView.alloc().initWithFrame_(((0, 0), (WIDTH, HEIGHT)))
        self.window.setContentView_(self.view)
        self.window.center()
        self.window.setFrameAutosaveName_("Screens")  # opens where it was last time
        self.events = WindowEvents.alloc().init()
        self.events.owner = self
        self.window.setDelegate_(self.events)
        self.timer = None
        self.menus = self._menus(title)

    @property
    def visible(self):
        return bool(self.window.isVisible())

    def mirror(self, screen, image):
        """A frame the dashboard drew, from its thread."""
        with self.lock:
            self.frames[screen] = image

    def show(self):
        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)  # in the Dock while it's open
        app.setMainMenu_(self.menus)
        app.activateIgnoringOtherApps_(True)
        self.window.makeKeyAndOrderFront_(None)
        if self.timer is None:
            self.timer = AppKit.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                1 / FPS, self.events, "tick:", None, True)
            # common modes: keeps going while the window is resized or a menu is open
            AppKit.NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer, AppKit.NSRunLoopCommonModes)
        self.tick()

    def closed(self):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)

    def tick(self):
        with self.lock:
            frames, self.frames = self.frames, [None, None]
        view, changed = self.view, False
        for screen, image in enumerate(frames):
            if image is not None:
                view.images[screen] = ns_image(image)
                changed = True
        s, paused = self.status, self.paused()
        if paused:
            message = ("Paused", "Resume from OG Control in the menu bar.")
        elif not s.get("mk3"):
            message = ("Waiting for the Maschine MK3", "Plug it in, and quit Maschine and other Native Instruments software.")
        else:
            message = None
        status = ((GREEN, "MK3 connected") if s.get("mk3") else (GREY if paused else AMBER, "MK3 not connected"),
                  (GREEN, "Ableton Live connected") if s.get("live") else (GREY, "Ableton Live not connected"))
        mode = s.get("mode", "").capitalize() if s.get("mk3") and not paused else ""
        if changed or (message, status, mode) != (view.message, view.status, view.mode):
            view.message, view.status, view.mode = message, status, mode
            view.setNeedsDisplay_(True)

    def _menus(self, title):
        """The Mac's menu bar while the window is in front: About, Hide and Quit, and a
        Window menu, so Cmd-Q, Cmd-W and friends work."""
        menubar = AppKit.NSMenu.alloc().init()
        for name, items in ((title, ((f"About {title}", "about:", ""), None, (f"Hide {title}", "hide:", "h"),
                                     None, (f"Quit {title}", "terminate:", "q"))),
                            ("Window", (("Close", "performClose:", "w"), ("Minimize", "performMiniaturize:", "m"),
                                        ("Zoom", "performZoom:", "")))):
            menu = AppKit.NSMenu.alloc().initWithTitle_(name)
            for item in items:
                if item is None:
                    menu.addItem_(AppKit.NSMenuItem.separatorItem())
                    continue
                entry = menu.addItemWithTitle_action_keyEquivalent_(*item)
                if item[1] == "about:":
                    entry.setTarget_(self.events)
            holder = AppKit.NSMenuItem.alloc().init()
            holder.setSubmenu_(menu)
            menubar.addItem_(holder)
        AppKit.NSApplication.sharedApplication().setWindowsMenu_(menu)
        return menubar
