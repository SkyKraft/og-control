"""The Windows app's windows, in Tk: the MK3's two screens, live (mk3_window.py on the Mac),
and Settings (mk3_settings_window.py). Both run on the main thread; the dashboard hands
frames over on its own thread and a timer puts the newest ones on screen.
"""
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

import mk3_dashboard
import mk3_kit
import mk3_patterns
from mk3_settings_window_data import DEFAULT_PROFILE, TOGGLES

FPS = 30
SCREEN_W, SCREEN_H = 480, 272  # pixels: one MK3 screen at 100%
MARGIN, GAP, STATUS_H = 24, 20, 44
WIDTH = 2 * SCREEN_W + GAP + 2 * MARGIN  # the content at 100%; it scales with the window
HEIGHT = MARGIN + SCREEN_H + STATUS_H
BACKGROUND, TEXT, WHITE = "#131317", "#9e9ead", "#ebebeb"
GREEN, AMBER, GREY = "#4dd973", "#ffb333", "#6b6b78"
FONT = "Segoe UI"


class ScreensWindow:
    def __init__(self, root, title, status, paused):
        """`status` is the bridge's status dict and `paused` says whether it's paused."""
        self.root, self.status, self.paused = root, status, paused
        self.lock = threading.Lock()
        self.frames = [None, None]  # the newest frames from the dashboard, not yet shown
        self.images = [None, None]  # the newest as PIL images, to scale again if the window changes
        self.photos = [None, None]  # as shown: Tk draws nothing unless these are kept
        self.shown = None           # what's drawn apart from the screens
        self.window = tk.Toplevel(root, background=BACKGROUND)
        self.window.title(title)
        self.window.minsize(WIDTH // 2, HEIGHT // 2)
        self.window.geometry(f"{WIDTH}x{HEIGHT}")
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)  # the app stays in the tray
        self.canvas = tk.Canvas(self.window, background=BACKGROUND, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.window.withdraw()
        self._tick()

    @property
    def visible(self):
        return self.window.state() != "withdrawn"

    def mirror(self, screen, image):
        """A frame the dashboard drew, from its thread."""
        with self.lock:
            self.frames[screen] = image

    def show(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.draw()

    def state(self):
        """What's to be drawn around the screens: (message, status line, mode)."""
        s, paused = self.status, self.paused()
        if paused:
            message = ("Paused", "Resume from OG Kontrol in the system tray.")
        elif not s.get("mk3"):
            message = ("Waiting for the Maschine MK3", "Plug it in, and quit Maschine and other Native Instruments software.")
        else:
            message = None
        port = s.get("midi")
        status = [(GREEN, "MK3 connected") if s.get("mk3") else (GREY if paused else AMBER, "MK3 not connected"),
                  (GREEN, "Ableton Live connected") if s.get("live") else (GREY, "Ableton Live not connected")]
        if s.get("mk3") and port and port.port is None:
            status.append((AMBER, 'No "OG Kontrol" MIDI port: make it in loopMIDI'))
        if s.get("mk3") and s.get("screens") is False:
            status.append((AMBER, "MK3 screens need WinUSB (see the README)"))
        mode = s.get("mode", "").capitalize() if s.get("mk3") and not paused else ""
        return message, status, mode

    def _tick(self):
        self.root.after(1000 // FPS, self._tick)
        if not self.visible:
            return
        with self.lock:
            frames, self.frames = self.frames, [None, None]
        changed = False
        for screen, image in enumerate(frames):
            if image is not None:
                self.images[screen] = image
                changed = True
        if changed or self.state() != self.shown:
            self.draw()

    def draw(self):
        canvas, self.shown = self.canvas, self.state()
        message, status, mode = self.shown
        w, h = max(canvas.winfo_width(), 2), max(canvas.winfo_height(), 2)
        scale = min(w / WIDTH, h / HEIGHT)
        left, top = (w - WIDTH * scale) / 2, (h - HEIGHT * scale) / 2
        at = lambda x, y: (left + x * scale, top + y * scale)
        font = lambda size, weight="normal": (FONT, -max(8, round(size * scale)), weight)
        canvas.delete("all")
        size = (max(1, round(SCREEN_W * scale)), max(1, round(SCREEN_H * scale)))
        for screen in (0, 1):
            x = MARGIN + screen * (SCREEN_W + GAP)
            canvas.create_rectangle(*at(x - 6, MARGIN - 6), *at(x + SCREEN_W + 6, MARGIN + SCREEN_H + 6),
                                    fill="#000000", outline="#2b2b30")
            image = self.images[screen]
            if image is not None:
                image = image.convert("RGB").resize(size, Image.BILINEAR)
                if message:
                    image = Image.blend(Image.new("RGB", size), image, 0.22)
                self.photos[screen] = ImageTk.PhotoImage(image, master=self.window)
                canvas.create_image(*at(x, MARGIN), image=self.photos[screen], anchor="nw")
        if message:
            middle = MARGIN + SCREEN_H / 2
            canvas.create_text(*at(WIDTH / 2, middle - 16), text=message[0], fill=WHITE, font=font(24, "bold"))
            canvas.create_text(*at(WIDTH / 2, middle + 18), text=message[1], fill=TEXT, font=font(13))
        y, x = MARGIN + SCREEN_H + STATUS_H / 2 + 2, MARGIN
        for dot, text in status:
            canvas.create_oval(*at(x, y - 4), *at(x + 8, y + 4), fill=dot, outline="")
            item = canvas.create_text(*at(x + 14, y), text=text, fill=TEXT, font=font(12), anchor="w")
            box = canvas.bbox(item)
            x = (box[2] - left) / scale + 24
        canvas.create_text(*at(WIDTH - MARGIN, y), text=mode, fill=TEXT, font=font(12), anchor="e")


class SettingsWindow:
    """The light shows, the look, the kit, MIDI and the knobs' CCs per app. Changes go to the
    bridge as requests (show_options["requests"]), and it shows what the bridge reports back
    (status["settings"]), a second at a time. `app` is the app, for the toggles it keeps."""

    def __init__(self, root, app, options, status, running_apps):
        self.root, self.app, self.options, self.status, self.running_apps = root, app, options, status, running_apps
        self.shown_profile = DEFAULT_PROFILE
        self.window = tk.Toplevel(root, padx=20, pady=14)
        self.window.title("OG Kontrol Settings")
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)
        self.vars, self.controls, self.knob_vars = {}, {}, []
        self.row = 0
        self._build()
        self._refresh()

    def show(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.fill()

    # --- building

    def _section(self, title):
        ttk.Label(self.window, text=title, font=(FONT, 10, "bold")).grid(row=self.row, column=0, columnspan=2, sticky="w", pady=(10, 4))
        self.row += 1

    def _row(self, text, control):
        ttk.Label(self.window, text=text).grid(row=self.row, column=0, sticky="w", padx=(14, 12), pady=2)
        control.grid(row=self.row, column=1, sticky="w", pady=2)
        self.row += 1

    def _choice(self, key, text, choices, chosen, width=26):
        self.vars[key] = tk.StringVar(self.window)
        box = ttk.Combobox(self.window, textvariable=self.vars[key], values=choices, state="readonly", width=width)
        box.bind("<<ComboboxSelected>>", lambda _: chosen())
        self.controls[key] = box
        self._row(text, box)

    def _build(self):
        self._section("Light shows")
        for key, text in TOGGLES:
            self.vars[key] = tk.BooleanVar(self.window)
            box = ttk.Checkbutton(self.window, text=text.replace("the Mac", "this PC"), variable=self.vars[key],
                                  command=lambda key=key: self.app.set_toggle(key, self.vars[key].get()))
            box.grid(row=self.row, column=0, columnspan=2, sticky="w", padx=(14, 0), pady=1)
            self.row += 1
        self._section("Look and sound")
        self._choice("theme", "Screen theme", [t.title() for t in mk3_dashboard.THEMES],
                     lambda: self.options.update(theme=self.vars["theme"].get().upper()))
        self._choice("kit_style", "Built-in kit", [k.title() for k in mk3_kit.KITS],
                     lambda: self.request("kit_style", self.vars["kit_style"].get().upper()))
        self._choice("pattern_genre", "Beat genre", [g.title() for g in mk3_patterns.GENRES],
                     lambda: self.request("pattern_genre", self.vars["pattern_genre"].get().upper()))
        self._section("MIDI")
        self._choice("channel", "Channel", [str(n) for n in range(1, 17)],
                     lambda: self.request("channel", int(self.vars["channel"].get()) - 1), width=6)
        self.vars["curve"] = tk.DoubleVar(self.window, 0.5)
        curve = ttk.Scale(self.window, from_=0.2, to=1.0, variable=self.vars["curve"], length=190)
        curve.bind("<ButtonRelease-1>", lambda _: self.request("curve", round(self.vars["curve"].get(), 2)))
        self._row("Velocity (soft to linear)", curve)
        self._section("Knob mapping")
        ttk.Label(self.window, text="Touch a knob on the MK3 and turn the encoder to change its CC there too.",
                  foreground="#666666").grid(row=self.row, column=0, columnspan=2, sticky="w", padx=(14, 0))
        self.row += 1
        self._choice("profile", "For", [DEFAULT_PROFILE], self._chose_profile)
        for start in (0, 4):
            fields = ttk.Frame(self.window)
            for _ in range(4):
                value = tk.StringVar(self.window)
                field = ttk.Entry(fields, textvariable=value, width=5, justify="center")
                field.bind("<Return>", self._typed_cc)
                field.bind("<FocusOut>", self._typed_cc)
                field.pack(side="left", padx=(0, 8))
                self.knob_vars.append(value)
            self._row(f"Knobs {start + 1}-{start + 4}", fields)
        self._choice("add", "Another app", [], self._add_profile)
        self.controls["remove"] = ttk.Button(self.window, text="Remove this app's mapping", command=self._remove_profile)
        self._row("", self.controls["remove"])

    # --- what the bridge reports

    def _refresh(self):
        self.root.after(1000, self._refresh)
        if self.window.state() != "withdrawn":
            self.fill()

    def fill(self):
        settings = self.status.get("settings") or {}
        for key, _ in TOGGLES:
            self.vars[key].set(self.app.toggle_state(key))
        for key in ("theme", "kit_style", "pattern_genre"):
            value = self.options.get("theme") if key == "theme" else settings.get(key)
            if value:
                self.vars[key].set(value.title())
        if "channel" in settings:
            self.vars["channel"].set(str(settings["channel"] + 1))
        if "curve" in settings:
            self.vars["curve"].set(settings["curve"])
        profiles = settings.get("profiles") or {DEFAULT_PROFILE: {"knobs": list(range(14, 22))}}
        self.controls["profile"]["values"] = [DEFAULT_PROFILE] + sorted(n for n in profiles if n != DEFAULT_PROFILE)
        if self.shown_profile not in profiles:
            self.shown_profile = DEFAULT_PROFILE
        self.vars["profile"].set(self.shown_profile)
        focus = self.window.focus_get()
        typing = isinstance(focus, ttk.Entry)
        if not typing:  # not mid-typing
            for value, cc in zip(self.knob_vars, profiles[self.shown_profile]["knobs"]):
                value.set(str(cc))
        self.controls["remove"].state(["!disabled" if self.shown_profile != DEFAULT_PROFILE else "disabled"])
        self.controls["add"]["values"] = sorted(self.running_apps() - set(profiles))

    # --- changes, to the bridge

    def request(self, *change):
        self.options.setdefault("requests", []).append(change)

    def _chose_profile(self):
        self.shown_profile = self.vars["profile"].get()
        self.window.focus_set()  # out of a knob's field, so they fill
        self.fill()

    def _typed_cc(self, _):
        knobs = []
        for value in self.knob_vars:
            try:
                knobs.append(min(127, max(0, int(value.get()))))
            except ValueError:
                knobs.append(None)
        self.request("knobs", self.shown_profile, knobs)

    def _add_profile(self):
        name = self.vars["add"].get()
        self.vars["add"].set("")
        if name:
            self.request("add_profile", name)
            self.shown_profile = name

    def _remove_profile(self):
        if self.shown_profile != DEFAULT_PROFILE:
            self.request("remove_profile", self.shown_profile)
            self.shown_profile = DEFAULT_PROFILE
