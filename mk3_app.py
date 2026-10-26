#!/usr/bin/env python3
"""OG Kontrol: the Maschine MK3 bridge as a macOS menu bar app, by Omee Ganatra.

Runs the bridge (mk3_midi.run) in the background and shows in the menu bar whether the
MK3 and Ableton Live are connected. From the menu: pause/resume, install the Ableton Live
script (AbletonOSC with this project's fixes, bundled in the app), start at login, and the
log and settings. scripts/build_app.sh builds it into "OG Kontrol.app" and a .dmg.
"""
import fcntl
import logging.handlers
import os
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import AppKit
import rumps

import mk3_dashboard
import mk3_lightshow
import mk3_midi
import mk3_settings_window
import mk3_window

APP_NAME = "OG Kontrol"
VERSION = "1.1.1"
AUTHOR = "Omee Ganatra"
BUNDLE_ID = "com.omeeganatra.mk3controller"  # from when it was MK3 Controller: keeps its settings and permissions
SUPPORT = Path.home() / "Library" / "Application Support" / APP_NAME
OLD_SUPPORT = SUPPORT.with_name("MK3 Controller")  # moved to SUPPORT on first run
LOG_FILE = Path.home() / "Library" / "Logs" / f"{APP_NAME}.log"
LIVE_SCRIPTS = Path.home() / "Music" / "Ableton" / "User Library" / "Remote Scripts"
LOGIN_AGENT = Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"
FROZEN = getattr(sys, "frozen", False)  # running from the built .app
HERE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent
MENUBAR_ICON = HERE / "app" / "menubar.png"
APP_ICON = HERE / "app" / "icon.png"  # for the About box when running from source
LIVE_SCRIPT = HERE / ("AbletonOSC" if FROZEN else "build/AbletonOSC")  # scripts/build_app.sh puts it there
RESTART_AFTER = 3  # seconds before restarting the bridge if it ever stops with an error
WELCOMED = SUPPORT / "welcomed"  # the first-run welcome has been shown
LOG_LIMIT = 2_000_000  # bytes; then the log moves to "<name>.log.1" and starts again


class LogStream:
    """Stands in for stdout and stderr in the built app (there's no terminal): the bridge's
    messages, a line per note, go to a log that's kept to two files of LOG_LIMIT."""

    def __init__(self):
        self.handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=LOG_LIMIT, backupCount=1)
        self.handler.terminator = ""

    def write(self, text):
        self.handler.handle(logging.makeLogRecord({"msg": text}))  # under its lock: two threads print

    def flush(self):
        self.handler.flush()


def alert(title, message, **buttons):
    """rumps.alert, in front: a menu bar app isn't the active app when its menu is used."""
    AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    return rumps.alert(title, message, **buttons)


