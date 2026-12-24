#!/usr/bin/env python3
"""Use the Maschine MK3 as a MIDI controller in any DAW.

Creates a virtual MIDI port called "OG Control" (an input and an output):
  - pads send notes with velocity, in one of three modes:
      Pad Mode   drums: bottom-left pad = 36 (C1) up to top-right = 51, the same
                 layout as Maschine's own MIDI mode and General MIDI drums
      Keyboard   pads play a scale, upwards from the bottom-left pad
      Chords     each pad plays the scale's triad starting on that note
    Press Keyboard or Chords again to step through the scales. The Left/Right arrows
    move down/up an octave (16 notes in drum mode); Shift + arrows change the key.
  - knobs 1-8 send CC 14-21 (0-127); one full turn sweeps the whole range,
    hold Shift for fine control
  - the main encoder sends CC 22, starting from 64
  - Play, Rec, Stop, Restart and Tap send CC 102-106 (127 pressed, 0 released),
    for MIDI-mapping your DAW's transport
  - the touch strip does what the button beside it says: Pitch (pitch bend, springs
    back), Mod (mod wheel, CC 1), Perform (expression, CC 11), Notes (the current
    scale laid out along the strip, like a harp)
  - Fixed Vel toggles velocity 127 for every hit
  - hold Note Repeat with pads to roll them at the song's tempo, locked to Live's beat
    grid while it plays (pressure sets the loudness); turn the encoder while holding it
    to change the rate
  - Auto turns the arpeggiator on: held pads (or chords) play one note at a time at the
    Note Repeat rates, locked to Live's grid. Shift + Auto: next pattern (up, down,
    up-down, random, as played); turn the encoder while holding Auto for the rate
  - Sampling loops what you play: record, then again to loop it (in whole bars), again to
    overdub, again to stop overdubbing; Shift + Sampling takes the last layer off
  - Pattern loads a fresh beat into the looper to jam over, played through the built-in
    kit (Shift + Pattern: the next genre: house, techno, hip hop, trap, dnb, reggaeton)
  - with the built-in kit: the touch strip in Perform mode sweeps a filter over it, holding
    Macro stutters it in time (1/8; with Shift 1/16), and Shift + Rec (without Live) bounces
    what it plays to a WAV in ~/Music/OG Control
  - without Live: Shift + Play / Stop / Restart are play-pause / next / previous in Spotify
    or Music, and Volume + the encoder turns the Mac's volume
  - Events: a memory game on the pads (mk3_game)
  - Variation (outside Step mode) adds a part in the key to the looper: a bassline, then
    chords, then a melody, over one chord progression; Shift + Variation takes the last off
  - MIDI learn: touch a knob and turn the encoder to change the CC it sends (shown above
    it). Mappings are kept per app: whichever app is in front gets its own, set up the
    first time you change one while it's in front (the app's Settings window edits them too)
  - Arranger: song mode. The pads keep loops: an empty pad keeps the one playing, a kept
    one plays next, Shift + pad adds it to the song (which plays in order), Select + pad
    empties it; Shift + Arranger exports the song as a WAV and a MIDI file (mk3_song)
  - Browser samples the Mac: the last two bars of what's playing, chopped onto the 16 pads
    (Shift + Browser: back to the kit's drums). Hold Select and a pad to record onto it from
    the audio input. In Keyboard mode, the last sample hit plays pitched (mk3_sampler)
  - Lock: Key Lock. Keyboard and Chords follow the key of whatever the Mac is playing
    (mk3_music hears it), so every pad fits the song
  - with music playing on the Mac and Live not playing, Note Repeat, the arpeggiator and
    the looper keep time with the music (Jam Sync)
  - Settings: the next screen theme (Shift: the one before)
  - File turns on the built-in kit: the pads play drums and a synth through the Mac, no
    DAW needed (mk3_kit). Shift + File: the next kit (808, House, Lo-fi)
  - with a Drum Rack on the selected track, drum mode names the pads after its sounds
  - pad pressure can be sent as polyphonic aftertouch (--aftertouch)
  - the 8 display buttons (labelled along the top of the screens) page the knobs when
    Live is connected; otherwise, or with Shift held, they serve the pad mode: scales
    (Keyboard/Chords), drum banks (Drums), scenes (Scene) or step sizes (Step)
  - the 4-D encoder's tilts: left/right = octave (drum bank in Drums), up/down = key;
    its arrows light where a tilt does something
  - without Live, Group A-H pick the MIDI channel (1-8)

Settings (mode, scale, key, octave, bank, strip mode, channel, knob values...) are saved
to mk3_settings.json next to this file and restored on the next run.

MIDI sent back to "OG Control" drives the lights: notes light their pads, and
CC 102-106 (your DAW's mapping feedback) light Play, Rec, Stop, Restart and Tap.
The screens show an animated dashboard (see mk3_dashboard.py).

With Ableton Live running AbletonOSC, the MK3 also becomes a full Live controller:
clip launching (Scene), a step sequencer writing into Live's clips (Step), device and
mixer knobs, track select, transport and tempo (see mk3_live.py).

    .venv/bin/python mk3_midi.py
    .venv/bin/python mk3_midi.py --curve 0.7 --channel 10 --aftertouch

In your DAW, enable "OG Control" as a MIDI input and output. Ignore "Maschine MK3":
that's the device's own MIDI port. Close Maschine / Native Instruments software first.
"""
import argparse
import ctypes
import ctypes.util
import json
import math
import re
import signal
import threading
import time
from pathlib import Path

import rtmidi

import og_mk3 as mk3
import mk3_fx
import mk3_game
import mk3_kit
import mk3_lightshow
import mk3_live
import mk3_looper
import mk3_nowplaying
import mk3_patterns
import mk3_platform
import mk3_sampler
import mk3_song
from og_mk3 import screens as mk3_screens
from mk3_dashboard import THEMES, Dashboard

PORT_NAME = "OG Control"
RETURN_PORT_NAME = "OG Control Return"  # Windows: the DAW to the pads (see LoopbackPort)
BASE_NOTE = 36                  # bottom-left pad in drum mode
KNOB_CCS = list(range(14, 22))  # undefined in the MIDI spec, so no DAW pre-assigns them
ENCODER_CC = 22
BUTTON_CCS = {"play": 102, "rec": 103, "stop": 104, "restart": 105, "tap": 106}  # also undefined
DEFAULT_PROFILE = "Default"     # the CC mapping for any app without its own


def default_mapping():
    return {"knobs": list(KNOB_CCS), "encoder": ENCODER_CC, "buttons": dict(BUTTON_CCS)}
KNOB_UNITS_PER_RANGE = 1000     # knob units for 0-127 (the knobs report 1000 per turn)
FINE_DIVISOR = 8                # Shift held: 8x finer knobs
ENCODER_STEP = 4                # CC change per encoder click (1 with Shift)
LIGHT_ON = 127                  # button light brightness

MODE_BUTTONS = {"pad_mode": "drums", "keyboard": "keyboard", "chords": "chords", "scene": "session", "step": "step"}
REPEAT_RATES = [("1/4", 1), ("1/8", 1 / 2), ("1/8T", 1 / 3), ("1/16", 1 / 4), ("1/16T", 1 / 6), ("1/32", 1 / 8)]
STRIP_MODES = ["pitch", "mod", "perform", "notes"]  # touch strip modes, chosen by the buttons beside it
STRIP_CCS = {"mod": 1, "perform": 11}               # mod wheel, expression
STRIP_COLORS = {"pitch": "turquoise", "mod": "magenta", "perform": "orange", "notes": "lime"}
DEFAULT_TEMPO = 120.0           # for Note Repeat when Live isn't connected
ARP_PATTERNS = ["up", "down", "up-down", "random", "as played"]
ARP_GATE = 0.8                  # of each step that its note sounds
REMOTE = {"play": "playpause", "stop": "next", "restart": "previous"}  # Shift + these, without Live
LIGHT_DIM = mk3_live.LIGHT_DIM
GROUPS = mk3_live.GROUPS
DRUM_BANKS = [4, 20, 36, 52, 68, 84, 100]  # drum mode's 16-note banks, as the arrows step them
SCALE_LABELS = ["MAJOR", "MINOR", "DORIAN", "MIXO", "MIN PENT", "MAJ PENT", "BLUES", "CHROMA"]
MODE_LED_COLORS = {"drums": "magenta", "keyboard": "cyan", "chords": "orange", "session": "green", "step": "violet"}
ENCODER_FLASH = 0.12            # seconds an encoder arrow flashes after a turn
SCALES = [
    ("major", [0, 2, 4, 5, 7, 9, 11]),
    ("minor", [0, 2, 3, 5, 7, 8, 10]),
    ("dorian", [0, 2, 3, 5, 7, 9, 10]),
    ("mixolydian", [0, 2, 4, 5, 7, 9, 10]),
    ("minor pentatonic", [0, 3, 5, 7, 10]),
    ("major pentatonic", [0, 2, 4, 7, 9]),
    ("blues", [0, 3, 5, 6, 7, 10]),
    ("chromatic", list(range(12))),
]
KEY_COLOR, ROOT_COLOR = "turquoise", "orange"  # pad colours in keyboard and chord modes
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
CHORD_SUFFIXES = {(4, 7): "", (3, 7): "m", (3, 6): "dim", (4, 8): "aug"}


