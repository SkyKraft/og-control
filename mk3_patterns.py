"""Beats to jam over: a drum groove in a genre, made up fresh each time (Pattern), that
goes into the looper and plays through the built-in kit (and out as MIDI). And parts to
go with it in the song's key (Variation): a bassline, chords and a melody over one chord
progression.

Each genre is a bar of 16 steps per drum, as text: X an accent, x a hit, o a soft hit,
? a hit half the time, r a hat roll (three quick hits), . nothing. Every new beat
varies it: the maybes fall differently, ghost notes come and go, the hats are played by
a slightly loose hand, and the second bar gets a fill.
"""
import random
from typing import NamedTuple

# General MIDI drum notes, which the built-in kit and most drum racks follow
KICK, RIM, SNARE, CLAP, HAT, PEDAL, OPEN, CRASH, RIDE, TOM_LOW, TOM_MID, TOM_HIGH = 36, 37, 38, 39, 42, 44, 46, 49, 51, 41, 45, 48

GENRES = {
    "HOUSE": {KICK: "x...x...x...x...", CLAP: "....x.......x...", HAT: "..x...x...x...x.",
              PEDAL: "o.o?o.o?o.o?o.oo", OPEN: "......?.......x."},
    "TECHNO": {KICK: "X...x...X...x...", RIM: "..?...o...?..o..", CLAP: "............x...",
               HAT: "..x...x...x...x.", RIDE: "oooooooooooooooo"},
    "HIP HOP": {KICK: "x......x..x?....", SNARE: "....X.......X...", HAT: "x.x.x.x.x.x.x.x.",
                OPEN: "..............?.", RIM: "...........o...?"},
    "TRAP": {KICK: "x......x..x.....", CLAP: "........X.......", SNARE: "........x.......",
             HAT: "x.x.xrx.x.x.x.rr", OPEN: "......?........."},
    "DNB": {KICK: "x.........x.....", SNARE: "....X.......X..?", HAT: "x.x.x.x.x.x.x.x.",
            RIDE: "..o...o...o...o.", OPEN: "..............?."},
    "REGGAETON": {KICK: "x...x...x...x...", SNARE: "...x..x....x..x.", HAT: "x.x.x.x.x.x.x.x."},
}
FILLS = [[(12, SNARE), (13, SNARE), (14, TOM_MID), (15, TOM_LOW)],
         [(13, TOM_HIGH), (14, TOM_MID), (15, TOM_LOW)],
         [(12, SNARE), (14, SNARE), (15, SNARE)],
         [(14, CLAP), (15, CLAP)]]
VELOCITY = {"X": 122, "x": 100, "o": 62, "?": 92, "r": 72}


class Hit(NamedTuple):
    beat: float     # beats from the start
    note: int
    velocity: int
    length: float = 0.08  # beats
    drum: bool = True     # a drum (else a note for the synth)


def generate(genre, seed=None, bars=2):
    """A fresh beat in `genre`: Hits over `bars` bars of 4/4, sorted."""
    rng = random.Random(seed)
    hits = []
    fill = rng.choice(FILLS)
    for bar in range(bars):
        last = bar == bars - 1
        for note, steps in GENRES[genre].items():
            for step, mark in enumerate(steps):
                if mark == "." or (mark == "?" and rng.random() < 0.5):
                    continue
                if last and bars > 1 and any(s == step for s, _ in fill) and note not in (KICK, HAT, PEDAL):
                    continue  # the fill takes these steps
                beat = bar * 4 + step / 4
                velocity = VELOCITY[mark]
                if note in (HAT, PEDAL, RIDE):  # a loose hand on the hats
                    velocity = max(30, min(127, velocity + rng.randint(-14, 10)))
                if mark == "r":  # a roll: three quick hits
                    hits += [Hit(beat + i / 12, note, velocity - 8 * i) for i in range(3)]
                else:
                    hits.append(Hit(beat, note, velocity))
            if note in (SNARE, CLAP) and rng.random() < 0.6:  # a ghost note or two
                for _ in range(rng.randint(1, 2)):
                    step = rng.choice([s for s, m in enumerate(steps) if m == "."] or [0])
                    hits.append(Hit(bar * 4 + step / 4, note, rng.randint(30, 48)))
        if last and bars > 1:
            hits += [Hit(bar * 4 + step / 4, note, 96 + 6 * i) for i, (step, note) in enumerate(fill)]
    if rng.random() < 0.5:
        hits.append(Hit(0.0, CRASH, 100))
    return sorted(hits)


# --- parts in key: degrees of the scale (0 = the root), two chords a bar over two bars
PROGRESSIONS = [(0, 4, 5, 3), (0, 5, 3, 4), (5, 3, 0, 4), (0, 3, 4, 4), (1, 4, 0, 0), (0, 2, 5, 4)]
PARTS = ["bass", "chords", "melody"]


def scale_note(degree, root, steps, octave):
    """The note `degree` steps up `steps` (a scale) from `root` in MIDI `octave`."""
    octaves, index = divmod(degree, len(steps))
    return 12 * (octave + 1 + octaves) + root + steps[index]


def part(kind, root, steps, progression, seed=None):
    """A part over two bars of `progression` (scale degrees, a chord every two beats):
    "bass" (octave 2), "chords" (triads round middle C) or "melody" (octave 5). Hits."""
    rng = random.Random(seed)
    hits = []
    if kind == "bass":
        rhythm = rng.choice([[0, 1, 1.5], [0, 0.75, 1.5], [0, 0.5, 1, 1.5], [0, 1.5]])
        for i, degree in enumerate(progression):
            for at in rhythm:
                jump = 7 if at == 1.5 and rng.random() < 0.4 else 0  # now and then up to the fifth
                note = scale_note(degree + (4 if jump else 0), root, steps, 2)
                hits.append(Hit(i * 2 + at, note, 108 if at == 0 else 88, 0.4, False))
    elif kind == "chords":
        stabs = rng.random() < 0.5
        for i, degree in enumerate(progression):
            notes = [scale_note(degree + third, root, steps, 4) for third in (0, 2, 4)]
            times = [0.5, 1.5] if stabs else [0]
            for at in times:
                hits += [Hit(i * 2 + at, n, 84, 0.35 if stabs else 1.8, False) for n in notes]
    else:  # a melody: steps round the chord's notes, the second bar answering the first
        bar = []
        degree = progression[0] + 2 * rng.randint(0, 2)
        for at in [0, 0.5, 1, 1.5, 2.5, 3, 3.5]:
            if rng.random() < 0.25:
                continue
            chord = progression[int(at // 2)]
            degree = chord + rng.choice([0, 2, 4, 4, 7]) if rng.random() < 0.5 else degree + rng.choice([-1, 1, 1, 2])
            bar.append((at, degree))
        bar = bar or [(0, progression[0])]
        for at, degree in bar:
            hits.append(Hit(at, scale_note(degree, root, steps, 5), 96, 0.4, False))
        for at, degree in bar:  # the answer: the same shape, ending on the root
            final = at == bar[-1][0]
            hits.append(Hit(4 + at, scale_note(7 if final else degree + rng.choice([0, 0, 1, -1]), root, steps, 5),
                            90, 0.9 if final else 0.4, False))
    return sorted(hits)