class MK3App(rumps.App):
    def __init__(self):
        super().__init__(APP_NAME, icon=str(MENUBAR_ICON), template=True, quit_button=None)
        self.status = {"mk3": False, "live": False, "mode": ""}
        self.mk3_item = rumps.MenuItem("MK3: starting...")
        self.live_item = rumps.MenuItem("Ableton Live: not connected")
        self.mode_item = rumps.MenuItem("")
        self.pause_item = rumps.MenuItem("Pause", callback=self.toggle_pause)
        self.login_item = rumps.MenuItem("Start at Login", callback=self.toggle_login)
        self.login_item.state = LOGIN_AGENT.exists()
        defaults = AppKit.NSUserDefaults.standardUserDefaults()
        defaults.registerDefaults_({"ShowScreens": True, "StartupSound": True, "IdleLightShow": True,
                                   "DanceToMusic": True, "HitRipples": True, "Theme": ""})
        self.show_options = {"sound": bool(defaults.boolForKey_("StartupSound")),
                             "idle_after": mk3_lightshow.IDLE_AFTER if defaults.boolForKey_("IdleLightShow") else None,
                             "music": bool(defaults.boolForKey_("DanceToMusic")),
                             "ripples": bool(defaults.boolForKey_("HitRipples")),
                             "theme": defaults.stringForKey_("Theme") or None}  # None: as last saved
        self.show_now = threading.Event()
        self.sound_item = rumps.MenuItem("Startup Sound", callback=self.toggle_sound)
        self.sound_item.state = self.show_options["sound"]
        self.idle_item = rumps.MenuItem("Light Show When Idle", callback=self.toggle_idle)
        self.idle_item.state = self.show_options["idle_after"] is not None
        self.music_item = rumps.MenuItem("Dance to Music", callback=self.toggle_music)
        self.music_item.state = self.show_options["music"]
        self.ripples_item = rumps.MenuItem("Hit Ripples", callback=self.toggle_ripples)
        self.ripples_item.state = self.show_options["ripples"]
        self.theme_menu = rumps.MenuItem("Theme")
        for name in mk3_dashboard.THEMES:
            self.theme_menu.add(rumps.MenuItem(name.title(), callback=lambda _, name=name: self.choose_theme(name)))
        self.theme_seen = None
        self.stop = threading.Event()
        self.window = mk3_window.ScreensWindow(APP_NAME, self.status, lambda: self.stop.is_set(), self.about)
        self.menu = [
            self.mk3_item, self.live_item, self.mode_item, None,
            rumps.MenuItem("Show Screens", callback=lambda _: self.window.show()),
            rumps.MenuItem("Settings...", callback=self.show_settings, key=","),
            rumps.MenuItem("Play Light Show", callback=lambda _: self.show_now.set()),
            self.pause_item, None,
            rumps.MenuItem("Install Ableton Live Script...", callback=self.install_live_script),
            self.login_item, self.sound_item, self.idle_item, self.music_item, self.ripples_item, self.theme_menu, None,
            rumps.MenuItem("Open Log", callback=lambda _: subprocess.run(["open", str(LOG_FILE)])),
            rumps.MenuItem("Open Settings Folder", callback=lambda _: subprocess.run(["open", str(SUPPORT)])),
            rumps.MenuItem(f"About {APP_NAME}", callback=self.about), None,
            rumps.MenuItem(f"Quit {APP_NAME}", callback=rumps.quit_application),
        ]
        self.settings = None  # the Settings window, made the first time it's opened
        self.thread = None
        self.start_bridge()
        rumps.events.before_quit.register(self.quitting)  # however it quits: menu, Cmd-Q, logout, shutdown
        rumps.Timer(self.refresh, 1).start()
        rumps.Timer(self.started, 0.5).start()

    # --- the bridge, on its own thread

    def start_bridge(self):
        self.stop = threading.Event()
        self.show_now.clear()  # it plays as the bridge starts anyway
        self.thread = threading.Thread(target=self._run_bridge, daemon=True)
        self.thread.start()

    def _run_bridge(self):
        while not self.stop.is_set():
            try:
                mk3_midi.run(stop=self.stop, status=self.status, mirror=self.window.mirror,
                             show_options=self.show_options, show_now=self.show_now)
            except Exception:  # keep the app alive; the log has the details
                traceback.print_exc()
                print(f"The bridge stopped with an error; restarting it in {RESTART_AFTER} s")
                self.stop.wait(RESTART_AFTER)

    def stop_bridge(self, *_):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=5)  # lets it switch the lights and screens off

    def started(self, timer):
        """Once the app is up: the window, if it was open last time (or this is the first
        time), then the welcome, the first time."""
        timer.stop()
        if AppKit.NSUserDefaults.standardUserDefaults().boolForKey_("ShowScreens"):
            self.window.show()
        if not WELCOMED.exists():
            self.welcome()

    def quitting(self):
        AppKit.NSUserDefaults.standardUserDefaults().setBool_forKey_(self.window.visible, "ShowScreens")
        self.stop_bridge()

    def refresh(self, _):
        s, paused = self.status, self.stop.is_set()
        if paused:
            self.mk3_item.title = "MK3: paused"
        elif s.get("mk3"):
            self.mk3_item.title = "MK3: connected"
        else:
            self.mk3_item.title = "MK3: waiting (plug it in; quit Native Instruments software)"
        self.live_item.title = f"Ableton Live: {'connected' if s.get('live') else 'not connected'}"
        self.mode_item.title = s.get("mode", "").capitalize()
        self.mode_item.hidden = not (s.get("mk3") and s.get("mode") and not paused)
        self.title = None if s.get("mk3") or paused else "!"
        front = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if front and front.localizedName() and str(front.localizedName()) != APP_NAME:
            self.show_options["front_app"] = str(front.localizedName())  # its own knob mapping, if it has one
        theme = self.show_options.get("theme")
        if theme != self.theme_seen and theme in mk3_dashboard.THEMES:  # chosen here, or with Settings on the MK3
            self.theme_seen = theme
            AppKit.NSUserDefaults.standardUserDefaults().setObject_forKey_(theme, "Theme")
            for name in mk3_dashboard.THEMES:
                self.theme_menu[name.title()].state = name == theme

    # --- menu

    def toggle_sound(self, item):
        item.state = self.show_options["sound"] = not self.show_options["sound"]
        AppKit.NSUserDefaults.standardUserDefaults().setBool_forKey_(bool(item.state), "StartupSound")

    def toggle_idle(self, item):
        on = self.show_options["idle_after"] is None
        self.show_options["idle_after"] = mk3_lightshow.IDLE_AFTER if on else None
        item.state = on
        AppKit.NSUserDefaults.standardUserDefaults().setBool_forKey_(on, "IdleLightShow")

    def toggle_music(self, item):
        item.state = self.show_options["music"] = not self.show_options["music"]
        AppKit.NSUserDefaults.standardUserDefaults().setBool_forKey_(bool(item.state), "DanceToMusic")

    def toggle_ripples(self, item):
        item.state = self.show_options["ripples"] = not self.show_options["ripples"]
        AppKit.NSUserDefaults.standardUserDefaults().setBool_forKey_(bool(item.state), "HitRipples")

    def show_settings(self, _=None):
        if self.settings is None:
            self.settings = mk3_settings_window.SettingsController.alloc().initWithApp_options_status_(
                self, self.show_options, self.status)
        self.settings.show()

    def toggle_state(self, key):
        """A Settings window checkbox's state: sound, idle, music or ripples."""
        return self.show_options["idle_after"] is not None if key == "idle" else bool(self.show_options[key])

    def set_toggle(self, key, on):
        if self.toggle_state(key) != on:
            items = {"sound": self.sound_item, "idle": self.idle_item, "music": self.music_item,
                     "ripples": self.ripples_item}
            {"sound": self.toggle_sound, "idle": self.toggle_idle, "music": self.toggle_music,
             "ripples": self.toggle_ripples}[key](items[key])

    def choose_theme(self, name):
        self.show_options["theme"] = name

    def toggle_pause(self, item):
        if self.stop.is_set():
            self.start_bridge()
            item.title = "Pause"
        else:
            self.stop_bridge()
            item.title = "Resume"
        self.refresh(None)

    def welcome(self):
        WELCOMED.touch()
        if alert(f"Welcome to {APP_NAME}",
                 "It runs in the menu bar (the pad grid icon): plug in the Maschine MK3 and play. It shows up "
                 "in any music app as the MIDI device \"OG Kontrol\".\n\n"
                 "To control Ableton Live too (clips, devices, mixer, step sequencer), install its Live script "
                 "once. This copies AbletonOSC into Ableton's User Library.",
                 ok="Install Live Script", cancel="Later") == 1:
            self.install_live_script(None, ask=False)

    def install_live_script(self, _, ask=True):
        target = LIVE_SCRIPTS / "AbletonOSC"
        if not LIVE_SCRIPT.exists():
            alert("The Ableton Live script isn't bundled", "Build the app with scripts/build_app.sh.")
            return
        if ask and alert("Install the Ableton Live script?",
                       f"This copies AbletonOSC (with {APP_NAME}'s fixes) into Ableton's User Library:\n{target}\n\n"
                       "Files of an existing copy there are replaced.", ok="Install", cancel="Cancel") != 1:
            return
        shutil.copytree(LIVE_SCRIPT, target, dirs_exist_ok=True)
        alert("Installed",
                    "In Ableton Live, open Preferences → Link, Tempo & MIDI and set a Control Surface to "
                    "AbletonOSC, with Input and Output None. If it was already set, choose None and then "
                    "AbletonOSC again to load the new copy.\n\nAlso turn on Track for the OG Kontrol input.")

    def toggle_login(self, item):
        if LOGIN_AGENT.exists():
            LOGIN_AGENT.unlink()
        elif not FROZEN:
            alert("Start at Login works from the built app", "Build it with scripts/build_app.sh.")
        else:
            app_bundle = Path(sys.executable).resolve().parents[2]  # .../OG Kontrol.app
            LOGIN_AGENT.parent.mkdir(parents=True, exist_ok=True)
            LOGIN_AGENT.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>{BUNDLE_ID}</string>
    <key>ProgramArguments</key>
    <array><string>/usr/bin/open</string><string>-a</string><string>{app_bundle}</string></array>
    <key>RunAtLoad</key><true/>
