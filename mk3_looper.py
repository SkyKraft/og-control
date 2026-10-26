"""A looper on the Sampling button: record what you play on the pads, and it plays back
round and round in time while you play over it.

Sampling: record; again: the loop's length is set (to whole bars at the tempo, or a
beat or two for something very short) and it
plays; again: overdub a layer on top; again: back to just playing. Shift + Sampling takes
the last layer off (all of them: the looper's empty again). It records notes, so what it
plays back goes out as MIDI (and through the built-in kit) like your playing. Pattern
loads a made-up beat into it (mk3_patterns) to play over.
"""
import math
from typing import NamedTuple

MIN_BEATS = 1


class Note(NamedTuple):
    time: float     # seconds into the loop
    status: int     # 0x90 note on, 0x80 note off
    note: int
    velocity: int
    drum: bool = True  # played in drum mode (the built-in kit plays it as a drum, not its synth)


class Looper:
    def __init__(self):
        self.state = "empty"      # empty, recording, playing, overdub
        self.layers = []          # each a list of Notes
        self.length = 0.0         # seconds
        self.start = 0.0          # when the loop's (or the recording's) time 0 was
        self.position = 0.0       # how far into the loop playback has got
        self.sounding = set()     # notes the playback has on
        self.pending = []         # overdubbed this time round: they join the layer next time
        self.beat = 0.5           # seconds, at the tempo when Sampling was last pressed
        self.title = ""           # a loaded beat's name
        self.next = None          # a snapshot (mk3_song) to move to when the loop comes round
        self.on_wrap = None       # called each time the loop comes round, before moving on

    @property
    def beats(self):
        return self.length / self.beat if self.length else 0

    def press(self, now, tempo, shift=False):
        """Sampling pressed. Returns the notes to send (offs, when a layer comes off)."""
        self.beat = 60 / tempo
        if shift:
            return self.undo()
        if self.state == "empty":
            self.layers, self.state, self.start, self.title = [[]], "recording", now, ""
        elif self.state == "recording":
            beats = (now - self.start) / self.beat
            beats = 4 * max(1, round(beats / 4)) if beats >= 3 else max(MIN_BEATS, round(beats))  # whole bars
            self.length = beats * self.beat
            self._close(self.layers[-1], self.length)
            self.state, self.start, self.position = "playing", now, -1e-9  # so a note right at 0 plays
        elif self.state == "playing":
            self.layers.append([])
            self.state = "overdub"
        elif self.state == "overdub":
            self.layers[-1] += self.pending
            self.pending = []
            self._close(self.layers[-1], self.length)
            self.state = "playing"
        return []

    def undo(self):
        """Take the last layer off; with none left, the looper's empty."""
        offs = self.silence()
        self.pending = []
        if self.layers:
            self.layers.pop()
        if not self.layers or self.state == "recording":
            self.layers, self.state, self.length, self.title = [], "empty", 0.0, ""
        elif self.state == "overdub":
            self.state = "playing"
        return offs

    def load(self, hits, beat, now, title=""):
        """Replace everything with a beat (mk3_patterns.Hits, `beat` seconds a beat) and play
        it, in whole bars. Returns the notes to send (offs for what was playing)."""
        offs = self.silence()
        self.beat, self.title = beat, title
        self.length = max(4, 4 * -(-max(h.beat for h in hits) // 4) if hits else 4) * beat
        self.layers, self.pending = [self._layer(hits)], []
        self.state, self.start, self.position = "playing", now, -1e-9
        return offs

    def add(self, hits, beat, now, title=""):
        """Add a layer of Hits (a bassline, say) on top of what's playing, or play it on its
        own if nothing is. Shift + Sampling takes it off again."""
        if self.state not in ("playing", "overdub"):
            return self.load(hits, beat, now, title)
        self.layers.append(self._layer(hits))
        return []

    def _layer(self, hits):
        layer = []
        for h in hits:
            start = h.beat * self.beat
            layer += [Note(start, 0x90, h.note, h.velocity, h.drum),
                      Note(start + h.length * self.beat, 0x80, h.note, 0, h.drum)]
        self._close(layer, self.length)
        return layer

    def restore(self, snapshot, now):
        """Play a kept loop (mk3_song.snapshot) from now. Returns notes to send (offs)."""
        offs = self.silence()
        self.layers = [list(layer) for layer in snapshot["layers"]]
        self.length, self.beat, self.title = snapshot["length"], snapshot["beat"], snapshot["title"]
        self.pending, self.next = [], None
        self.state, self.start, self.position = "playing", now, -1e-9
        return offs

    def silence(self):
        offs = [(0x80, note, 0) for note in sorted(self.sounding)]
        self.sounding.clear()
        return offs

    def record(self, status, note, velocity, now, drum=True):
        """A note you played: kept, if it's recording or overdubbing."""
        if self.state == "recording":
            self.layers[-1].append(Note(now - self.start, status, note, velocity, drum))
        elif self.state == "overdub":  # it plays from next time round, not straight back
            self.pending.append(Note(self._loop_time(now), status, note, velocity, drum))

    def _loop_time(self, now):
        return (now - self.start) % self.length

    @staticmethod
    def _close(layer, length):
        """End notes still held when the layer stops (at the loop's end), and fold anything
        recorded past the end back to the start."""
        held = {}
        for n in layer:
            if n.status == 0x90:
                held[n.note] = n
            else:
                held.pop(n.note, None)
        layer[:] = sorted(n._replace(time=n.time % length) for n in layer)
        layer.extend(Note(length - 1e-3, 0x80, note, 0, n.drum) for note, n in held.items())

    def tick(self, now):
        """The notes due since the last tick, as (status, note, velocity, drum?) to send."""
        if self.state not in ("playing", "overdub") or not self.length:
            return []
        position = (now - self.start) % self.length
        moved = []
        if position < self.position:  # round again
            if self.on_wrap:
                self.on_wrap()
            if self.next and self.state == "playing":  # on to the next loop, from its start
                next_up, wrapped_at = self.next, now - position
                moved = self.restore(next_up, wrapped_at)
                moved = [(status, note, vel, True) for status, note, vel in moved]
                position = (now - self.start) % self.length
        due = []
        wrapped = position < self.position
        if wrapped and self.pending:  # round again: this time's overdub joins in
            self.layers[-1] += self.pending
            self.layers[-1].sort()
            self.pending = []
        for layer in self.layers:
            for n in layer:
                if (self.position < n.time <= position) if not wrapped else (n.time > self.position or n.time <= position):
                    due.append((n.time if n.time > self.position else n.time + self.length, n))
        self.position = position
        messages = moved
        for _, n in sorted(due):
            if n.status == 0x90:
                if n.note in self.sounding:
                    messages.append((0x80, n.note, 0, n.drum))
                self.sounding.add(n.note)
            elif n.note in self.sounding:
                self.sounding.discard(n.note)
            else:
                continue
            messages.append((n.status, n.note, n.velocity, n.drum))
        return messages

    def describe(self, now):
        """For the screens: LOOP REC 3.2 s, LOOP 4 BEATS, OVERDUB..."""
        if self.state == "recording":
            return f"LOOP REC {now - self.start:.1f}S"
        if self.state == "overdub":
            return f"OVERDUB {len(self.layers)}"
        if self.state == "playing":
            beat = math.floor((now - self.start) % self.length / self.beat) + 1
            return f"{self.title or 'LOOP'} {beat}/{round(self.beats)}"
        return ""
