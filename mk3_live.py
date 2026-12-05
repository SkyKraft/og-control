"""The MK3 as a control surface for Ableton Live, through AbletonOSC.

AbletonOSC (https://github.com/ideoforms/AbletonOSC) is a control-surface script running
inside Live: it listens for OSC on UDP 11000 and replies to 11001. `Live` keeps a mirror of
the parts of the set the MK3 needs (transport, tracks, the clip grid, the selected device)
and sends commands; `LiveSurface` maps the MK3's controls onto it:

    Scene              pads become a 4x4 clip launcher (playing clips pulse on the beat;
                       Shift + pad stops that track); arrows page tracks, Shift + arrows
                       page scenes, the encoder scrolls scenes
    Group A-H          select tracks (lit in track colours; the selected track is armed so
                       the pads play it). Hold Mute or Solo + group: mute/solo that track
    Plug-in            knobs control the selected device (press again: next device,
                       Shift: previous); display buttons 1-8 pick the page of 8 parameters
    Mixer              knobs control track volumes (display button 2: pans)
    Channel            knobs send plain MIDI CCs again
    Play / Stop / Rec  transport (Shift + Stop: stop all clips); Restart: back to the start
    Tap                tap tempo; Shift + Tap: metronome
    Shift + Rec        capture MIDI (what you just played, into a clip)
    Erase / Duplicate  hold + pad: delete a clip / copy it into the next empty slot below
                       (Scene); Erase + pad clears a step (Step). Shift + Erase: undo,
                       Shift + Duplicate: redo
    Variation          (Step) a fresh rhythm for the step note on this page; Shift: clear it
    Step               step sequencer: the pads are 16 steps (16th notes) of a clip on the
                       selected MIDI track (the playing one, else the selected scene's slot;
                       an empty slot gets a new 1-bar clip). Hit a pad to add the last
                       played note there (harder = louder), hit it again to remove it.
                       Encoder: which note (Shift: octaves); arrows: which bar; Follow:
                       the pads follow the playhead
    Tempo / Swing / Volume + encoder   tempo, groove amount, selected track volume

Setup: copy AbletonOSC to ~/Music/Ableton/User Library/Remote Scripts/AbletonOSC, restart
Live and choose "AbletonOSC" as a Control Surface in Preferences > Link, Tempo & MIDI.
Values are only ever replaced whole, so the OSC thread can update them while the MIDI and
screen threads read them.
"""
import math
import random
import threading
import time
from dataclasses import dataclass, field

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

import mk3
from mk3_screens import COLOR_RGB

HOST = "127.0.0.1"
SEND_PORT, RECEIVE_PORT = 11000, 11001
PING_EVERY = 1.0      # seconds between checks that Live is still there
GONE_AFTER = 3.5      # no reply for this long: Live (or AbletonOSC) has gone
RESCAN_EVERY = 2.0    # re-read the clip grid this often (clip slots have no listeners)
MAX_TRACKS = 32       # tracks mirrored (each costs a few listeners)
PAGE = 8              # device parameters per knob page
TRACK_LISTENS = {     # AbletonOSC track property -> Track attribute
    "name": "name", "color": "color", "mute": "mute", "solo": "solo", "arm": "arm",
    "volume": "volume", "panning": "panning", "output_meter_level": "meter",
    "playing_slot_index": "playing_slot", "fired_slot_index": "fired_slot",
}
SONG_LISTENS = {"tempo": "tempo", "is_playing": "playing", "session_record": "recording",
                "metronome": "metronome", "groove_amount": "groove"}


@dataclass
class Track:
    name: str = ""
    color: int = 0x808080
    mute: bool = False
    solo: bool = False
    arm: bool = False
    volume: float = 0.85     # 0-1; 0.85 is 0 dB
    panning: float = 0.0     # -1 to 1
    meter: float = 0.0
    playing_slot: int = -1   # scene index of the playing clip, or negative
    fired_slot: int = -1     # scene index of a clip about to start, or negative
    midi: bool = False       # has a MIDI input (an instrument track)
    clip_names: tuple = ()   # per scene; None for an empty slot
    clip_colors: tuple = ()


@dataclass
class Param:
    name: str
    value: float
    min: float
    max: float
    quantized: bool
    text: str = ""


def rgb(color):
    """Live's 0xRRGGBB integer as an (r, g, b) tuple."""
    color = int(color or 0)
    return color >> 16 & 255, color >> 8 & 255, color & 255


def nearest_led_color(color):
    """The MK3 LED colour closest to one of Live's track or clip colours."""
    r, g, b = rgb(color)
    return min(COLOR_RGB, key=lambda name: sum((x - y) ** 2 for x, y in zip(COLOR_RGB[name], (r, g, b))))


