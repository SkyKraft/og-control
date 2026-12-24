#!/usr/bin/env python3
"""OG Control on Windows: the Maschine MK3 bridge as a system tray app, by Omee Ganatra.

mk3_app.py's counterpart: runs the bridge (mk3_midi.run) in the background and shows in the
tray whether the MK3 and Ableton Live are connected. scripts/build_windows.ps1 builds it.

The tray runs on its own thread and Tk on the main one, so the tray's menu hands what it's
asked to do to the main thread (`later`).
"""
import json
import os
import queue
import shutil
import sys
import threading
import traceback
from pathlib import Path
from tkinter import messagebox
import tkinter as tk

import pystray
from PIL import Image

import mk3_dashboard
import mk3_lightshow
import mk3_midi
import mk3_win32
import mk3_window_tk
from mk3_platform import APP_NAME, LIVE_SCRIPTS, LOG_FILE, SUPPORT, VERSION, LogStream, adopt_old_data

AUTHOR = "Omee Ganatra"
FROZEN = getattr(sys, "frozen", False)  # running from the built app
HERE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent
ICON = HERE / "app" / "icon.ico"
LIVE_SCRIPT = HERE / ("AbletonOSC" if FROZEN else "build/AbletonOSC")  # scripts/build_windows.ps1 puts it there
PREFS = SUPPORT / "prefs.json"
WELCOMED = SUPPORT / "welcomed"  # the first-run welcome has been shown
RESTART_AFTER = 3  # seconds before restarting the bridge if it ever stops with an error
DEFAULTS = {"ShowScreens": True, "StartupSound": True, "IdleLightShow": True, "DanceToMusic": True,
            "HitRipples": True, "Theme": ""}
LOOPMIDI_URL = "https://www.tobias-erichsen.de/software/loopmidi.html"