</dict>
</plist>
""")
        item.state = LOGIN_AGENT.exists()

    def about(self, _=None):
        credits = AppKit.NSAttributedString.alloc().initWithString_attributes_(
            "Turns the Native Instruments Maschine MK3 into a MIDI controller and a full Ableton Live "
            "controller, talking to the hardware directly.\n\nWith thanks to cabl, maschine3-hal, pymikro "
            "and AbletonOSC.",
            {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(11),
             AppKit.NSForegroundColorAttributeName: AppKit.NSColor.secondaryLabelColor()})
        options = {AppKit.NSAboutPanelOptionApplicationName: APP_NAME,
                   AppKit.NSAboutPanelOptionApplicationVersion: VERSION,
                   AppKit.NSAboutPanelOptionVersion: "",
                   AppKit.NSAboutPanelOptionCredits: credits,
                   "Copyright": f"Made by {AUTHOR}"}
        if not FROZEN and APP_ICON.exists():
            options[AppKit.NSAboutPanelOptionApplicationIcon] = AppKit.NSImage.alloc().initWithContentsOfFile_(str(APP_ICON))
        app = AppKit.NSApplication.sharedApplication()
        app.activateIgnoringOtherApps_(True)
        app.orderFrontStandardAboutPanelWithOptions_(options)


def main():
    if OLD_SUPPORT.exists() and not SUPPORT.exists():
        OLD_SUPPORT.rename(SUPPORT)  # settings saved as MK3 Controller
    SUPPORT.mkdir(parents=True, exist_ok=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock = open(SUPPORT / "app.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # one copy at a time: there's only one MK3
    except OSError:
        alert(f"{APP_NAME} is already running", "Look for it in the menu bar.")
        return
    if FROZEN:
        sys.stdout = sys.stderr = LogStream()
    mk3_midi.SETTINGS_FILE = SUPPORT / "settings.json"
    print(f"--- {APP_NAME} {VERSION} starting (pid {os.getpid()})")
    MK3App().run()


if __name__ == "__main__":
    main()
