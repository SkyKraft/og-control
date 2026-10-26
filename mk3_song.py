"""Song mode (Arranger): the pads hold up to 16 loops, the looper plays one after another
as a song, and the song can be exported as a WAV (through the built-in kit) and a MIDI file.

In song mode: hit an empty pad to keep what the looper's playing there; hit a kept one and
the looper moves to it when the current loop comes round; Shift + a kept pad adds it to the
song, which then plays through in order (round again at the end). Select + a pad empties
it, Select + Arranger empties the song. Shift + Arranger exports the song (or, without
one, the loop playing) to ~/Music/OG Kontrol.
"""
import copy
import struct
import time
import wave
from pathlib import Path

import numpy as np

import mk3_kit

EXPORTS = Path.home() / "Music" / "OG Kontrol"
TICKS = 480            # MIDI ticks a beat
DRUM_CHANNEL = 9       # General MIDI drums
TAIL = 1.5             # seconds left at the end of a WAV for sounds to ring out


class Song:
    def __init__(self):
        self.slots = [None] * 16   # looper snapshots: dict(layers, length, beat, title)
        self.chain = []            # slot indexes, in the song's order
        self.playing = None        # the slot the looper's playing, if it's one of them
        self.queued = None         # the slot it moves to when the loop comes round

    def keep(self, slot, snapshot):
        self.slots[slot] = snapshot
        self.playing = slot

    def clear(self, slot):
        self.slots[slot] = None
        self.chain = [s for s in self.chain if s != slot]
        if self.playing == slot:
            self.playing = None

    def next_after(self, slot):
        """The slot after `slot` in the song (round to the start), or None."""
        if slot not in self.chain:
            return None
        return self.chain[(self.chain.index(slot) + 1) % len(self.chain)]

    def label(self, slot):
        if self.slots[slot] is None:
            return ""
        position = [i + 1 for i, s in enumerate(self.chain) if s == slot]
        title = self.slots[slot]["title"] or f"LOOP {slot + 1}"
        return f"{title} #{','.join(map(str, position))}" if position else title

    def sections(self, current=None):
        """The snapshots to export: the song in order, or just `current` if there's no song."""
        if self.chain:
            return [self.slots[s] for s in self.chain if self.slots[s]]
        return [current] if current else []


def snapshot(looper):
    """What the looper's playing, to keep in a slot."""
    if looper.state not in ("playing", "overdub") or not looper.length:
        return None
    layers = copy.deepcopy(looper.layers) + ([list(looper.pending)] if looper.pending else [])
    return {"layers": layers, "length": looper.length, "beat": looper.beat, "title": looper.title}


def events(sections):
    """Every note of the sections played in a row: [(seconds, status, note, velocity, drum)],
    the total length, and the first section's beat."""
    out, offset = [], 0.0
    for section in sections:
        for layer in section["layers"]:
            out += [(offset + n.time, n.status, n.note, n.velocity, n.drum) for n in layer]
        offset += section["length"]
    out.sort(key=lambda e: (e[0], e[1] == 0x90))  # offs before ons at the same moment
    return out, offset, sections[0]["beat"] if sections else 0.5


def render(sections, style, samples=None, keys_sample=None):
    """The song through the built-in kit, offline: mono float samples at mk3_kit.RATE."""
    kit = mk3_kit.Kit(open_stream=False)
    kit.choose(style)
    for i, sample in enumerate(samples or []):
        if sample is not None:
            kit.set_sample(i, sample)
    kit.play_keys(keys_sample)
    notes, length, _ = events(sections)
    total = int((length + TAIL) * mk3_kit.RATE)
    out, block, i = [], 256, 0
    for start in range(0, total, block):
        now = (start + block) / mk3_kit.RATE
        while i < len(notes) and notes[i][0] < now:
            _, status, note, velocity, drum = notes[i]
            if status == 0x90:
                kit.play(note, velocity, drum)
            i += 1
        out.append(kit.mix(min(block, total - start)))
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def midi_file(sections):
    """The song as a Standard MIDI File (type 0): drums on channel 10, the rest on 1."""
    notes, _, beat = events(sections)
    track = bytearray()
    tempo = round(beat * 1_000_000)
    track += b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big")  # microseconds a beat
    last = 0
    for seconds, status, note, velocity, drum in notes:
        tick = round(seconds / beat * TICKS)
        track += variable(tick - last) + bytes([status | (DRUM_CHANNEL if drum else 0), note, velocity])
        last = tick
    track += b"\x00\xff\x2f\x00"  # end of track
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, TICKS)
    return header + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)


def variable(value):
    """A MIDI variable-length number."""
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(out)


def export(sections, style, samples=None, keys_sample=None, folder=None):
    """Write the song as a WAV and a .mid side by side (in EXPORTS); returns the WAV's path,
    or None."""
    if not sections:
        return None
    folder = folder or EXPORTS
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("OG Kontrol song %Y-%m-%d %H.%M.%S")
    audio = render(sections, style, samples, keys_sample)
    with wave.open(str(folder / f"{name}.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(mk3_kit.RATE)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    (folder / f"{name}.mid").write_bytes(midi_file(sections))
    return folder / f"{name}.wav"