class App:
    def __init__(self):
        self.prefs = dict(DEFAULTS)
        try:
            self.prefs.update(json.loads(PREFS.read_text()))
        except (OSError, ValueError):
            pass
        self.status = {"mk3": False, "live": False, "mode": ""}
        self.show_options = {"sound": self.prefs["StartupSound"],
                             "idle_after": mk3_lightshow.IDLE_AFTER if self.prefs["IdleLightShow"] else None,
                             "music": self.prefs["DanceToMusic"], "ripples": self.prefs["HitRipples"],
                             "theme": self.prefs["Theme"] or None}  # None: as last saved
        self.show_now = threading.Event()
        self.stop = threading.Event()
        self.thread = None
        self.asked = queue.Queue()  # what the tray's menu wants done on the main thread
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_NAME)
        self.window = mk3_window_tk.ScreensWindow(self.root, APP_NAME, self.status, lambda: self.stop.is_set())
        self.settings = None  # the Settings window, made the first time it's opened
        self.icon = pystray.Icon(APP_NAME, Image.open(ICON), APP_NAME, self._menu())
        self.menu_shown = None
        self.ticks = 0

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

    def stop_bridge(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=5)  # lets it switch the lights and screens off

    # --- the tray

    def _menu(self):
        item, separator = pystray.MenuItem, pystray.Menu.SEPARATOR
        later = lambda action: lambda *_: self.asked.put(action)
        toggle = lambda text, key: item(text, later(lambda: self.set_toggle(key, not self.toggle_state(key))),
                                        checked=lambda _: self.toggle_state(key))
        themes = [item(name.title(), later(lambda name=name: self.choose_theme(name)),
                       checked=lambda _, name=name: self.show_options.get("theme") == name, radio=True)
                  for name in mk3_dashboard.THEMES]
        return pystray.Menu(
            item(lambda _: self.mk3_text(), None, enabled=False),
            item(lambda _: f"Ableton Live: {'connected' if self.status.get('live') else 'not connected'}", None, enabled=False),
            item(lambda _: self.status.get("mode", "").capitalize(), None, enabled=False,
                 visible=lambda _: bool(self.status.get("mk3") and self.status.get("mode") and not self.stop.is_set())),
            separator,
            item("Show Screens", later(self.window.show), default=True),
            item("Settings...", later(self.show_settings)),
            item("Play Light Show", lambda *_: self.show_now.set()),
            item(lambda _: "Resume" if self.stop.is_set() else "Pause", later(self.toggle_pause)),
            separator,
            item("Install Ableton Live Script...", later(self.install_live_script)),
            item("Start at Login", later(self.toggle_login), checked=lambda _: mk3_win32.starts_at_login()),
            toggle("Startup Sound", "sound"), toggle("Light Show When Idle", "idle"),
            toggle("Dance to Music", "music"), toggle("Hit Ripples", "ripples"),
            item("Theme", pystray.Menu(*themes)),
            separator,
            item("Open Log", lambda *_: os.startfile(LOG_FILE)),
            item("Open Settings Folder", lambda *_: os.startfile(SUPPORT)),
            item(f"About {APP_NAME}", later(self.about)),
            separator,
            item(f"Quit {APP_NAME}", later(self.quit)),
        )

    def mk3_text(self):
        if self.stop.is_set():
            return "MK3: paused"
        return "MK3: connected" if self.status.get("mk3") else "MK3: waiting (plug it in; quit Native Instruments software)"

    def _poll(self):
        """On the main thread, ten times a second: what the tray asked for, and every second
        (self.ticks) the state it shows."""
        self.root.after(100, self._poll)
        while not self.asked.empty():
            self.asked.get()()
        self.ticks = (self.ticks + 1) % 10
        if self.ticks:
            return
        front = mk3_win32.front_app()
        if front and front != APP_NAME:
            self.show_options["front_app"] = front  # its own knob mapping, if it has one
        theme = self.show_options.get("theme")
        if theme != self.prefs["Theme"] and theme in mk3_dashboard.THEMES:  # chosen here, or with Settings on the MK3
            self.remember("Theme", theme)
        shown = (self.status.get("mk3"), self.status.get("live"), self.status.get("mode"), self.stop.is_set(), theme)
        if shown != self.menu_shown:
            self.menu_shown = shown
            self.icon.title = f"{APP_NAME}: {self.mk3_text()}"[:127]
            self.icon.update_menu()

    def remember(self, key, value):
        self.prefs[key] = value
        PREFS.write_text(json.dumps(self.prefs, indent=2))

    # --- menu

    def toggle_state(self, key):
        """A toggle's state: sound, idle, music or ripples."""
        return self.show_options["idle_after"] is not None if key == "idle" else bool(self.show_options[key])

    def set_toggle(self, key, on):
        if key == "idle":
            self.show_options["idle_after"] = mk3_lightshow.IDLE_AFTER if on else None
        else:
            self.show_options[key] = on
        self.remember({"sound": "StartupSound", "idle": "IdleLightShow", "music": "DanceToMusic",
                       "ripples": "HitRipples"}[key], on)
        self.icon.update_menu()

    def choose_theme(self, name):
        self.show_options["theme"] = name

    def show_settings(self):
        if self.settings is None:
            self.settings = mk3_window_tk.SettingsWindow(self.root, self, self.show_options, self.status,
                                                         mk3_win32.running_apps)
        self.settings.show()

    def toggle_pause(self):
        if self.stop.is_set():
            self.start_bridge()
        else:
            self.stop_bridge()
        self.icon.update_menu()

    def welcome(self):
        WELCOMED.touch()
        messagebox.showinfo(f"Welcome to {APP_NAME}",
                            "It runs in the system tray (the pad grid icon; it may be under the ^ arrow).\n\n"
                            "Windows can't make MIDI ports by itself, so for music apps to see the MK3, install "
                            f"loopMIDI ({LOOPMIDI_URL}) and make two ports in it, named exactly:\n\n"
                            f"    {mk3_midi.PORT_NAME}\n    {mk3_midi.RETURN_PORT_NAME}\n\n"
                            "The built-in kit, the light shows and the app's window work without them. To show "
                            "anything on the MK3's own screens, give them the WinUSB driver: see the README.")
        if messagebox.askyesno(APP_NAME, "Install the Ableton Live script now? It copies AbletonOSC into Ableton's "
                                         "User Library, to control Live too (clips, devices, mixer, step sequencer)."):
            self.install_live_script(ask=False)

    def install_live_script(self, ask=True):
        target = LIVE_SCRIPTS / "AbletonOSC"
        if not LIVE_SCRIPT.exists():
            messagebox.showerror("The Ableton Live script isn't bundled", "Build the app with scripts/build_windows.ps1.")
            return
        if ask and not messagebox.askokcancel("Install the Ableton Live script?",
                                              f"This copies AbletonOSC (with {APP_NAME}'s fixes) into Ableton's User "
                                              f"Library:\n{target}\n\nFiles of an existing copy there are replaced."):
            return
        shutil.copytree(LIVE_SCRIPT, target, dirs_exist_ok=True)
        messagebox.showinfo("Installed",
                            "In Ableton Live, open Preferences → Link, Tempo & MIDI and set a Control Surface to "
                            "AbletonOSC, with Input and Output None. If it was already set, choose None and then "
                            f"AbletonOSC again to load the new copy.\n\nAlso turn on Track for the {mk3_midi.PORT_NAME} "
                            f"input, and for the {mk3_midi.RETURN_PORT_NAME} output if tracks should light the pads.")

    def toggle_login(self):
        if not FROZEN:
            messagebox.showinfo("Start at Login works from the built app", "Build it with scripts/build_windows.ps1.")
            return
        mk3_win32.set_start_at_login(not mk3_win32.starts_at_login())
        self.icon.update_menu()

    def about(self):
        messagebox.showinfo(f"About {APP_NAME}",
                            f"{APP_NAME} {VERSION}\nMade by {AUTHOR}\n\n"
                            "Turns the Native Instruments Maschine MK3 into a MIDI controller and a full Ableton "
                            "Live controller, talking to the hardware directly.\n\nWith thanks to cabl, "
                            "maschine3-hal, pymikro and AbletonOSC.")

    def quit(self):
        self.remember("ShowScreens", self.window.visible)
        self.stop_bridge()
        self.icon.stop()
        self.root.destroy()

    def started(self):
        """Once the app is up: the window, if it was open last time (or this is the first
        time), then the welcome, the first time."""
        if self.prefs["ShowScreens"]:
            self.window.show()
        if not WELCOMED.exists():
            self.welcome()

    def run(self):
        self.start_bridge()
        self.icon.run_detached()
        self._poll()
        self.root.after(500, self.started)
        self.root.mainloop()


def main():
    adopt_old_data()
    SUPPORT.mkdir(parents=True, exist_ok=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    if FROZEN:
        sys.stdout = sys.stderr = LogStream()
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp, not stretched, on a scaled display
    if not mk3_win32.first_copy():  # one copy at a time: there's only one MK3
        tk.Tk().withdraw()
        messagebox.showinfo(f"{APP_NAME} is already running", "Look for it in the system tray.")
        return
    mk3_midi.SETTINGS_FILE = SUPPORT / "settings.json"
    print(f"--- {APP_NAME} {VERSION} starting (pid {os.getpid()})")
    if FROZEN:
        mk3_win32.update_start_at_login()
    App().run()


if __name__ == "__main__":
    main()