def pad_step(pad):
    """The pad's position counting from the bottom-left (0) to the top-right (15)."""
    row, col = divmod(pad, 4)  # pad 0 is top-left
    return (3 - row) * 4 + col


def pad_note(pad):
    """The pad's note in the default drum layout."""
    return BASE_NOTE + pad_step(pad)


def note_name(note):
    return f"{NOTE_NAMES[note % 12]}{note // 12 - 2}"  # Ableton's naming: 60 = C3


def chord_name(notes):
    """C, Cm, Cdim... for a triad; the note name for a single note."""
    if len(notes) < 3:
        return note_name(notes[0]) if notes else ""
    suffix = CHORD_SUFFIXES.get((notes[1] - notes[0], notes[2] - notes[0]), "")
    return NOTE_NAMES[notes[0] % 12] + suffix


def format_notes(notes):
    return " ".join(f"{note:3}" for note in notes)


class MidiBridge:
    """Turns MK3 events into MIDI, and MIDI coming back into pad and button lights."""

    def __init__(self, device, midi_out, channel=0, curve=0.5, aftertouch=False):
        self.device = device
        self.midi_out = midi_out
        self.channel = channel
        self.curve = curve
        self.aftertouch = aftertouch
        self.shift = False
        self.knob_levels = [0.0] * 8   # unrounded, so slow turns still add up
        self.knob_sent = [None] * 8
        self.encoder_value = 64        # centre, so turning either way does something
        self.mode = "drums"
        self.scale = 0                 # index into SCALES
        self.root = 0                  # 0 = C
        self.octave = 3                # keyboard starts at C3 (60)
        self.drum_base = BASE_NOTE
        self.held = {}                 # pad -> notes it's playing
        self.pressure_sent = {}        # pad -> last aftertouch value sent
        self.pad_velocity = [0] * 16
        self.last_hit = None           # (pad, notes, velocity, name)
        self.playing = set()           # notes the DAW is sending back to us
        self.buttons_down = set()
        self.feedback = {}             # transport button -> on/off, from the DAW
        self.fixed_velocity = False
        self.pressure = [0] * 16       # latest raw pressure on each pad
        self.repeat_rate = 3           # index into REPEAT_RATES: 1/16
        self.repeat_due = {}           # pad -> when Note Repeat plays it next
        self.strip_mode = "pitch"
        self.strip_value = None        # finger position 0-1 while the strip is touched
        self.strip_levels = {}         # CC strip mode -> last position, kept after release
        self.strip_note = None         # note held in Notes mode
        self.encoder_flash = None      # (direction, until) after the encoder turns
        self.surface = None            # LiveSurface, when Ableton is reachable
        self.theme = "NEON CORE"     # the screens' colours (mk3_dashboard.THEMES)
        self.arp = False               # the arpeggiator, on Auto
        self.arp_pattern = 0           # index into ARP_PATTERNS
        self.arp_rate = 3              # index into REPEAT_RATES: 1/16
        self.arp_order = []            # held notes in the order they were played
        self.arp_step = 0
        self.arp_due = None            # when the next note plays
        self.arp_sounding = None       # (note, pad, when it ends)
        self.auto_turned = False       # the encoder turned while Auto was held
        self.kit_on = False            # the built-in kit (File)
        self.kit_style = mk3_kit.KITS[0]
        self.kit = None                # mk3_kit.Kit, opened the first time it plays
        self.looper = mk3_looper.Looper()  # on Sampling
        self.from_loop = False         # sending the looper's notes: not to be recorded again
        self.loop_blink = None
        self.key_lock = False          # Keyboard/Chords follow the Mac's music's key (Lock)
        self.song_key = None           # a function giving the music's key (root, minor?, sureness) or None
        self.music_clock = None        # a function giving the music's (BPM, last beat time) or None
        self.next_key_check = 0.0
        self.pattern_genre = list(mk3_patterns.GENRES)[0]
        self.loop_drum = True          # the looper's note being sent is a drum
        self.bounce_start = None       # when the kit started bouncing to a file
        self.game = mk3_game.Game(device, self._game_sound)  # on Events
        self.heard = None              # a function giving what the Mac has played lately (mk3_music)
        self.recorder = mk3_sampler.Recorder()
        self.recording_pad = None      # the pad being recorded onto, while Select's held
        self.sample_names = [None] * 16  # what's on each of the kit's 16 places
        self.notice = None             # (time, title, detail) for the screens to announce
        self.next_part = 0             # Variation's next part (mk3_patterns.PARTS)
        self.progression = None        # the chords the parts share, until the looper's empty
        self.song = mk3_song.Song()
        self.song_mode = False         # the pads are the song's loops (Arranger)
        self.profiles = {DEFAULT_PROFILE: default_mapping()}  # CC mappings: app name -> mapping
        self.app = None                # the app in front (None: unknown)
        self.knobs_touched = set()     # knobs 1-8 with a finger on them
        self.looper.on_wrap = self._song_wrap

    def velocity(self, raw):
        if self.fixed_velocity:
            return 127
        return max(1, min(127, round(127 * (raw / 4095) ** self.curve)))

    def repeating(self):
        return "note_repeat" in self.buttons_down and bool(self.held) and not self.arp

    def timing(self):
        """Whether something's playing in time (Note Repeat, the arpeggio, the looper, the
        game), so the loop should tick often."""
        return self.repeating() or self.arpeggiating() or self.looper.state != "empty" or self.game.active

    @property
    def game_best(self):
        return self.game.best

    @game_best.setter
    def game_best(self, value):
        self.game.best = value

    def _game_sound(self, pad):
        """The game plays each pad's drum from the built-in kit."""
        self.ensure_kit().play(BASE_NOTE + pad_step(pad), 110, drum=True)

    def clock(self):
        """(BPM, a beat's time, where it came from) to keep time by: Live while it plays,
        else the Mac's music (Jam Sync), else Live's tempo or the default from now."""
        live = self.surface.live if self.surface and self.surface.active else None
        if live and live.playing:
            return live.tempo, live.beat_at, "live"
        music = self.music_clock() if self.music_clock else None
        if music:
            return music[0], music[1], "music"
        return (live.tempo if live else DEFAULT_TEMPO), None, None

    def tempo(self):
        return self.clock()[0]

    def _follow_key(self, now):
        """Key Lock: once a second, take on the music's key in Keyboard and Chords."""
        if not self.key_lock or now < self.next_key_check or self.mode not in ("keyboard", "chords"):
            return
        self.next_key_check = now + 1.0
        key = self.song_key() if self.song_key else None
        if key and (key[0], 1 if key[1] else 0) != (self.root, self.scale):
            self.root, self.scale = key[0], 1 if key[1] else 0  # SCALES: major, minor
            print(f"key lock: {self.describe_mode()}")
            self.refresh_pads()
            self.refresh_buttons()

    def key_label(self):
        key = self.song_key() if self.song_key else None
        if not key:
            return "KEY LOCK ..."
        return f"KEY {NOTE_NAMES[key[0]]}{'M' if key[1] else ''}"

    def _loop_tick(self, now):
        """Play the looper's notes that are due, lighting their pads like the DAW's do; and
        blink Sampling while it records."""
        changed = False
        for status, note, vel, drum in self.looper.tick(now):
            self.from_loop, self.loop_drum = True, drum
            self._send(status, note, vel)
            self.from_loop = False
            (self.playing.add if status == 0x90 else self.playing.discard)(note)
            changed = True
        if changed:
            self.refresh_pads()
        blink = int(now * 4) % 2 if self.looper.state in ("recording", "overdub") else None
        if blink != self.loop_blink:
            self.loop_blink = blink
            self.refresh_buttons()

    def arpeggiating(self):
        return self.arp and (bool(self.held) or self.arp_sounding is not None)

    def arp_label(self):
        return f"ARP {ARP_PATTERNS[self.arp_pattern].upper()} {REPEAT_RATES[self.arp_rate][0]}"

    def _step_interval(self, rate):
        """Seconds per step at REPEAT_RATES[rate], and when the next step on the grid is:
        with Live or the Mac's music playing, on its beat; otherwise one step from now."""
        now = time.monotonic()
        tempo, beat_at, _ = self.clock()
        interval = 60 / tempo * REPEAT_RATES[rate][1]
        if beat_at is not None:  # land on the grid: the next multiple of the rate after the last beat
            return interval, beat_at + math.ceil((now - beat_at) / interval + 0.05) * interval
        return interval, now + interval

    def arp_notes(self):
        """The held notes in the pattern's order."""
        held = [note for note in self.arp_order if any(note in notes for notes in self.held.values())]
        pattern = ARP_PATTERNS[self.arp_pattern]
        if pattern == "up":
            return sorted(held)
        if pattern == "down":
            return sorted(held, reverse=True)
        if pattern == "up-down":
            up = sorted(held)
            return up + up[-2:0:-1]
        return held  # as played; random picks from these

    def _arp_tick(self, now):
        """Play the arpeggio: end the sounding note at its gate, and play the next on time.
        Returns [(pad, velocity)] played."""
        if self.arp_sounding and now >= self.arp_sounding[2]:
            self._send(0x80, self.arp_sounding[0], 0)
            self.arp_sounding = None
        notes = self.arp_notes()
        if not notes:
            self.arp_due, self.arp_step = None, 0
            return []
        if self.arp_due is None:  # the first note plays at once, then on the grid
            self.arp_due = now
        if now < self.arp_due:
            return []
        interval, _ = self._step_interval(self.arp_rate)
        if ARP_PATTERNS[self.arp_pattern] == "random":
            note = notes[hash((self.arp_step, len(notes), round(now, 2))) % len(notes)]
        else:
            note = notes[self.arp_step % len(notes)]
        pad = next(pad for pad, held in self.held.items() if note in held)
        vel = self.velocity(self.pressure[pad]) if self.pressure[pad] else self.pad_velocity[pad]
        if self.arp_sounding:
            self._send(0x80, self.arp_sounding[0], 0)
        self._send(0x90, note, vel)
        self.arp_sounding = (note, pad, now + interval * ARP_GATE)
        self.arp_step += 1
        if self.arp_step == 1:
            _, self.arp_due = self._step_interval(self.arp_rate)  # from here on, on the grid
        else:
            self.arp_due = max(self.arp_due + interval, now + interval / 2)
        return [(pad, vel)]

    def repeat_label(self):
        return REPEAT_RATES[self.repeat_rate][0]

    def tick(self):
        """Run timed things: the encoder flash ending, and retriggering held pads while
        Note Repeat is held. Returns [(pad, velocity)] played."""
        if self.encoder_flash and time.monotonic() >= self.encoder_flash[1]:
            self.encoder_flash = None
            self.refresh_buttons()
        self._loop_tick(time.monotonic())
        self._follow_key(time.monotonic())
        self.game.step(time.monotonic())
        if self.recorder.too_long(time.monotonic()):
            self._finish_take()
        if self.arpeggiating():
            return self._arp_tick(time.monotonic())
        if not self.repeating():
            self.repeat_due.clear()
            return []
        now = time.monotonic()
        interval, first = self._step_interval(self.repeat_rate)
        played = []
        for pad, notes in list(self.held.items()):
            due = self.repeat_due.setdefault(pad, first)
            if now < due:
                continue
            vel = self.velocity(self.pressure[pad]) if self.pressure[pad] else self.pad_velocity[pad]
            for note in notes:
                self._send(0x80, note, 0)
            for note in notes:
                self._send(0x90, note, vel)
            self.repeat_due[pad] = max(due + interval, now + interval / 2)
            played.append((pad, vel))
        return played

    def pad_notes(self, pad):
        """The notes a pad plays in the current mode."""
        step = pad_step(pad)
        if self.mode in ("session", "step"):
            return []  # pads launch clips or set steps instead
        if self.mode == "drums":
            notes = [self.drum_base + step]
        elif self.mode == "keyboard":
            notes = [self._scale_note(step)]
        else:
            notes = [self._scale_note(step + third) for third in (0, 2, 4)]
        return [note for note in notes if 0 <= note <= 127]

    def _scale_note(self, degree):
        steps = SCALES[self.scale][1]
        octaves, index = divmod(degree, len(steps))
        return 12 * (self.octave + 2 + octaves) + self.root + steps[index]

    def pad_color(self, pad):
        if self.song_mode:
            return mk3.COLORS[pad_step(pad)]
        if self.mode == "session":
            light = self.surface.pad_light(pad) if self.surface else None
            return light[0] if light else KEY_COLOR
        if self.mode == "step":
            return self.surface.step_color() if self.surface else KEY_COLOR
        if self.mode == "drums":
            return mk3.COLORS[pad]
        return ROOT_COLOR if pad_step(pad) % len(SCALES[self.scale][1]) == 0 else KEY_COLOR

    def pad_state(self, pad):
        """held (by you), playing (sent back by the DAW) or idle. In song mode: the loop
        playing is held, the song's loops are playing."""
        if self.song_mode:
            slot = pad_step(pad)
            return "held" if slot == self.song.playing else "playing" if slot in self.song.chain else "idle"
        if pad in self.held:
            return "held"
        if self.playing.intersection(self.pad_notes(pad)[:1]):
            return "playing"
        return "idle"

    def pad_label(self, pad):
        if self.song_mode:
            return self.song.label(pad_step(pad)) or "EMPTY"
        return self.note_label(self.pad_notes(pad))

    def drum_name(self, note):
        """The pad name in the selected track's Drum Rack (via Live), or None."""
        s = self.surface
        return s.live.drum_names.get(note) if s and s.active else None

    def note_label(self, notes):
        """Drum names in drum mode when Live (or the built-in kit) knows them, else note or
        chord names."""
        if self.mode == "drums" and len(notes) == 1 and self.drum_name(notes[0]):
            return self.drum_name(notes[0])
        if self.mode == "drums" and len(notes) == 1 and self.kit_on:
            return self.sample_names[(notes[0] - BASE_NOTE) % 16] or mk3_kit.describe(notes[0]).upper()
        return chord_name(notes)

    def mode_detail(self):
        if self.mode == "step":
            s = self.surface
            if not (s and s.active):
                return "waiting for Ableton (AbletonOSC)"
            if not s.live.clip_key:
                return "select a MIDI track"
            clip = s.live.clip(*s.live.clip_key)
            name = (clip[0] or "clip") if clip else f"new clip in scene {s.live.clip_key[1] + 1}"
            note = self.drum_name(s.step_note) or note_name(s.step_note)
            return f"{note}, bar {s.step_page + 1}/{s.num_step_pages()}, {name}"
        if self.mode == "session":
            s = self.surface
            if not (s and s.active):
                return "waiting for Ableton (AbletonOSC)"
            return f"tracks {s.track_offset + 1}-{s.track_offset + 4}, scenes {s.scene_offset + 1}-{s.scene_offset + 4}"
        if self.mode == "drums":
            return f"notes {self.drum_base}-{self.drum_base + 15}"
        return f"{NOTE_NAMES[self.root]} {SCALES[self.scale][0]}, octave {self.octave}"

    def describe_mode(self):
        return f"{self.mode}: {self.mode_detail()}"

    @property
    def profile(self):
        """The name of the CC mapping in use: the app in front's, if it has one."""
        return self.app if self.app in self.profiles else DEFAULT_PROFILE

    @property
    def mapping(self):
        return self.profiles[self.profile]

    def knob_cc(self, k):
        return self.mapping["knobs"][k]

    def button_cc(self, name):
        return self.mapping["buttons"].get(name, BUTTON_CCS[name])

    def set_app(self, name):
        """The app in front changed (from the menu bar app): its mapping, if it has one."""
        if name != self.app:
            before, self.app = self.profile, name
            if self.profile != before:
                self.announce("MAPPING", self.profile.upper())

    def apply(self, change):
        """A change from the app's Settings window: (name, value...)."""
        name, *values = change
        if name == "knobs":
            profile, knobs = values
            if profile in self.profiles:
                for k, cc in enumerate(knobs):
                    if cc is not None and 0 <= cc <= 127:
                        self.profiles[profile]["knobs"][k] = cc
                        self.knob_sent[k] = None
        elif name == "add_profile" and values[0] not in self.profiles:
            self.profiles[values[0]] = default_mapping()
        elif name == "remove_profile" and values[0] != DEFAULT_PROFILE:
            self.profiles.pop(values[0], None)
        elif name in ("channel", "curve", "kit_style", "pattern_genre") and SETTINGS["bridge"][name](values[0]):
            setattr(self, name, values[0])
        else:
            return
        print(f"settings: {name} {values}")
        self.refresh_pads()
        self.refresh_buttons()

    def public_settings(self):
        """What the Settings window shows."""
        return {"kit_style": self.kit_style, "pattern_genre": self.pattern_genre, "channel": self.channel,
                "curve": self.curve, "profile": self.profile, "app": self.app,
                "profiles": {name: {"knobs": list(m["knobs"])} for name, m in self.profiles.items()}}

    def learn(self, k, step):
        """Encoder turned while knob k+1 is touched: that knob sends another CC, in the front
        app's own mapping (made from the default the first time)."""
        if self.app and self.app not in self.profiles:
            self.profiles[self.app] = {key: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
                                       for key, v in self.mapping.items()}
        knobs = self.mapping["knobs"]
        knobs[k] = min(127, max(0, knobs[k] + step))
        self.knob_sent[k] = None  # the next turn sends its value on the new CC
        print(f"knob {k + 1}: CC {knobs[k]} ({self.profile})")

    def handle(self, ev):
        if ev.kind == "touch" and ev.target.startswith("knob_"):
            k = int(ev.target.split("_")[1])
            (self.knobs_touched.add if ev.action == "press" else self.knobs_touched.discard)(k)
            return
        if ev.kind == "pad":
            self._pad(ev)
        elif ev.kind == "knob":
            self._knob(ev)
        elif ev.kind == "encoder":
            self._encoder(ev)
        elif ev.kind == "button":
            self._button(ev)
        elif ev.kind == "strip" and ev.target == 1:
            self._strip(ev)

    def strip_color(self):
        return STRIP_COLORS[self.strip_mode]

    def _strip(self, ev):
        """Finger 1 on the touch strip: pitch bend (springs back), mod wheel or expression
        (stay put), or Notes: the current scale laid out along the strip, like a harp."""
        mode = self.strip_mode
        if ev.action == "release":
            self.strip_value = None
            if mode == "pitch":
                self._send(0xE0, 0, 64)  # back to the centre
            elif mode == "notes" and self.strip_note is not None:
                self._send(0x80, self.strip_note, 0)
                self.strip_note = None
            self._show_strip(self.strip_levels.get(mode))
            return
        pos = min(1.0, ev.value / mk3.STRIP_RANGE)
        self.strip_value = pos
        if mode == "pitch":
            bend = round(pos * 16383)
            self._send(0xE0, bend & 127, bend >> 7)
        elif mode in STRIP_CCS:
            if mode == "perform" and self.kit_on and self.kit:
                self.kit.cutoff = pos  # the built-in kit's filter
            if round(pos * 127) != round(self.strip_levels.get(mode, -1) * 127):
                self._send(0xB0, STRIP_CCS[mode], round(pos * 127))
            self.strip_levels[mode] = pos
        else:
            note = self._scale_note(min(15, int(pos * 16)))
            if note != self.strip_note and 0 <= note <= 127:
                if self.strip_note is not None:
                    self._send(0x80, self.strip_note, 0)
                self._send(0x90, note, 127 if self.fixed_velocity else 100)
                self.strip_note = note
        self._show_strip(pos)

    def _show_strip(self, pos):
        """Strip lights: Pitch lights from the centre to the finger, Notes just the finger's
        spot, Mod and Perform fill up to the value."""
        n = len(self.device.strip_leds)
        leds = [0] * n
        if pos is not None:
            i = min(n - 1, int(pos * n))
            lit = {"pitch": range(min(i, n // 2), max(i, n // 2) + 1), "notes": [i]}.get(self.strip_mode, range(i + 1))
            for j in lit:
                leds[j] = mk3.led_value(self.strip_color())
        self.device.strip_leds = leds
        self.device.show()

    def handle_midi(self, message):
        """Light pads for notes the DAW sends us, and transport buttons for its mapping
        feedback. Returns True if anything changed."""
        if len(message) < 3:
            return False
        status, number, value = message[0] & 0xF0, message[1], message[2]
        if status == 0x90 and value:
            self.playing.add(number)
        elif status in (0x80, 0x90):
            self.playing.discard(number)
        elif status == 0xB0 and number in (120, 123):  # all sound off / all notes off
            self.playing.clear()
        elif status == 0xB0 and number in self.mapping["buttons"].values():
            name = next(name for name, cc in self.mapping["buttons"].items() if cc == number)
            self.feedback[name] = value > 0
            self.refresh_buttons()
            return True
        else:
            return False
        self.refresh_pads()
        return True

    def release_all(self):
        """Send note-off for every held pad (and the strip's note, the arpeggio's, and centre
        pitch bend), so nothing hangs when we quit or the MK3 is unplugged."""
        for pad in list(self.held):
            self._note_off(pad)
        if self.arp_sounding:
            self._send(0x80, self.arp_sounding[0], 0)
            self.arp_sounding = None
        self.from_loop = True
        for message in self.looper.silence():
            self._send(*message)
        self.from_loop = False
        if self.strip_note is not None:
            self._send(0x80, self.strip_note, 0)
            self.strip_note = None
        if self.strip_value is not None and self.strip_mode == "pitch":
            self._send(0xE0, 0, 64)
        self.strip_value = None

    def refresh_pads(self):
        """Pads are bright while held or played back by the DAW. In keyboard and chord
        modes the rest stay dim to show the layout, with root notes in orange."""
        for pad in range(16):
            if self.song_mode:  # kept loops dim, the one playing (or next) bright
                slot = pad_step(pad)
                if self.song.slots[slot] is None:
                    self.device.set_pad(pad, "blue", bright=False)  # empty: somewhere to keep a loop
                else:
                    bright = slot in (self.song.playing, self.song.queued)
                    self.device.set_pad(pad, mk3.COLORS[slot], bright=bright)
                continue
            if self.mode in ("session", "step"):
                light = None
                if self.surface:
                    light = self.surface.pad_light(pad) if self.mode == "session" else self.surface.step_light(pad)
                self.device.set_pad(pad, *light) if light else self.device.set_pad(pad, None)
                continue
            color, state = self.pad_color(pad), self.pad_state(pad)
            if state == "held":
                self.device.set_pad(pad, color, bright=self.mode != "drums" or self.pad_velocity[pad] >= 64)
            elif state == "playing":
                self.device.set_pad(pad, color)
            elif self.mode != "drums":
                self.device.set_pad(pad, color, bright=False)
            else:
                self.device.set_pad(pad, None)
        self.device.show()

    def refresh_buttons(self):
        for name, mode in MODE_BUTTONS.items():
            self.device.set_button(name, LIGHT_ON if mode == self.mode else 0)
        for name in BUTTON_CCS:
            lit = name in self.buttons_down or self.feedback.get(name)
            self.device.set_button(name, LIGHT_ON if lit else 0)
        self.device.set_button("shift", LIGHT_ON if self.shift else 0)
        self.device.set_button("fixed_vel", LIGHT_ON if self.fixed_velocity else 0)
        self.device.set_button("settings", LIGHT_ON if "settings" in self.buttons_down else LIGHT_DIM)
        self.device.set_button("auto", LIGHT_ON if self.arp else LIGHT_DIM)
        self.device.set_button("file", LIGHT_ON if self.kit_on else LIGHT_DIM)
        self.device.set_button("lock", LIGHT_ON if self.key_lock else LIGHT_DIM)
        self.device.set_button("events", LIGHT_ON if self.game.active else LIGHT_DIM)
        self.device.set_button("arranger", LIGHT_ON if self.song_mode else LIGHT_DIM)
        self.device.set_button("macro", (LIGHT_ON if "macro" in self.buttons_down else LIGHT_DIM) if self.kit_on else 0)
        loop = self.looper.state
        self.device.set_button("pattern", LIGHT_ON if self.looper.title else LIGHT_DIM)
        self.device.set_button("sampling", LIGHT_DIM if loop == "empty" else LIGHT_ON if loop == "playing"
                               else LIGHT_ON if self.loop_blink else 0)
        for name in STRIP_MODES:
            self.device.set_button(name, LIGHT_ON if name == self.strip_mode else 0)
        self.device.set_button("note_repeat", LIGHT_ON if "note_repeat" in self.buttons_down else 0)
        for n, (label, active) in enumerate(self.display_buttons()):
            self.device.set_button(f"display_{n + 1}", LIGHT_ON if active else LIGHT_DIM if label else 0)
        for direction, value in self.encoder_lights().items():
            self.device.set_button(f"encoder_{direction}", value)
        for i, name in enumerate(GROUPS):  # MIDI channels; with Live, the surface shows tracks instead
            self.device.set_button(name, mk3.led_value(mk3.COLORS[2 * i], i == self.channel))
        if self.surface:
            connected = self.surface.active
            self.device.set_button("browser", mk3.led_value("green" if connected else "red", connected))
            self.surface.light_buttons(self.device.set_button)
        self.device.show_buttons()

    # --- display buttons

    def display_buttons(self):
        """What display buttons 1-8 do right now, as 8 x (label, active); label "" = nothing.
        With Live they page the knobs; without, or while Shift is held, they serve the pad
        mode: scales, drum banks, scenes or step sizes."""
        s = self.surface if self.surface and self.surface.active else None
        functions = (s.knob_pages() if s and not self.shift else None) or self._pad_mode_buttons(s)
        return (functions + [("", False)] * 8)[:8]

    def _pad_mode_buttons(self, s):
        if self.mode in ("keyboard", "chords"):
            return [(label, i == self.scale) for i, label in enumerate(SCALE_LABELS)]
        if self.mode == "drums":
            return [(f"{base}-{base + 15}", base == self.drum_base) for base in DRUM_BANKS]
        if self.mode == "session" and s:
            return s.scene_buttons()
        if self.mode == "step" and s:
            return s.step_size_buttons()
        return []

    def press_display(self, n):
        s = self.surface if self.surface and self.surface.active else None
        if s and not self.shift and s.knob_pages():
            s.press_knob_page(n)
        elif self.mode in ("keyboard", "chords") and n < len(SCALES):
            self.scale = n
            print(f"mode: {self.describe_mode()}")
        elif self.mode == "drums" and n < len(DRUM_BANKS):
            self.drum_base = DRUM_BANKS[n]
            print(f"mode: {self.describe_mode()}")
        elif self.mode == "session" and s:
            s.fire_scene(n)
        elif self.mode == "step" and s:
            s.set_step_size(n)

    # --- 4-D encoder lights

    def navigation(self):
        """Directions the 4-D encoder can be tilted to do something in the current mode."""
        s = self.surface if self.surface and self.surface.active else None
        if self.mode == "session":
            if not s:
                return set()
            live = s.live
            moves = {"left": s.track_offset > 0, "right": s.track_offset + 1 < len(live.tracks),
                     "up": s.scene_offset > 0, "down": s.scene_offset + 1 < live.num_scenes}
            return {d for d, possible in moves.items() if possible}
        if self.mode == "step":
            if not s:
                return set()
            return {"up", "down"} | {d for d, possible in (("left", s.step_page > 0),
                                                           ("right", s.step_page < s.num_step_pages() - 1)) if possible}
        if self.mode == "drums":
            return {d for d, base in (("left", self.drum_base - 16), ("right", self.drum_base + 16)) if 0 <= base <= 112}
        return {"up", "down"} | {d for d, octave in (("left", self.octave - 1), ("right", self.octave + 1)) if -2 <= octave <= 8}

    def encoder_lights(self):
        """The encoder's arrows in the mode's colour: dim where a tilt does something, bright
        while tilted, and a flash towards whichever way it was just turned."""
        color = MODE_LED_COLORS[self.mode]
        moves = self.navigation()
        held = self.buttons_down | (self.surface.down if self.surface else set())
        flashing = self.encoder_flash[0] if self.encoder_flash and time.monotonic() < self.encoder_flash[1] else None
        lights = {}
        for direction in ("up", "down", "left", "right"):
            if f"encoder_{direction}" in held or direction == flashing:
                lights[direction] = mk3.led_value(color)
            else:
                lights[direction] = mk3.led_value(color, False) if direction in moves else 0
        return lights

    def flash_encoder(self, step):
        self.encoder_flash = ("right" if step > 0 else "left", time.monotonic() + ENCODER_FLASH)
        self.refresh_buttons()

    def _send(self, *message):
        self.midi_out.send_message([message[0] | self.channel, *message[1:]])
        if not self.from_loop and message[0] in (0x80, 0x90):  # the looper hears what you play
            self.looper.record(0x90 if message[0] == 0x90 and message[2] else 0x80, message[1], message[2],
                               time.monotonic(), drum=self.mode == "drums")
        if self.kit_on and message[0] == 0x90 and message[2]:  # the built-in kit plays it too
            self.ensure_kit().play(message[1], message[2], drum=self.loop_drum if self.from_loop else self.mode == "drums")

    def _play_pads(self, why, leave_song=False):
        """The looper, beats and parts need the pads to play notes: out of Scene or Step mode
        into drums, saying so (and, to record, out of song mode: there the pads keep loops)."""
        if self.mode in ("session", "step") or (leave_song and self.song_mode):
            self.mode = "drums"
            self.song_mode = self.song_mode and not leave_song
            self.announce("PAD MODE", why)

    def ensure_kit(self):
        """The built-in kit, opened the first time it's needed, with any saved samples."""
        if self.kit is None:
            self.kit = mk3_kit.Kit()
            for i, samples in enumerate(mk3_sampler.load()):
                if samples is not None and self.sample_names[i]:
                    self.kit.set_sample(i, samples)
        self.kit.choose(self.kit_style)
        return self.kit

    def announce(self, title, detail=""):
        self.notice = (time.monotonic(), title, detail)
        print(f"{title.lower()}: {detail.lower()}")

    def sample_index(self, pad):
        """The kit's place (0-15) a pad plays in drum mode."""
        return (self.drum_base + pad_step(pad) - BASE_NOTE) % 16

    def sample_the_mac(self):
        """Chop the last two bars of whatever the Mac's playing onto the pads."""
        heard = self.heard() if self.heard else None
        if not heard:
            self.announce("NOTHING HEARD", "PLAY SOMETHING ON THE MAC FIRST")
            return
        tempo, beat_at, source = self.clock()  # Live's beat while it plays, else the music's
        clock = (tempo, beat_at) if source else None
        slices, description = mk3_sampler.chop(*heard, clock=clock)
        if not slices:
            self.announce("NOTHING HEARD", "PLAY SOMETHING ON THE MAC FIRST")
            return
        kit = self.ensure_kit()
        for i, samples in enumerate(slices):
            kit.set_sample(i, samples)
            self.sample_names[i] = f"SLICE {i + 1}"
        kit.play_keys(slices[0])
        self.kit_on, self.mode = True, "drums"
        mk3_sampler.in_background(lambda: [mk3_sampler.save(i, x) for i, x in enumerate(slices)], lambda _: None)
        self.announce("SAMPLED", description)

    def _song_pad(self, slot):
        """A pad in song mode: keep, queue, add to the song, or empty a loop."""
        song = self.song
        if "select" in self.buttons_down:
            song.clear(slot)
            self.announce("EMPTIED", f"PAD {slot + 1}")
        elif song.slots[slot] is None:
            kept = mk3_song.snapshot(self.looper)
            if kept:
                song.keep(slot, kept)
                self.announce("KEPT", f"{kept['title'] or 'THE LOOP'} ON PAD {slot + 1}")
            else:
                self.announce("NOTHING TO KEEP", "MAKE A LOOP FIRST: SAMPLING, PATTERN OR VARIATION")
        elif self.shift:
            song.chain.append(slot)
            self.announce("ADDED TO THE SONG", f"PART {len(song.chain)}: {song.label(slot)}")
        elif self.looper.state in ("playing", "overdub"):
            self.looper.next, song.queued = song.slots[slot], slot
        else:
            self.from_loop = True
            for message in self.looper.restore(song.slots[slot], time.monotonic()):
                self._send(*message)
            self.from_loop = False
            song.playing = slot
        self.refresh_pads()

    def _song_wrap(self):
        """The loop's come round: on to the queued loop, or the song's next part."""
        song = self.song
        if song.queued is not None:
            song.playing, song.queued = song.queued, None
        elif (following := song.next_after(song.playing)) is not None and song.slots[following]:
            self.looper.next, song.playing = song.slots[following], following
        self.refresh_pads()

    def export_song(self):
        """Shift + Arranger: the song (or the loop playing) as a WAV and a MIDI file."""
        sections = self.song.sections(mk3_song.snapshot(self.looper))
        if not sections:
            self.announce("NOTHING TO EXPORT", "MAKE A LOOP OR A SONG FIRST")
            return
        kit = self.ensure_kit()
        style, samples, keys = self.kit_style, list(kit.samples), kit.keys_sample
        self.announce("EXPORTING", f"{len(sections)} PART{'S' if len(sections) > 1 else ''}")
        mk3_sampler.in_background(lambda: mk3_song.export(sections, style, samples, keys),
                                  lambda path: self.announce("EXPORTED", path.name.upper() if path else "NOTHING"))

    def add_part(self, undo=False):
        """Variation: the next part (bass, chords, melody) in the key, over the loop."""
        if undo:
            self.from_loop = True
            for message in self.looper.undo():
                self._send(*message)
            self.from_loop = False
            self.next_part = max(0, self.next_part - 1)
            if self.looper.state == "empty":
                self.progression, self.next_part = None, 0
            return
        if self.looper.state == "empty":
            self.progression, self.next_part = None, 0
        if self.progression is None:
            self.progression = mk3_patterns.PROGRESSIONS[int(time.monotonic() * 1000) % len(mk3_patterns.PROGRESSIONS)]
        kind = mk3_patterns.PARTS[self.next_part % len(mk3_patterns.PARTS)]
        self.next_part += 1
        steps = SCALES[self.scale][1]
        if len(steps) != 7:  # the parts need a 7-note scale: the pentatonics and blues take major or minor
            steps = SCALES[1 if self.scale in (4, 6) else 0][1]
        hits = mk3_patterns.part(kind, self.root, steps, self.progression)
        self.from_loop = True
        for message in self.looper.add(hits, 60 / self.tempo(), time.monotonic(), kind.upper()):
            self._send(*message)
        self.from_loop = False
        if not (self.surface and self.surface.active):
            self.kit_on = True
        names = " ".join(chord_name([mk3_patterns.scale_note(d + t, self.root, steps, 4) for t in (0, 2, 4)])
                         for d in self.progression)
        self.announce(f"+ {kind.upper()}", f"{NOTE_NAMES[self.root]} {SCALES[self.scale][0].upper()}  /  {names}")

    def clear_samples(self):
        kit = self.ensure_kit()
        for i in range(16):
            kit.set_sample(i, None)
        self.sample_names = [None] * 16
        mk3_sampler.in_background(mk3_sampler.forget, lambda _: None)
        self.announce("SAMPLES CLEARED", f"BACK TO THE {self.kit_style} KIT")

    def _finish_take(self):
        """Select (or the pad) let go: the recording goes on its pad."""
        pad, self.recording_pad = self.recording_pad, None
        take = self.recorder.stop()
        if take is None:
            self.announce("NOTHING RECORDED", self.recorder.error or "THE INPUT WAS SILENT")
            return
        i = self.sample_index(pad)
        kit = self.ensure_kit()
        kit.set_sample(i, take)
        kit.play_keys(take)
        self.sample_names[i] = f"REC {i + 1}"
        self.kit_on = True
        mk3_sampler.in_background(lambda: mk3_sampler.save(i, take), lambda _: None)
        self.announce("RECORDED", f"{len(take) / mk3_kit.RATE:.1f} S ONTO PAD {i + 1}")

    def close_kit(self):
        if self.bounce_start:
            self._bounce()  # finish the file
        if self.kit:
            self.kit.close()
            self.kit = None

    def _bounce(self):
        """Start bouncing the built-in kit to a WAV, or finish the one going."""
        self.ensure_kit()
        if self.bounce_start is None:
            self.kit.start_bounce()
            self.bounce_start = time.monotonic()
            print("bouncing the kit to a file...")
        else:
            path = self.kit.stop_bounce()
            self.bounce_start = None
            print(f"bounced to {path}" if path else "nothing to bounce")

    def _pad(self, ev):
        pad = ev.target
        if self.song_mode:
            if ev.action == "hit":
                self._song_pad(pad_step(pad))
            return
        if "select" in self.buttons_down and ev.action == "hit" and self.recording_pad is None:
            self.recording_pad = pad  # Select + pad: record onto it from the input
            self.recorder.start()
            self.announce("RECORDING", f"ONTO PAD {self.sample_index(pad) + 1}  /  LET GO TO STOP")
            return
        if pad == self.recording_pad:
            if ev.action == "release":
                self._finish_take()
            return
        if self.game.active:  # the pads are the game's
            if ev.action == "hit" and not self.game.restart_if_over(time.monotonic()):
                self.game.hit(pad, time.monotonic())
            return
        if ev.action == "hit":
            if pad in self.held:
                self._note_off(pad)
            vel = self.velocity(ev.value)
            notes = self.pad_notes(pad)
            if self.arp:  # the arpeggiator plays them, one at a time
                self.arp_order = [n for n in self.arp_order if n not in notes] + notes
            else:
                for note in notes:
                    self._send(0x90, note, vel)
            self.held[pad] = notes
            self.pad_velocity[pad] = vel
            if self.mode == "drums" and self.kit_on and self.kit and self.kit.samples[self.sample_index(pad)] is not None:
                self.kit.play_keys(self.kit.samples[self.sample_index(pad)])  # Keyboard plays it next
            self.pressure[pad] = 0
            if notes:
                self.last_hit = (pad, notes, vel, self.note_label(notes))
                print(f"note on  {format_notes(notes)}  vel {vel:3}  (pad {pad}, raw {ev.value})")
            self.refresh_pads()
        elif ev.action == "release" and pad in self.held:
            self._note_off(pad)
        elif ev.action == "pressure" and pad in self.held:
            self.pressure[pad] = ev.value
            if not self.aftertouch:
                return
            value = ev.value >> 5
            if value != self.pressure_sent.get(pad):
                for note in self.held[pad]:
                    self._send(0xA0, note, value)
                self.pressure_sent[pad] = value

    def _note_off(self, pad):
        notes = self.held.pop(pad)
        self.pressure_sent.pop(pad, None)
        self.pressure[pad] = 0
        if self.arp:  # only the arpeggio's note is sounding
            self.arp_order = [n for n in self.arp_order if n not in notes]
            if self.arp_sounding and self.arp_sounding[1] == pad and not self.held:
                self._send(0x80, self.arp_sounding[0], 0)
                self.arp_sounding = None
            notes = []
        for note in notes:
            self._send(0x80, note, 0)
        if notes:
            print(f"note off {format_notes(notes)}")
        self.refresh_pads()

    def _button(self, ev):
        name, down = ev.target, ev.action == "press"
        if down:
            self.buttons_down.add(name)
        else:
            self.buttons_down.discard(name)
        if name == "shift":
            self.shift = down
        elif name == "note_repeat":
            pass  # held: tick() does the repeating
        elif name == "auto":  # on letting go, unless the encoder was turned to set the rate
            if down:
                self.auto_turned = False
            elif not self.auto_turned:
                if self.shift:
                    self.arp_pattern, self.arp_step = (self.arp_pattern + 1) % len(ARP_PATTERNS), 0
                else:
                    self._set_arp(not self.arp)
                print(f"arpeggiator {self.arp_label().lower() if self.arp else 'off'}")
        elif down and name == "sampling":
            self._play_pads("THE LOOPER RECORDS WHAT THE PADS PLAY", leave_song=True)
            for message in self.looper.press(time.monotonic(), self.tempo(), shift=self.shift):
                self.from_loop = True
                self._send(*message)
                self.from_loop = False
                self.playing.discard(message[1])
            print(f"looper: {self.looper.state}, {round(self.looper.beats)} beats, {len(self.looper.layers)} layers")
        elif down and name == "pattern":  # a fresh beat in the looper (Shift: the next genre)
            self._play_pads("THE BEAT PLAYS ON THE PADS")
            genres = list(mk3_patterns.GENRES)
            if self.shift:
                self.pattern_genre = genres[(genres.index(self.pattern_genre) + 1) % len(genres)]
            self.from_loop = True
            for message in self.looper.load(mk3_patterns.generate(self.pattern_genre), 60 / self.tempo(),
                                            time.monotonic(), self.pattern_genre):
                self._send(*message)
            self.from_loop = False
            if not (self.surface and self.surface.active):
                self.kit_on = True  # with no DAW, something has to play it
            print(f"beat: {self.pattern_genre} at {self.tempo():.0f} BPM")
        elif down and name == "file":  # the built-in kit (Shift: the next one)
            if self.shift:
                self.kit_style = mk3_kit.KITS[(mk3_kit.KITS.index(self.kit_style) + 1) % len(mk3_kit.KITS)]
                self.kit_on = True
            else:
                self.kit_on = not self.kit_on
            print(f"built-in kit: {self.kit_style if self.kit_on else 'off'}")
        elif down and name == "variation":  # a part in key on the looper (Shift: take one off)
            self._play_pads("THE PARTS PLAY ON THE PADS")
            self.add_part(undo=self.shift)
        elif down and name == "arranger":
            if "select" in self.buttons_down:
                self.song.chain = []
                self.announce("SONG EMPTIED", "THE LOOPS ARE STILL ON THE PADS")
            elif self.shift:
                self.export_song()
            else:
                self.song_mode = not self.song_mode
                kept = sum(1 for slot in self.song.slots if slot)
                if self.song_mode:
                    self.announce("SONG MODE", f"{kept} LOOPS KEPT  /  HIT AN EMPTY PAD TO KEEP THE LOOP PLAYING"
                                  if kept or self.looper.state != "empty" else "MAKE A LOOP FIRST: PATTERN, VARIATION OR SAMPLING")
                else:
                    print("song mode off")
        elif down and name == "browser":  # sample the Mac (Shift: back to the drums)
            self.clear_samples() if self.shift else self.sample_the_mac()
        elif not down and name == "select" and self.recording_pad is not None:
            self._finish_take()
        elif down and name == "events":  # the memory game, on or off
            if self.game.active:
                self.game.stop()
            else:
                self.release_all()
                self.game.start(time.monotonic())
            print(f"memory game {'on' if self.game.active else 'off'}")
        elif down and name == "lock":
            self.key_lock = not self.key_lock
            self.next_key_check = 0.0
            print(f"key lock {'on' if self.key_lock else 'off'}")
        elif down and name == "settings":  # the next theme (Shift: the one before)
            names = list(THEMES)
            self.theme = names[(names.index(self.theme) + (-1 if self.shift else 1)) % len(names)]
            print(f"theme: {self.theme}")
        elif down and name == "fixed_vel":
            self.fixed_velocity = not self.fixed_velocity
            print(f"fixed velocity {'on' if self.fixed_velocity else 'off'}")
        elif down and name in STRIP_MODES:
            self.strip_mode = name
            self._show_strip(self.strip_levels.get(name))
            print(f"touch strip: {name}")
        elif down and self.shift and name in REMOTE and not (self.surface and self.surface.active):
            mk3_nowplaying.control(REMOTE[name])
            print(f"music: {REMOTE[name]}")
        elif down and name == "rec" and self.shift and self.kit_on and not (self.surface and self.surface.active):
            self._bounce()
        elif name == "macro":  # held: the built-in kit stutters
            if self.kit:
                if down and self.kit_on:
                    self.kit.start_stutter(60 / self.tempo() / (4 if self.shift else 2))
                else:
                    self.kit.stop_stutter()
        elif name in BUTTON_CCS:
            self._cc(self.button_cc(name), 127 if down else 0)
        elif down and name in MODE_BUTTONS:
            mode = MODE_BUTTONS[name]
            if mode == self.mode and mode != "drums":  # same button again: next scale
                self.scale = (self.scale + 1) % len(SCALES)
            self.mode = mode
            print(f"mode: {self.describe_mode()}")
        elif down and name in ("arrow_left", "arrow_right", "encoder_left", "encoder_right"):
            step = 1 if name.endswith("right") else -1
            if self.mode == "drums":
                base = self.drum_base + 16 * step
                if 0 <= base <= 112:  # keep all 16 pads within MIDI's 0-127
                    self.drum_base = base
            elif self.shift:
                self.root = (self.root + step) % 12
            else:
                self.octave = min(8, max(-2, self.octave + step))
            print(f"mode: {self.describe_mode()}")
        elif down and name in ("encoder_up", "encoder_down") and self.mode in ("keyboard", "chords"):
            self.root = (self.root + (1 if name == "encoder_up" else -1)) % 12
            print(f"mode: {self.describe_mode()}")
        elif down and name.startswith("display_"):
            self.press_display(int(name.split("_")[1]) - 1)
        elif down and name in GROUPS and not (self.surface and self.surface.active):
            self.channel = GROUPS.index(name)  # without Live, the group buttons pick the MIDI channel
            print(f"MIDI channel {self.channel + 1}")
        elif not name.startswith(("encoder_", "group_")):
            return
        self.refresh_pads()
        self.refresh_buttons()

    def _set_arp(self, on):
        """Turn the arpeggiator on or off; held pads carry on in the new way."""
        for pad in list(self.held):
            self._note_off(pad)  # silence what's held either way; the pads play again when hit
        if self.arp_sounding:
            self._send(0x80, self.arp_sounding[0], 0)
        self.arp, self.arp_sounding, self.arp_due, self.arp_step, self.arp_order = on, None, None, 0, []

    def _knob(self, ev):
        k = ev.target - 1
        scale = 127 / KNOB_UNITS_PER_RANGE / (FINE_DIVISOR if self.shift else 1)
        self.knob_levels[k] = min(127.0, max(0.0, self.knob_levels[k] + ev.value * scale))
        value = round(self.knob_levels[k])
        if value != self.knob_sent[k]:
            self._cc(self.knob_cc(k), value)
            self.knob_sent[k] = value
        self.show_level(value, mk3.COLORS[2 * k])

    def _encoder(self, ev):
        if self.knobs_touched:  # MIDI learn: the touched knob's CC
            self.learn(min(self.knobs_touched) - 1, ev.value)
            return
        if "volume" in self.buttons_down and not (self.surface and self.surface.active):
            mk3_nowplaying.change_volume(3 * ev.value)  # the Mac's volume
            return
        if "auto" in self.buttons_down:
            self.auto_turned = True
            self.arp_rate = min(len(REPEAT_RATES) - 1, max(0, self.arp_rate + ev.value))
            print(f"arpeggiator {REPEAT_RATES[self.arp_rate][0]}")
            return
        if "note_repeat" in self.buttons_down:
            self.repeat_rate = min(len(REPEAT_RATES) - 1, max(0, self.repeat_rate + ev.value))
            print(f"note repeat {REPEAT_RATES[self.repeat_rate][0]}")
            return
        step = 1 if self.shift else ENCODER_STEP
        value = min(127, max(0, self.encoder_value + ev.value * step))
        if value != self.encoder_value:
            self.encoder_value = value
            self._cc(self.mapping["encoder"], value)

    def _cc(self, cc, value):
        self._send(0xB0, cc, value)
        print(f"cc {cc:3} = {value:3}")

    def show_level(self, value, color):
        """Show a 0-127 value as a bar on the touch strip."""
        lit = round(value / 127 * len(self.device.strip_leds))
        self.device.strip_leds = [mk3.led_value(color) if i < lit else 0
                                  for i in range(len(self.device.strip_leds))]
        self.device.show()


SETTINGS_FILE = Path(__file__).with_name("mk3_settings.json")
SAVE_EVERY = 2.0  # seconds between checks for changed settings
SETTINGS = {  # what's remembered between runs, and how to check a loaded value is usable
    "bridge": {
        "mode": lambda v: v in MODE_BUTTONS.values(),
        "scale": lambda v: v in range(len(SCALES)),
        "root": lambda v: v in range(12),
        "octave": lambda v: v in range(-2, 9),
        "drum_base": lambda v: v in DRUM_BANKS,
        "strip_mode": lambda v: v in STRIP_MODES,
        "strip_levels": lambda v: isinstance(v, dict),
        "fixed_velocity": lambda v: isinstance(v, bool),
        "repeat_rate": lambda v: v in range(len(REPEAT_RATES)),
        "channel": lambda v: v in range(16),
        "curve": lambda v: isinstance(v, (int, float)) and 0.1 <= v <= 1.0,
        "knob_levels": lambda v: isinstance(v, list) and len(v) == 8,
        "knob_sent": lambda v: isinstance(v, list) and len(v) == 8,
        "encoder_value": lambda v: v in range(128),
        "theme": lambda v: v in THEMES,
        "arp": lambda v: isinstance(v, bool),
        "kit_on": lambda v: isinstance(v, bool),
        "key_lock": lambda v: isinstance(v, bool),
        "pattern_genre": lambda v: v in mk3_patterns.GENRES,
        "game_best": lambda v: isinstance(v, int) and v >= 0,
        "sample_names": lambda v: isinstance(v, list) and len(v) == 16,
        "profiles": lambda v: isinstance(v, dict) and DEFAULT_PROFILE in v,
        "kit_style": lambda v: v in mk3_kit.KITS,
        "arp_pattern": lambda v: v in range(len(ARP_PATTERNS)),
        "arp_rate": lambda v: v in range(len(REPEAT_RATES)),
    },
    "surface": {
        "knob_mode": lambda v: v in mk3_live.KNOB_MODE_BUTTONS.values(),
        "mixer_page": lambda v: v in ("volume", "panning"),
        "follow": lambda v: isinstance(v, bool),
        "step_note": lambda v: v in range(128),
        "step_size_index": lambda v: v in range(len(mk3_live.STEP_SIZES)),
    },
}


def settings_snapshot(bridge):
    objects = {"bridge": bridge, "surface": bridge.surface}
    return {part: {name: getattr(objects[part], name) for name in names}
            for part, names in SETTINGS.items() if objects[part]}


def load_settings(bridge):
    """Restore what was remembered last time; skip anything missing or out of range."""
    try:
        saved = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return
    objects = {"bridge": bridge, "surface": bridge.surface}
    for part, checks in SETTINGS.items():
        for name, ok in checks.items():
            value = saved.get(part, {}).get(name)
            if objects[part] and value is not None and ok(value):
                setattr(objects[part], name, value)


def save_settings(snapshot):
    temporary = SETTINGS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, indent=2))
    temporary.replace(SETTINGS_FILE)  # all at once, so a crash can't leave half a file


PRESENCE_EVERY = 1.0  # seconds between checks that the MK3 is still plugged in
PORT_LOOK = 2.0       # seconds between looks for a LoopbackPort
COREMIDI_WAIT = 0.5   # seconds between checks that macOS's MIDI service will take us


def coremidi_ready():
    """Whether CoreMIDI will let us make a MIDI client right now. Just after an app using
    MIDI quits, it sometimes won't for a moment, and python-rtmidi then aborts the whole
    process rather than raising; so ask it directly first (True where there's no CoreMIDI)."""
    try:
        coremidi = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreMIDI"))
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
    except (OSError, TypeError):
        return True
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    coremidi.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    coremidi.MIDIClientCreate.restype = ctypes.c_int32
    coremidi.MIDIClientDispose.argtypes = [ctypes.c_uint32]
    name = cf.CFStringCreateWithCString(None, b"OG Control check", 0x08000100)  # UTF-8
    client = ctypes.c_uint32(0)
    status = coremidi.MIDIClientCreate(name, None, None, ctypes.byref(client))
    cf.CFRelease(name)
    if status == 0:
        coremidi.MIDIClientDispose(client)
    return status == 0


def wait_for_coremidi(stop=None):
    """Wait until CoreMIDI takes a client (see coremidi_ready). False if `stop` was set first."""
    told = False
    while not coremidi_ready():
        if not told:
            print("Waiting for macOS's MIDI service...")
            told = True
        if stop and stop.wait(COREMIDI_WAIT):
            return False
        if not stop:
            time.sleep(COREMIDI_WAIT)
    return True


class LoopbackPort:
    """A MIDI port on Windows, which can't make virtual ones: an existing loopback port of
    this name (made in loopMIDI or the like), if there is one, looked for again every
    PORT_LOOK seconds, so it can be made while the app runs. Until then MIDI just goes
    nowhere. Windows adds a number to a port's name, "OG Control 1", and whatever goes into a
    loopback port comes back out of it to everyone, so going both ways takes two ports."""

    def __init__(self, kind, name):
        self.kind, self.name = kind, name
        self.port = None
        self.next_look = 0.0

    def ready(self):
        if self.port is None and time.monotonic() >= self.next_look:
            self.next_look = time.monotonic() + PORT_LOOK
            port = self.kind()
            for number, name in enumerate(port.get_ports()):
                if re.fullmatch(re.escape(self.name) + r"( \d+)?", name):
                    port.open_port(number)
                    self.port = port
                    print(f'MIDI port "{name}" open')
                    break
        return self.port is not None

    def send_message(self, message):
        if self.ready():
            try:
                self.port.send_message(message)
            except (rtmidi.RtMidiError, SystemError):  # its port was removed
                self.close_port()

    def get_message(self):
        if self.ready():
            try:
                return self.port.get_message()
            except (rtmidi.RtMidiError, SystemError):
                self.close_port()
        return None

    def close_port(self):
        if self.port is not None:
            self.port.close_port()
            self.port = None


def open_ports():
    """The MIDI ports to the DAW and back: (out, in)."""
    if mk3_platform.WINDOWS:
        return LoopbackPort(rtmidi.MidiOut, PORT_NAME), LoopbackPort(rtmidi.MidiIn, RETURN_PORT_NAME)
    midi_out = rtmidi.MidiOut()
    midi_out.open_virtual_port(PORT_NAME)
    midi_in = rtmidi.MidiIn()
    midi_in.open_virtual_port(PORT_NAME)
    return midi_out, midi_in


def say_waiting():
    print("Waiting for the Maschine MK3: plug it in (and close Native Instruments software)...")


def reconnect(bridge, stop=None):
    """The MK3 has gone: release held notes, wait for it to come back, carry on.
    Returns the new device, or None if `stop` was set while waiting."""
    print("Maschine MK3 unplugged: held notes released; waiting for it to come back...")
    bridge.release_all()  # the MIDI note-offs still go out; the lights just stay dark
    device = mk3.connect(wait=True, stop=stop, on_wait=say_waiting)
    if device is None:
        return None
    bridge.device = bridge.game.device = device
    print("Maschine MK3 is back")
    bridge.refresh_pads()
    bridge.refresh_buttons()
    return device


def main():
    parser = argparse.ArgumentParser(description="Use the Maschine MK3 as a MIDI controller.")
    parser.add_argument("--channel", type=int, choices=range(1, 17), metavar="1-16",
                        help="MIDI channel (default: the last one used, at first 1)")
    parser.add_argument("--curve", type=float, default=0.5,
                        help="velocity curve: 1 = linear, lower makes soft hits louder (default 0.5)")
    parser.add_argument("--aftertouch", action="store_true",
                        help="send pad pressure as polyphonic aftertouch")
    parser.add_argument("--no-sound", action="store_true", help="play the startup light show without its sound")
    parser.add_argument("--no-idle-show", action="store_true",
                        help=f"don't loop the light show after {mk3_lightshow.IDLE_AFTER:.0f} s untouched")
    parser.add_argument("--no-music", action="store_true", help="don't dance the lights to music the Mac plays")
    parser.add_argument("--no-ripples", action="store_true", help="don't send ripples across the lights on pad hits")
    args = parser.parse_args()
    show_options = {"sound": not args.no_sound, "idle_after": None if args.no_idle_show else mk3_lightshow.IDLE_AFTER,
                    "music": not args.no_music, "ripples": not args.no_ripples}

    # Closing the terminal should clean up like Ctrl+C does: note-offs, lights and screens off.
    if hasattr(signal, "SIGHUP"):  # not on Windows
        signal.signal(signal.SIGHUP, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        run(args.channel, args.curve, args.aftertouch, show_options=show_options)
    except KeyboardInterrupt:
        print()


def run(channel=None, curve=0.5, aftertouch=False, stop=None, status=None, mirror=None,
        show_options=None, show_now=None):
    """The bridge, until `stop` (a threading.Event) is set or Ctrl+C. `status`, a dict if
    given, is kept up to date: mk3 (connected), live (connected), mode (a description).
    `mirror`, if given, gets every frame drawn for the screens (see Dashboard).
    `show_options` are the light show's (see LightShow), and setting `show_now` (an Event)
    plays it, with its sound."""
    stop = stop or threading.Event()
    status = status if status is not None else {}
    status.update(mk3=False, live=False, mode="")
    if show_options is None:
        show_options = {"sound": True, "idle_after": mk3_lightshow.IDLE_AFTER, "music": True, "ripples": True}
    device = mk3.connect(wait=True, stop=stop, on_wait=say_waiting)
    if device is None:
        return
    status["mk3"] = True
    show = mk3_lightshow.LightShow(device, show_options)
    ripples = mk3_fx.HitLights(device, show_options)
    if not wait_for_coremidi(stop):
        device.close()
        return
    midi_out, midi_in = open_ports()
    status["midi"] = midi_out
    bridge = MidiBridge(device, midi_out, 0, curve, aftertouch)
    try:
        live = mk3_live.Live()
        bridge.surface = mk3_live.LiveSurface(live, bridge)
    except OSError as e:
        live = None
        print(f"Can't listen for Ableton on UDP {mk3_live.RECEIVE_PORT} ({e}); MIDI only.")
    load_settings(bridge)
    if channel:
        bridge.channel = channel - 1
    saved, next_save = settings_snapshot(bridge), time.monotonic() + SAVE_EVERY
    try:
        screens = mk3_screens.Screens()
        status["screens"] = True
    except (OSError, ValueError, NotImplementedError) as e:  # no driver, or no USB library: not an OSError
        screens = mk3_screens.NoScreens() if mirror else None
        status["screens"] = False
        print(f"Screens unavailable ({e}); carrying on without them.")
    dashboard = screens and Dashboard(screens, bridge, KNOB_CCS, ENCODER_CC, bridge.surface, mirror)
    if dashboard:
        dashboard.groove = show.groove  # the screens dance along with the lights...
        show.power_up = dashboard.power_up  # ...or power on in time with the built-in show
    song = mk3_nowplaying.NowPlaying()
    bridge.song_key = lambda: show.listener.key() if show.listener else None  # Key Lock
    bridge.heard = lambda: show.listener.heard() if show.listener else None  # Sample the Mac
    bridge.music_clock = lambda: show.listener.clock() if show.listener and not show.playing else None  # Jam Sync
    if dashboard:
        dashboard.now_playing = lambda: song.track
    print(f'Sending MIDI on "{PORT_NAME}", channel {bridge.channel + 1}, {bridge.describe_mode()}.')
    try:
        # the bridge's lights wait underneath until it ends; the screens power on meanwhile
        show.start(time.monotonic(), sound=True, screens=False)
        bridge.refresh_pads()
        bridge.refresh_buttons()
        next_check = time.monotonic() + PRESENCE_EVERY
        theme_seen = None
        next_publish = 0.0
        while not stop.is_set():
            status.update(mk3=device.connected, live=bool(live and live.connected), mode=bridge.describe_mode())
            try:
                for ev in device.poll(timeout_ms=2 if bridge.timing() else 10):
                    if ev.kind != "status":
                        show.activity(time.monotonic())
                    if ev.kind == "pad" and ev.action == "hit":
                        ripples.hit(ev.target, bridge.pad_color(ev.target), bridge.velocity(ev.value) / 127,
                                    time.monotonic())
                    if ev.kind == "encoder":
                        bridge.flash_encoder(ev.value)
                    if not (bridge.surface and bridge.surface.handle(ev)):
                        bridge.handle(ev)
                    if dashboard:
                        dashboard.handle(ev)
                for pad, vel in bridge.tick():
                    ripples.hit(pad, bridge.pad_color(pad), vel / 127, time.monotonic())
                    if dashboard:
                        dashboard.retrigger(pad, vel)
                while message := midi_in.get_message():
                    if message[0][0] & 0xF0 == 0x90 and message[0][2:3] != [0]:  # a note from the DAW
                        show.activity(time.monotonic())
                    if bridge.handle_midi(message[0]) and dashboard:
                        dashboard.midi(message[0])
                if live:
                    changes = live.poll()
                    if bridge.surface.update(changes):
                        bridge.refresh_pads()
                        bridge.refresh_buttons()
                    if changes and dashboard:
                        dashboard.live_changed(changes)
                while show_options.get("requests"):  # from the app's Settings window
                    bridge.apply(show_options["requests"].pop(0))
                if show_options.get("front_app"):
                    bridge.set_app(show_options["front_app"])
                if time.monotonic() > next_publish:
                    next_publish = time.monotonic() + 0.5
                    status["settings"] = bridge.public_settings()
                if show_options.get("theme") != theme_seen and show_options.get("theme") in THEMES:
                    bridge.theme = show_options["theme"]  # chosen in the app's menu
                show_options["theme"] = theme_seen = bridge.theme
                if show_now and show_now.is_set():
                    show_now.clear()
                    show.start(time.monotonic(), sound=True)
                show.step(time.monotonic(), busy=bool(live and live.connected and live.playing) or bridge.game.active)
                song.wanted = show.dancing  # the song, for the screens
                if show.playing or bridge.game.active:
                    ripples.cancel()  # the show (or the game) has the lights
                else:
                    ripples.step(time.monotonic())
                if time.monotonic() > next_check:
                    next_check = time.monotonic() + PRESENCE_EVERY
                    if not mk3.present():
                        device.connected = False
                        raise OSError("Maschine MK3 unplugged")
            except OSError:
                if device.connected:
                    raise  # something else went wrong
                status["mk3"] = False
                show.stop(time.monotonic())
                ripples.cancel()
                device = show.device = ripples.device = reconnect(bridge, stop) or device
            if time.monotonic() > next_save:
                next_save = time.monotonic() + SAVE_EVERY
                if (snapshot := settings_snapshot(bridge)) != saved:
                    save_settings(snapshot)
                    saved = snapshot
    finally:
        status.update(mk3=False, live=False)
        bridge.release_all()
        save_settings(settings_snapshot(bridge))
        show.stop(time.monotonic())
        show.close()
        song.close()
        bridge.close_kit()
        device.close()
        if dashboard:
            dashboard.close()
        midi_in.close_port()
        midi_out.close_port()


if __name__ == "__main__":
    main()
