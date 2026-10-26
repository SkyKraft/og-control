"""Beats to jam over: a drum groove in a genre, made up fresh each time (Pattern), that
goes into the looper and plays through the built-in kit (and out as MIDI).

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