class Live:
    def __init__(self, send_port=SEND_PORT, receive_port=RECEIVE_PORT):
        self.client = SimpleUDPClient(HOST, send_port)
        self.client._sock.bind((HOST, 0))  # else its first send binds it to every network interface
        self.lock = threading.Lock()   # guards `changes`
        self.changes = set()
        self.connected = False
        self.last_reply = self.last_ping = self.last_scan = 0.0
        self.needs_subscribe = True
        self.tempo, self.playing, self.recording, self.metronome, self.groove = 120.0, False, False, False, 0.0
        self.beat, self.beat_at = 0, 0.0
        self.tracks = []
        self.num_scenes = 0
        self.selected_track = 0
        self.selection_known = False   # until Live first tells us, so the first report counts as a change
        self.selected_scene = 0
        self.clip_key = None           # (track, scene) of the clip the step sequencer follows
        self.clip_notes = []           # its notes: (pitch, start beat, length, velocity)
        self.clip_length = 4.0         # in beats
        self.clip_position = None      # play position in beats, while it plays
        self.clip_audio = None         # whether it's an audio clip (None: not known yet)
        self.clip_file = None          # an audio clip's file
        self.drum_names = {}           # note -> pad name in the selected track's Drum Rack
        self.device = None             # (track, device index) of the selected device
        self.device_names = []         # devices on the selected track
        self.params = []
        self.page = 0
        self.listening = set()         # (track, device, param) value listeners
        self._param_lists = {}
        self.error = ""
        dispatcher = Dispatcher()
        dispatcher.set_default_handler(self._receive)
        self.server = BlockingOSCUDPServer((HOST, receive_port), dispatcher)  # OSError if the port is taken
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    # --- main thread

    def poll(self):
        """Call from the main loop: pings Live, resubscribes after a (re)connect and
        returns the set of things that changed since the last call."""
        now = time.monotonic()
        if now - self.last_ping > PING_EVERY:
            self.last_ping = now
            self.send("/live/song/get/num_tracks")
            self.send("/live/song/get/num_scenes")
            if self.connected and self.device_names:
                # There's no listener for this. Asking on a track without devices makes
                # AbletonOSC log an error, hence the check.
                self.send("/live/view/get/selected_device")
        connected = now - self.last_reply < GONE_AFTER
        if connected != self.connected:
            self.connected = connected
            self.needs_subscribe = True
            self._changed("connection")
            print("Ableton Live connected" if connected else "Ableton Live disconnected")
        if self.connected and self.needs_subscribe:
            self.needs_subscribe = False
            self._subscribe()
        if self.connected and now - self.last_scan > RESCAN_EVERY:
            self.last_scan = now
            for t in range(len(self.tracks)):
                self.send("/live/track/get/clips/name", t)
                self.send("/live/track/get/clips/color", t)
            if self.clip_key and self.clip(*self.clip_key) is not None:
                self._ask_clip()  # picks up edits made in Live's own clip editor
            if 0 <= self.selected_track < len(self.tracks):
                self.send("/live/track/get/devices/class_name", self.selected_track)  # drum pads get renamed
        with self.lock:
            changes, self.changes = self.changes, set()
        return changes

    def send(self, address, *args):
        self.client.send_message(address, list(args))

    def clip(self, track, scene):
        """(name, colour) of the clip in a slot, or None if it's empty or out of range."""
        if not 0 <= track < len(self.tracks):
            return None
        t = self.tracks[track]
        if scene >= len(t.clip_names) or t.clip_names[scene] is None:
            return None
        colors = t.clip_colors
        return t.clip_names[scene], colors[scene] if scene < len(colors) else t.color

    def page_params(self):
        """Indexes of the (up to) 8 parameters on the current page; None for empty knobs.
        Parameter 0 is the device's on/off switch, so pages start at 1."""
        first = 1 + self.page * PAGE
        return [i if i < len(self.params) else None for i in range(first, first + PAGE)]

    def num_pages(self):
        return max(1, -(-(len(self.params) - 1) // PAGE))

    def set_page(self, page):
        if 0 <= page < self.num_pages():
            self.page = page
            self._listen_page()
            self._changed("params")

    def set_param(self, index, value):
        p = self.params[index]
        value = min(p.max, max(p.min, value))
        if value != p.value and self.device:
            self.params[index] = Param(p.name, value, p.min, p.max, p.quantized, p.text)
            self.send("/live/device/set/parameter/value", *self.device, index, value)
            self._changed("params")

    def set_track(self, track, prop, value):
        """Set a track property (volume, panning, mute, solo, arm)."""
        if 0 <= track < len(self.tracks):
            setattr(self.tracks[track], TRACK_LISTENS.get(prop, prop), value)
            self.send(f"/live/track/set/{prop}", track, int(value) if isinstance(value, bool) else value)
            self._changed("tracks")

    def select_track(self, track):
        if 0 <= track < len(self.tracks):
            self.send("/live/view/set/selected_track", track)

    def watch_clip(self, key):
        """Follow one clip's notes, length and play position (for the step sequencer).
        `key` is (track, scene), or None to stop."""
        if key == self.clip_key:
            return
        if self.clip_key:
            self.send("/live/clip/stop_listen/playing_position", *self.clip_key)
        self.clip_key, self.clip_notes, self.clip_length, self.clip_position = key, [], 4.0, None
        self.clip_audio = self.clip_file = None
        if key and self.clip(*key) is not None:
            self._ask_clip()
            self.send("/live/clip/start_listen/playing_position", *key)
        self._changed("steps")

    def _ask_clip(self):
        """Its length, and its notes (a MIDI clip) or file (audio); first, which it is."""
        self.send("/live/clip/get/length", *self.clip_key)
        if self.clip_audio is None:
            self.send("/live/clip/get/is_audio_clip", *self.clip_key)
        elif self.clip_audio:
            self.send("/live/clip/get/file_path", *self.clip_key)
        else:
            self.send("/live/clip/get/notes", *self.clip_key)

    def toggle_step(self, pitch, start, length, velocity):
        """Add a note at `start` beats into the watched clip, or remove the one that's there."""
        if any(n[0] == pitch and abs(n[1] - start) < length / 2 for n in self.clip_notes):
            self.remove_notes(pitch, 1, start - length / 2, length)
        else:
            self.add_notes([(pitch, start, length, velocity)])

    def add_notes(self, notes):
        """Add (pitch, start, length, velocity) notes to the watched clip. An empty slot gets
        a new 1-bar clip first."""
        t, s = self.clip_key
        if self.clip(t, s) is None:
            self.send("/live/clip_slot/create_clip", t, s, 4.0)
            self.send("/live/clip/start_listen/playing_position", t, s)
            self._set_clip_name(t, s, "")  # there's a clip here now; the next scan fills in its name and colour
            self.clip_length = 4.0
        args = [v for p, start, length, vel in notes for v in (p, float(start), float(length), int(vel), False)]
        self.send("/live/clip/add/notes", t, s, *args)
        self.clip_notes = self.clip_notes + list(notes)
        self._ask_clip()
        self._changed("steps")

    def remove_notes(self, pitch, pitch_span, start, span):
        """Remove the watched clip's notes in a pitch range that start in [start, start + span)."""
        t, s = self.clip_key
        if self.clip(t, s) is None:
            return
        self.send("/live/clip/remove/notes", t, s, pitch, pitch_span, float(start), float(span))
        self.clip_notes = [n for n in self.clip_notes
                           if not (pitch <= n[0] < pitch + pitch_span and start <= n[1] < start + span)]
        self._ask_clip()
        self._changed("steps")

    def delete_clip(self, track, scene):
        self.send("/live/clip_slot/delete_clip", track, scene)
        self._set_clip_name(track, scene, None)

    def duplicate_clip(self, track, scene):
        """Copy a clip into the next empty slot below it. Returns that scene, or None."""
        for target in range(scene + 1, self.num_scenes):
            if self.clip(track, target) is None:
                self.send("/live/clip_slot/duplicate_clip_to", track, scene, track, target)
                self._set_clip_name(track, target, self.clip(track, scene)[0])
                return target
        return None

    def _set_clip_name(self, track, scene, name):
        """Note a clip appearing (name) or going (None) before the next scan confirms it."""
        t = self.tracks[track]
        names = list(t.clip_names) + [None] * (scene + 1 - len(t.clip_names))
        names[scene] = name
        t.clip_names = tuple(names)
        self._changed("clips")

    def select_device(self, step):
        """Select the next (step 1) or previous (-1) device on the selected track."""
        if self.device and self.device_names:
            index = self.device[1] + step
            if 0 <= index < len(self.device_names):
                self.send("/live/view/set/selected_device", self.device[0], index)
                self.send("/live/view/get/selected_device")

    # --- OSC thread

    def _changed(self, what):
        with self.lock:
            self.changes.add(what)

    def _subscribe(self):
        self.selection_known = False
        self.send("/live/api/set/log_level", "warning")  # listeners log every change at "info"
        for prop in SONG_LISTENS:
            self.send(f"/live/song/start_listen/{prop}")
        self.send("/live/song/start_listen/beat")
        self.send("/live/view/start_listen/selected_track")
        self.send("/live/view/start_listen/selected_scene")
        self.tracks = []  # num_tracks' reply rebuilds and resubscribes them
        self.send("/live/song/get/num_tracks")

    def _receive(self, address, *args):
        self.last_reply = time.monotonic()
        try:
            self._dispatch(address, args)
        except (IndexError, TypeError, ValueError):
            pass  # a reply for something that has changed shape since we asked

    def _dispatch(self, address, args):
        parts = address.split("/")  # "", "live", object, "get", property...
        if address == "/live/startup":
            self.needs_subscribe = True
        elif address == "/live/error":
            self.error = str(args[0]) if args else ""
        elif parts[2] == "song" and parts[3] == "get":
            self._song(parts[4], args)
        elif address == "/live/view/get/selected_track":
            if args[0] != self.selected_track or not self.selection_known:
                self.selected_track, self.selection_known = args[0], True
                self.send("/live/track/get/devices/name", args[0])  # the reply asks for the selected device
                self.send("/live/track/get/devices/class_name", args[0])  # to find a Drum Rack
                self._changed("selection")
        elif address == "/live/view/get/selected_scene":
            if args[0] != self.selected_scene:
                self.selected_scene = args[0]
                self._changed("selection")
        elif address == "/live/view/get/selected_device":
            if tuple(args) != self.device:
                self._select_device(*args)
        elif parts[2] == "clip" and parts[3] == "get" and self.clip_key and tuple(args[:2]) == self.clip_key:
            self._clip(parts[4], args[2:])
        elif address == "/live/device/get/drum_pads/name":  # our addition to AbletonOSC
            if args[0] == self.selected_track:
                names = {args[i]: args[i + 1] for i in range(2, len(args) - 1, 2)}
                if names != self.drum_names:
                    self.drum_names = names
                    self._changed("drums")
        elif parts[2] == "track" and parts[3] == "get":
            self._track("/".join(parts[4:]), args[0], args[1:])
        elif parts[2] == "device" and parts[3] == "get" and self.device and tuple(args[:2]) == self.device:
            self._device("/".join(parts[4:]), args[2:])

    def _song(self, prop, args):
        if prop == "beat":
            self.beat, self.beat_at = args[0], time.monotonic()
            self._changed("beat")
        elif prop in SONG_LISTENS:
            setattr(self, SONG_LISTENS[prop], args[0])
            self._changed("transport")
        elif prop == "num_tracks":
            count = min(args[0], MAX_TRACKS)
            if count != len(self.tracks):
                self._listen_tracks(count)
        elif prop == "num_scenes" and args[0] != self.num_scenes:
            self.num_scenes = args[0]
            self._changed("clips")

    def _listen_tracks(self, count):
        old = self.tracks
        self.tracks = [old[t] if t < len(old) else Track() for t in range(count)]
        for t in range(count):  # restarting a listener rebinds it, in case tracks moved
            for prop in TRACK_LISTENS:
                self.send(f"/live/track/start_listen/{prop}", t)
            self.send("/live/track/get/has_midi_input", t)
            self.send("/live/track/get/clips/name", t)
            self.send("/live/track/get/clips/color", t)
        self._changed("tracks")
        self._changed("clips")

    def _track(self, prop, t, values):
        if t >= len(self.tracks):
            return
        track = self.tracks[t]
        if prop in TRACK_LISTENS:
            setattr(track, TRACK_LISTENS[prop], values[0])
            self._changed("meters" if prop == "output_meter_level" else "tracks")
        elif prop == "has_midi_input":
            if bool(values[0]) and not track.midi and t == self.selected_track:
                self._changed("selection")  # it was selected before this was known: auto-arm it now
            track.midi = bool(values[0])
        elif prop == "clips/name":
            if tuple(values) != track.clip_names:
                track.clip_names = tuple(values)
                self._changed("clips")
        elif prop == "clips/color":
            if tuple(values) != track.clip_colors:
                track.clip_colors = tuple(values)
                self._changed("clips")
        elif prop == "devices/class_name" and t == self.selected_track:
            if "DrumGroupDevice" in values:
                self.send("/live/device/get/drum_pads/name", t, list(values).index("DrumGroupDevice"))
            elif self.drum_names:
                self.drum_names = {}
                self._changed("drums")
        elif prop == "devices/name" and t == self.selected_track:
            self.device_names = list(values)
            if values:
                self.send("/live/view/get/selected_device")
            elif self.device:
                self._select_device(None, None)
            self._changed("device")

    def _clip(self, prop, values):
        if prop == "notes":
            notes = [tuple(values[i:i + 4]) for i in range(0, len(values) - 4, 5)]  # pitch, start, length, velocity (, mute)
            if notes != self.clip_notes:
                self.clip_notes = notes
                self._changed("steps")
        elif prop == "length" and values[0] != self.clip_length:
            self.clip_length = values[0]
            self._changed("steps")
        elif prop == "playing_position":
            self.clip_position = values[0]
            self._changed("playhead")
        elif prop == "is_audio_clip":
            self.clip_audio = bool(values[0])
            self._ask_clip()
        elif prop == "file_path" and values[0] != self.clip_file:
            self.clip_file = values[0]
            self._changed("steps")

    def _select_device(self, track, index):
        """Switch to a device (or to none, with track None)."""
        for key in self.listening:
            self.send("/live/device/stop_listen/parameter/value", *key)
        self.listening = set()
        self.device = None if track is None else (track, index)
        self.params, self.page, self._param_lists = [], 0, {}
        if track is not None:
            for prop in ("name", "value", "min", "max", "is_quantized"):
                self.send(f"/live/device/get/parameters/{prop}", track, index)
            self.send("/live/track/get/devices/name", track)
        self._changed("device")

    def _device(self, prop, values):
        if prop.startswith("parameters/"):
            self._param_lists[prop.split("/")[1]] = values
            lists = self._param_lists
            if len(lists) == 5:
                self.params = [Param(*fields) for fields in zip(
                    lists["name"], lists["value"], lists["min"], lists["max"], lists["is_quantized"])]
                self._listen_page()
                self._changed("params")
        elif prop == "parameter/value" and values[0] < len(self.params):
            p = self.params[values[0]]
            self.params[values[0]] = Param(p.name, values[1], p.min, p.max, p.quantized, p.text)
            self._changed("params")
        elif prop == "parameter/value_string" and values[0] < len(self.params):
            p = self.params[values[0]]
            self.params[values[0]] = Param(p.name, p.value, p.min, p.max, p.quantized, values[1])
            self._changed("params")

    def _listen_page(self):
        """Listen to the parameters on the current page only."""
        if not self.device:
            return
        wanted = {(*self.device, i) for i in self.page_params() if i is not None}
        for key in self.listening - wanted:
            self.send("/live/device/stop_listen/parameter/value", *key)
        for key in wanted - self.listening:
            self.send("/live/device/start_listen/parameter/value", *key)  # also sends the current value
        self.listening = wanted


GROUPS = [f"group_{g}" for g in "abcdefgh"]
KNOB_MODE_BUTTONS = {"plugin": "device", "mixer": "mixer", "channel": "midi"}
KNOB_UNITS_PER_RANGE = 1000   # one knob turn sweeps a parameter's whole range
QUANTIZED_STEP = 70           # knob units per step of a stepped parameter (e.g. a filter type)
FINE_DIVISOR = 8              # Shift held: finer knobs
LIGHT_ON, LIGHT_DIM = 127, 24
AUTO_ARM = True               # arm the selected MIDI track, like Push does, so the pads play it
STEP_SIZES = [("1/32", 0.125), ("1/16", 0.25), ("1/8", 0.5), ("1/4", 1.0)]  # step sequencer resolutions (beats)
PLAYHEAD_COLOR = "yellow"


class LiveSurface:
    def __init__(self, live, bridge):
        self.live = live
        self.bridge = bridge
        self.knob_mode = "device"
        self.mixer_page = "volume"     # or "panning"
        self.track_offset = 0          # first track (column) of the clip grid
        self.scene_offset = 0          # first scene (row) of the clip grid
        self.down = set()              # buttons held
        self.remainder = [0.0] * 8     # unspent knob movement on stepped parameters
        self.armed_by_us = None
        self.lit_beat = None           # what the lights last showed: (beat, on-beat?, blink)
        self.announced = False         # printed a summary of the set since connecting
        self.step_note = 36            # the note the step sequencer writes
        self.step_page = 0             # which bar of the clip the pads show
        self.lit_step = None           # playhead step the lights last showed
        self.follow = False            # step page follows the playhead
        self.step_size_index = 1       # into STEP_SIZES: 1/16
        self.mode_seen = None

    @property
    def active(self):
        return self.live.connected

    @property
    def step_size(self):
        return STEP_SIZES[self.step_size_index][1]

    @property
    def group_bank(self):
        """First track on the group buttons: the bank of 8 holding the clip grid."""
        return self.track_offset // 8 * 8

    # --- input

    def handle(self, ev):
        """Act on an MK3 event if it means something to Live. Returns True if it was used."""
        if ev.kind == "button":
            if ev.action == "press":
                self.down.add(ev.target)
            else:
                self.down.discard(ev.target)
        if not self.active:
            return False
        if ev.kind == "pad" and self.bridge.mode == "session":
            if ev.action == "hit":
                self._launch(ev.target)
            return True
        if ev.kind == "pad" and self.bridge.mode == "step":
            if ev.action == "hit":
                self._step(ev.target, self.bridge.velocity(ev.value))
            return True
        if ev.kind == "knob" and self.knob_mode != "midi":
            self._knob(ev.target - 1, ev.value)
            return True
        if ev.kind == "encoder":
            return self._encoder(ev.value)
        if ev.kind == "button":
            return self._button(ev.target, ev.action == "press")
        return False

    def slot(self, pad):
        """(track, scene) under a pad in the clip grid."""
        row, col = divmod(pad, 4)
        return self.track_offset + col, self.scene_offset + row

    def _launch(self, pad):
        track, scene = self.slot(pad)
        if track >= len(self.live.tracks):
            return
        if "erase" in self.down:
            if self.live.clip(track, scene) is not None:
                self.live.delete_clip(track, scene)
                print(f"delete clip: track {track + 1} scene {scene + 1}")
        elif "duplicate" in self.down:
            if self.live.clip(track, scene) is not None:
                target = self.live.duplicate_clip(track, scene)
                print(f"duplicate clip to scene {target + 1}" if target is not None else "no empty slot below to copy into")
        elif self.bridge.shift:
            self.live.send("/live/track/stop_all_clips", track)
            print(f"stop track {track + 1}")
        elif scene < self.live.num_scenes:
            self.live.send("/live/clip_slot/fire", track, scene)
            print(f"fire track {track + 1} scene {scene + 1}")

    # --- step sequencer

    def step_target(self):
        """(track, scene) the step sequencer edits: the clip playing on the selected track,
        else the selected scene's slot. None if the selected track isn't a MIDI track."""
        live, t = self.live, self.live.selected_track
        if not (0 <= t < len(live.tracks)) or not live.tracks[t].midi:
            return None
        playing = live.tracks[t].playing_slot
        return t, playing if playing >= 0 else live.selected_scene

    def num_step_pages(self):
        return max(1, math.ceil(self.live.clip_length / (16 * self.step_size)))

    def playhead_step(self):
        """Absolute step under the play position, or None when the clip isn't playing."""
        live = self.live
        if not live.clip_key or live.clip_position is None or not live.playing:
            return None
        t, s = live.clip_key
        if live.tracks[t].playing_slot != s:
            return None
        return int(live.clip_position / self.step_size)

    def step_velocity(self, step):
        """Velocity of the step note at an absolute step, or None if there's no note."""
        start = step * self.step_size
        for pitch, begin, length, velocity in self.live.clip_notes:
            if pitch == self.step_note and abs(begin - start) < self.step_size / 2:
                return velocity
        return None

    def step_color(self):
        """The colour of the drum pad that plays the step note, so steps match the pads."""
        offset = self.step_note - 36
        if 0 <= offset < 16:
            row, col = divmod(offset, 4)
            return mk3.COLORS[(3 - row) * 4 + col]
        return "orange"

    def step_light(self, pad):
        """(LED colour, bright) for a pad in step mode, or None for off."""
        if not self.active or not self.live.clip_key:
            return None
        step = self.step_page * 16 + pad
        if step * self.step_size >= self.live.clip_length and self.live.clip(*self.live.clip_key) is not None:
            return None  # past the end of the clip
        if step == self.playhead_step():
            return PLAYHEAD_COLOR, True
        if self.step_velocity(step) is not None:
            return self.step_color(), True
        return (self.step_color(), False) if pad % 4 == 0 else None  # dim marks on the beats

    def _step(self, pad, velocity):
        live = self.live
        if not live.clip_key:
            return
        self.bridge.pad_velocity[pad] = velocity
        step = self.step_page * 16 + pad
        start, size = step * self.step_size, self.step_size
        if "erase" in self.down:  # every note on this step, whatever its pitch
            live.remove_notes(0, 128, start - size / 2, size)
            print(f"step {step + 1}: cleared")
        else:
            live.toggle_step(self.step_note, start, size, velocity)
            print(f"step {step + 1}: note {self.step_note} vel {velocity}")

    def generate_steps(self, clear=False):
        """Variation in Step mode: a fresh Euclidean rhythm (hits spread as evenly as they
        go, accented on the beats) for the step note on this page. clear=True just empties it."""
        live = self.live
        if not live.clip_key:
            return
        size = self.step_size
        page_start = self.step_page * 16 * size
        live.remove_notes(self.step_note, 1, page_start - size / 2, 16 * size)
        if clear:
            print("variation: cleared")
            return
        pulses, rotation = random.randint(3, 9), random.randrange(16)
        hits = sorted((i + rotation) % 16 for i in range(16) if i * pulses % 16 < pulses)
        live.add_notes([(self.step_note, page_start + i * size, size, 120 if i % 4 == 0 else random.randint(70, 100))
                        for i in hits])
        print(f"variation: {pulses} hits")

    def _knob(self, k, delta):
        live, fine = self.live, FINE_DIVISOR if self.bridge.shift else 1
        if self.knob_mode == "device":
            index = live.page_params()[k] if live.params else None
            if index is None:
                return
            p = live.params[index]
            if p.quantized:
                self.remainder[k] += delta / (QUANTIZED_STEP * fine)
                steps = int(self.remainder[k])
                self.remainder[k] -= steps
                if steps:
                    live.set_param(index, p.value + steps)
            else:
                live.set_param(index, p.value + delta * (p.max - p.min) / (KNOB_UNITS_PER_RANGE * fine))
            p = live.params[index]
            self.bridge.show_level(round(127 * (p.value - p.min) / ((p.max - p.min) or 1)), mk3.COLORS[2 * k])
        else:
            t = self.group_bank + k
            if t >= len(live.tracks):
                return
            track = live.tracks[t]
            if self.mixer_page == "volume":
                live.set_track(t, "volume", min(1.0, max(0.0, track.volume + delta / (KNOB_UNITS_PER_RANGE * fine))))
            else:
                live.set_track(t, "panning", min(1.0, max(-1.0, track.panning + 2 * delta / (KNOB_UNITS_PER_RANGE * fine))))

    def _encoder(self, step):
        live, shift = self.live, self.bridge.shift
        if "tempo" in self.down:
            live.send("/live/song/set/tempo", min(999.0, max(20.0, live.tempo + step * (0.1 if shift else 1))))
        elif "swing" in self.down:
            live.send("/live/song/set/groove_amount", min(1.3, max(0.0, live.groove + step * 0.01)))
        elif "volume" in self.down:
            t = live.selected_track
            if 0 <= t < len(live.tracks):
                live.set_track(t, "volume", min(1.0, max(0.0, live.tracks[t].volume + step * (0.002 if shift else 0.01))))
        elif self.bridge.mode == "session":
            self._scroll(0, step)
        elif self.bridge.mode == "step":
            self.step_note = min(127, max(0, self.step_note + step * (12 if shift else 1)))
            live._changed("steps")
        else:
            return False
        return True

    def _scroll(self, tracks, scenes):
        live = self.live
        self.track_offset = min(max(0, len(live.tracks) - 1), max(0, self.track_offset + tracks))
        self.scene_offset = min(max(0, live.num_scenes - 1), max(0, self.scene_offset + scenes))
        live._changed("clips")

    def _button(self, name, down):
        live, shift = self.live, self.bridge.shift
        if name in GROUPS:
            if down:
                self._group(self.group_bank + GROUPS.index(name))
        elif name in ("mute", "solo", "tempo", "swing", "volume"):
            pass  # held as modifiers; lit while held
        elif name == "play":
            if down:
                live.send("/live/song/stop_playing" if live.playing else "/live/song/start_playing")
        elif name == "stop":
            if down:
                live.send("/live/song/stop_all_clips" if shift else "/live/song/stop_playing")
        elif name == "rec":
            if down:
                live.send("/live/song/capture_midi" if shift else "/live/song/trigger_session_record")
        elif name in ("erase", "duplicate"):
            if down and shift:
                live.send("/live/song/undo" if name == "erase" else "/live/song/redo")
                print("undo" if name == "erase" else "redo")
            # otherwise held: Erase/Duplicate + pad
        elif name == "variation" and self.bridge.mode == "step":
            if down:
                self.generate_steps(clear=shift)
        elif name == "restart":
            if down:
                live.send("/live/song/set/current_song_time", 0.0)
                live.send("/live/song/start_playing")
        elif name == "tap":
            if down:
                live.send("/live/song/set/metronome", int(not live.metronome)) if shift else live.send("/live/song/tap_tempo")
        elif name == "follow":
            if down:
                self.follow = not self.follow
        elif name in KNOB_MODE_BUTTONS:
            if down:
                mode = KNOB_MODE_BUTTONS[name]
                if mode == "device" and self.knob_mode == "device":
                    live.select_device(-1 if shift else 1)
                self.knob_mode = mode
                print(f"knobs: {mode}")
        elif name in ("arrow_left", "arrow_right") and self.bridge.mode == "session":
            if down:
                step = 4 if name == "arrow_right" else -4
                self._scroll(0, step) if shift else self._scroll(step, 0)
        elif name in ("arrow_left", "arrow_right") and self.bridge.mode == "step":
            if down:
                step = 1 if name == "arrow_right" else -1
                self.step_page = min(self.num_step_pages() - 1, max(0, self.step_page + step))
                live._changed("steps")
        elif name in ("encoder_left", "encoder_right", "encoder_up", "encoder_down") and self.bridge.mode in ("session", "step"):
            if down and self.bridge.mode == "session":
                self._scroll(*{"encoder_left": (-1, 0), "encoder_right": (1, 0),
                               "encoder_up": (0, -1), "encoder_down": (0, 1)}[name])
            elif down:  # step mode: left/right = bar, up/down = note
                if name in ("encoder_left", "encoder_right"):
                    step = 1 if name == "encoder_right" else -1
                    self.step_page = min(self.num_step_pages() - 1, max(0, self.step_page + step))
                else:
                    self.step_note = min(127, max(0, self.step_note + (1 if name == "encoder_up" else -1)))
                live._changed("steps")
        else:
            return False
        self.bridge.refresh_buttons()
        return True

    def _group(self, t):
        live = self.live
        if t >= len(live.tracks):
            return
        track = live.tracks[t]
        if "mute" in self.down:
            live.set_track(t, "mute", not track.mute)
        elif "solo" in self.down:
            live.set_track(t, "solo", not track.solo)
        else:
            live.select_track(t)
            print(f"track {t + 1}: {track.name}")

    def update(self, changes):
        """React to changes in Live. Returns True if the MK3's lights need redrawing."""
        live = self.live
        if "selection" in changes and AUTO_ARM:
            self._auto_arm()
        if "connection" in changes:
            self.announced = False
        if not self.announced and live.connected and live.tracks and all(t.name for t in live.tracks):
            self.announced = True
            print(f"Live set: {len(live.tracks)} tracks ({', '.join(t.name for t in live.tracks)}), "
                  f"{live.num_scenes} scenes, {live.tempo:.1f} BPM")
        beat_state = self._beat_state()
        lights = bool(changes & {"connection", "transport", "tracks", "clips", "selection", "device", "params", "steps"})
        if beat_state != self.lit_beat:
            self.lit_beat = beat_state
            lights = True
        lights = self._follow_step_clip() or lights
        return lights

    def _follow_step_clip(self):
        """In step mode, keep watching the right clip and moving the playhead.
        Returns True if the step lights need redrawing."""
        live, mode = self.live, self.bridge.mode
        if mode != self.mode_seen:
            if mode == "step":
                hit = self.bridge.last_hit
                self.step_note = hit[1][0] if hit and hit[1] else self.step_note
                self.step_page = 0
            self.mode_seen = mode
        if not live.connected:
            live.watch_clip(None)
            return False
        if mode != "step":  # the selected track's clip, for the screens
            live.watch_clip(self.view_target())
            return False
        live.watch_clip(self.step_target())
        playhead = self.playhead_step()
        if self.follow and playhead is not None:
            self.step_page = playhead // 16 % self.num_step_pages()
        self.step_page = min(self.step_page, self.num_step_pages() - 1)
        if playhead != self.lit_step:
            self.lit_step = playhead
            return True
        return False

    def view_target(self):
        """The clip the screens show outside step mode: the selected track's playing clip,
        else its clip in the selected scene; None if there's neither."""
        live, t = self.live, self.live.selected_track
        if not 0 <= t < len(live.tracks):
            return None
        playing = live.tracks[t].playing_slot
        scene = playing if playing >= 0 else live.selected_scene
        return (t, scene) if live.clip(t, scene) is not None else None

    def _auto_arm(self):
        """Arm the newly selected MIDI track (and disarm the one we armed before)."""
        live, t = self.live, self.live.selected_track
        if t >= len(live.tracks) or not live.tracks[t].midi:
            return
        if self.armed_by_us is not None and self.armed_by_us != t and self.armed_by_us < len(live.tracks):
            live.set_track(self.armed_by_us, "arm", False)
        if not live.tracks[t].arm:
            live.set_track(t, "arm", True)
            self.armed_by_us = t

    def _beat_state(self):
        """(beat, on the beat?, blink phase): changes exactly when the beat-synced lights should.
        The blink only runs while a clip is waiting to start."""
        live, now = self.live, time.monotonic()
        on_beat = live.playing and now - live.beat_at < 0.12
        waiting = any(t.fired_slot >= 0 and t.fired_slot != t.playing_slot for t in live.tracks)
        return live.beat, on_beat, waiting and int(now * 8) % 2 == 0

    # --- lights

    def pad_light(self, pad):
        """(LED colour, bright) for a pad in the clip grid, or None for off."""
        if not self.active:
            return None
        track, scene = self.slot(pad)
        clip = self.live.clip(track, scene)
        if clip is None:
            return None
        color = nearest_led_color(clip[1])
        t = self.live.tracks[track]
        if t.playing_slot == scene:
            return color, self.lit_beat[1] if self.lit_beat else True   # pulses on the beat
        if t.fired_slot == scene:
            return color, bool(self.lit_beat and self.lit_beat[2])      # about to start: blinks
        return color, False

    def light_buttons(self, set_button):
        """Called from the bridge's refresh_buttons, after its own lights."""
        if not self.active:
            return
        live = self.live
        for i, name in enumerate(GROUPS):
            t = self.group_bank + i
            if t < len(live.tracks):
                set_button(name, mk3.led_value(nearest_led_color(live.tracks[t].color), t == live.selected_track))
            else:
                set_button(name, 0)
        on_beat = bool(self.lit_beat and self.lit_beat[1])
        set_button("play", LIGHT_ON if on_beat else LIGHT_DIM if live.playing else 0)
        set_button("rec", LIGHT_ON if live.recording else 0)
        set_button("tap", LIGHT_ON if live.metronome else 0)
        set_button("follow", LIGHT_ON if self.follow else 0)
        for name, mode in KNOB_MODE_BUTTONS.items():
            set_button(name, LIGHT_ON if mode == self.knob_mode else 0)
        set_button("mute", LIGHT_ON if "mute" in self.down else LIGHT_DIM if any(t.mute for t in live.tracks) else 0)
        set_button("solo", LIGHT_ON if "solo" in self.down else LIGHT_DIM if any(t.solo for t in live.tracks) else 0)
        for name in ("tempo", "swing", "volume"):
            set_button(name, LIGHT_ON if name in self.down else 0)
        mode = self.bridge.mode
        for name, useful in (("erase", mode in ("session", "step")), ("duplicate", mode == "session"),
                             ("variation", mode == "step")):
            set_button(name, LIGHT_ON if name in self.down else LIGHT_DIM if useful else 0)

    # --- display buttons (the bridge decides which of these apply)

    def knob_pages(self):
        """What display buttons 1-8 do for the knobs, [(label, active)], or None if nothing:
        device parameter pages (named after their first parameter) or mixer volume/pan."""
        live = self.live
        if not self.active or self.knob_mode == "midi":
            return None
        if self.knob_mode == "mixer":
            return [("VOLUME", self.mixer_page == "volume"), ("PAN", self.mixer_page == "panning")]
        if not live.params:
            return None
        pages = []
        for page in range(min(8, live.num_pages())):
            first = 1 + page * PAGE
            pages.append((live.params[first].name if first < len(live.params) else f"PAGE {page + 1}", page == live.page))
        return pages

    def press_knob_page(self, n):
        if self.knob_mode == "mixer" and n < 2:
            self.mixer_page = ("volume", "panning")[n]
        elif self.knob_mode == "device":
            self.live.set_page(n)

    def scene_buttons(self):
        """Display buttons in Scene mode: fire the 8 scenes from the top of the grid."""
        live = self.live
        return [(f"SCENE {s + 1}", False) for s in range(self.scene_offset, min(self.scene_offset + 8, live.num_scenes))]

    def fire_scene(self, n):
        scene = self.scene_offset + n
        if scene < self.live.num_scenes:
            self.live.send("/live/scene/fire", scene)
            print(f"fire scene {scene + 1}")

    def step_size_buttons(self):
        return [(label, i == self.step_size_index) for i, (label, _) in enumerate(STEP_SIZES)]

    def set_step_size(self, n):
        if n < len(STEP_SIZES):
            self.step_size_index, self.step_page = n, 0
            self.live._changed("steps")
            print(f"step size {STEP_SIZES[n][0]}")

    # --- what the screens show for each knob

    def knob_view(self, k):
        """(label, value text, 0-1 position or None, LED colour) for knob k, or None in MIDI mode."""
        live = self.live
        if not self.active or self.knob_mode == "midi":
            return None
        color = mk3.COLORS[2 * k]
        if self.knob_mode == "device":
            index = live.page_params()[k] if live.params else None
            if index is None:
                return "", "", None, color
            p = live.params[index]
            return p.name, p.text or f"{p.value:.2f}", (p.value - p.min) / ((p.max - p.min) or 1), color
        t = self.group_bank + k
        if t >= len(live.tracks):
            return "", "", None, color
        track = live.tracks[t]
        color = nearest_led_color(track.color)
        if self.mixer_page == "volume":
            return track.name, f"{track.volume * 100 / 0.85:.0f}%", track.volume, color
        pan = track.panning
        text = "C" if abs(pan) < 0.01 else f"{abs(pan) * 50:.0f}{'R' if pan > 0 else 'L'}"
        return track.name, text, (pan + 1) / 2, color
