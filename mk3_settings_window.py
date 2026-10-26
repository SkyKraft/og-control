"""The app's Settings window: the light shows, the look, the kit, MIDI and the knobs' CC
mapping for each app, in one place instead of the menu.

It runs on the main thread; the bridge runs on its own. Changes go to the bridge as
requests (show_options["requests"], which the bridge's loop applies), and the window shows
what the bridge reports back (status["settings"]), a second at a time.
"""
import AppKit
import objc

import mk3_dashboard
import mk3_kit
import mk3_patterns

WIDTH = 520
ROW = 30
LABEL_W = 170
DEFAULT_PROFILE = "Default"
TOGGLES = [("sound", "Startup sound"), ("idle", "Light show when idle"), ("music", "Dance to music on the Mac"),
           ("ripples", "Hit ripples")]


def label(text, frame, bold=False, small=False):
    field = AppKit.NSTextField.labelWithString_(text)
    field.setFrame_(frame)
    size = 11 if small else 13
    field.setFont_(AppKit.NSFont.boldSystemFontOfSize_(size) if bold else AppKit.NSFont.systemFontOfSize_(size))
    if small:
        field.setTextColor_(AppKit.NSColor.secondaryLabelColor())
    return field


class SettingsController(AppKit.NSObject):
    """Builds the window and passes its changes on. `app` is the menu bar app (for the
    toggles it already keeps), `options` the shared show_options, `status` the bridge's."""

    def initWithApp_options_status_(self, app, options, status):
        self = objc.super(SettingsController, self).init()
        if self is None:
            return None
        self.app, self.options, self.status = app, options, status
        self.window = None
        self.controls = {}
        self.knob_fields = []
        self.shown_profile = DEFAULT_PROFILE
        return self

    # --- building

    def show(self):
        if self.window is None:
            self._build()
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.window.makeKeyAndOrderFront_(None)
        self.window.makeFirstResponder_(None)  # no field being typed in until one's clicked
        self.fill()

    def _build(self):
        height = 640
        style = AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable
        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (WIDTH, height)), style, AppKit.NSBackingStoreBuffered, False)
        self.window.setTitle_("OG Kontrol Settings")
        self.window.setReleasedWhenClosed_(False)
        self.window.center()
        view = self.window.contentView()
        y = height - 40

        def section(title):
            nonlocal y
            view.addSubview_(label(title, ((20, y), (WIDTH - 40, 20)), bold=True))
            y -= ROW

        def row(text, control, width=220):
            nonlocal y
            view.addSubview_(label(text, ((36, y), (LABEL_W, 22))))
            control.setFrame_(((36 + LABEL_W, y - 2), (width, 26)))
            view.addSubview_(control)
            y -= ROW

        section("Light shows")
        for key, text in TOGGLES:
            box = AppKit.NSButton.checkboxWithTitle_target_action_(text, self, "toggled:")
            box.setFrame_(((36, y), (WIDTH - 72, 22)))
            box.setIdentifier_(key)
            view.addSubview_(box)
            self.controls[key] = box
            y -= 24
        y -= 10

        section("Look and sound")
        for key, text, choices in (("theme", "Screen theme", [t.title() for t in mk3_dashboard.THEMES]),
                                   ("kit_style", "Built-in kit", [k.title() for k in mk3_kit.KITS]),
                                   ("pattern_genre", "Beat genre", [g.title() for g in mk3_patterns.GENRES])):
            popup = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(((0, 0), (220, 26)), False)
            popup.addItemsWithTitles_(choices)
            popup.setTarget_(self)
            popup.setAction_("chose:")
            popup.setIdentifier_(key)
            self.controls[key] = popup
            row(text, popup)
        y -= 6

        section("MIDI")
        channel = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(((0, 0), (90, 26)), False)
        channel.addItemsWithTitles_([str(n) for n in range(1, 17)])
        channel.setTarget_(self)
        channel.setAction_("chose:")
        channel.setIdentifier_("channel")
        self.controls["channel"] = channel
        row("Channel", channel, 90)
        curve = AppKit.NSSlider.sliderWithValue_minValue_maxValue_target_action_(0.5, 0.2, 1.0, self, "slid:")
        curve.setIdentifier_("curve")
        self.controls["curve"] = curve
        row("Velocity (soft to linear)", curve)
        y -= 6

        section("Knob mapping")
        view.addSubview_(label("Touch a knob on the MK3 and turn the encoder to change its CC there too.",
                               ((36, y + 6), (WIDTH - 72, 18)), small=True))
        y -= ROW - 6
        profile = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(((0, 0), (220, 26)), False)
        profile.setTarget_(self)
        profile.setAction_("choseProfile:")
        self.controls["profile"] = profile
        row("For", profile)
        for start in (0, 4):
            view.addSubview_(label(f"Knobs {start + 1}-{start + 4}", ((36, y), (LABEL_W, 22))))
            for i in range(4):
                field = AppKit.NSTextField.alloc().initWithFrame_(((36 + LABEL_W + i * 56, y - 2), (48, 24)))
                field.setTarget_(self)
                field.setAction_("typedCC:")
                field.setAlignment_(AppKit.NSTextAlignmentCenter)
                view.addSubview_(field)
                self.knob_fields.append(field)
            y -= ROW
        add = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(((36 + LABEL_W, y - 2), (220, 26)), True)
        add.setTarget_(self)
        add.setAction_("addProfile:")
        self.controls["add"] = add
        view.addSubview_(label("Another app", ((36, y), (LABEL_W, 22))))
        view.addSubview_(add)
        y -= ROW
        remove = AppKit.NSButton.buttonWithTitle_target_action_("Remove this app's mapping", self, "removeProfile:")
        remove.setFrame_(((36 + LABEL_W - 6, y - 4), (232, 30)))
        view.addSubview_(remove)
        self.controls["remove"] = remove
        AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(1.0, self, "refresh:", None, True)

    # --- what the bridge reports

    def refresh_(self, _):
        """Once a second, while it's open."""
        if self.window is not None and self.window.isVisible():
            self.fill()

    def fill(self):
        settings = self.status.get("settings") or {}
        for key, _ in TOGGLES:
            self.controls[key].setState_(1 if self.app.toggle_state(key) else 0)
        for key in ("theme", "kit_style", "pattern_genre"):
            value = self.options.get("theme") if key == "theme" else settings.get(key)
            if value:
                self.controls[key].selectItemWithTitle_(value.title())
        if "channel" in settings:
            self.controls["channel"].selectItemAtIndex_(settings["channel"])
        if "curve" in settings:
            self.controls["curve"].setDoubleValue_(settings["curve"])
        profiles = settings.get("profiles") or {DEFAULT_PROFILE: {"knobs": list(range(14, 22))}}
        names = [DEFAULT_PROFILE] + sorted(n for n in profiles if n != DEFAULT_PROFILE)
        popup = self.controls["profile"]
        if [str(t) for t in popup.itemTitles()] != names:
            popup.removeAllItems()
            popup.addItemsWithTitles_(names)
        if self.shown_profile not in profiles:
            self.shown_profile = DEFAULT_PROFILE
        popup.selectItemWithTitle_(self.shown_profile)
        editing = self.window.firstResponder()
        for field, cc in zip(self.knob_fields, profiles[self.shown_profile]["knobs"]):
            if not (isinstance(editing, AppKit.NSTextView) and editing.delegate() == field):  # not mid-typing
                field.setStringValue_(str(cc))
        self.controls["remove"].setEnabled_(self.shown_profile != DEFAULT_PROFILE)
        add = self.controls["add"]
        running = sorted({str(a.localizedName()) for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
                          if a.activationPolicy() == AppKit.NSApplicationActivationPolicyRegular
                          and a.localizedName() and str(a.localizedName()) not in profiles})
        if [str(t) for t in add.itemTitles()][1:] != running:
            add.removeAllItems()
            add.addItemsWithTitles_(["Add a mapping for..."] + running)

    # --- changes, to the bridge

    def request(self, *change):
        self.options.setdefault("requests", []).append(change)

    def toggled_(self, sender):
        self.app.set_toggle(str(sender.identifier()), bool(sender.state()))

    def chose_(self, sender):
        key = str(sender.identifier())
        if key == "theme":
            self.options["theme"] = str(sender.titleOfSelectedItem()).upper()
        elif key == "channel":
            self.request("channel", sender.indexOfSelectedItem())
        else:
            self.request(key, str(sender.titleOfSelectedItem()).upper())

    def slid_(self, sender):
        self.request("curve", round(sender.doubleValue(), 2))

    def choseProfile_(self, sender):
        self.shown_profile = str(sender.titleOfSelectedItem())
        self.fill()

    def typedCC_(self, sender):
        knobs = []
        for field in self.knob_fields:
            try:
                knobs.append(min(127, max(0, int(field.stringValue()))))
            except ValueError:
                knobs.append(None)
        self.request("knobs", self.shown_profile, knobs)

    def addProfile_(self, sender):
        name = str(sender.titleOfSelectedItem())
        if sender.indexOfSelectedItem() > 0:
            self.request("add_profile", name)
            self.shown_profile = name

    def removeProfile_(self, sender):
        if self.shown_profile != DEFAULT_PROFILE:
            self.request("remove_profile", self.shown_profile)
            self.shown_profile = DEFAULT_PROFILE
