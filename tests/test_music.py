"""Dancing to the Mac's music (mk3_music.py): finding beats and the tempo in a synthetic
song (and its drums, breakdown and drop), the lights it makes, when LightShow dances,
and the screens dancing along. Renders tests/output/dance_lights.png and
dance_preview.png to look at."""
import math
import time

import numpy as np

from PIL import Image, ImageDraw

from helpers import BACKGROUND, OUTPUT, FakeDevice, FakeMidi, check, finish, save_sheet, sketch, still_dashboard

import mk3_dashboard
import mk3_lightshow as show
import mk3_midi
import mk3_music as music
import mk3_nowplaying

RATE = 48000


def song(seconds, bpm=124, seed=0, kicks=True, snares=False):
    """A kick on every beat with a bass note under it, a hat on the offbeats, a snare on 2
    and 4 if `snares`, and some noise. Without `kicks`, a breakdown: no kick, no bass, a
    pad chord instead."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * RATE)) / RATE
    out = 0.02 * rng.standard_normal(len(t))
    if kicks:
        out += 0.1 * np.sin(2 * np.pi * 110 * t)
    else:
        out += 0.05 * sum(np.sin(2 * np.pi * f * t) for f in (440, 554, 659))
    beat = 60 / bpm
    for n, start in enumerate(np.arange(0.5, seconds, beat)):
        i = int(start * RATE)
        k = np.arange(min(int(0.25 * RATE), len(t) - i)) / RATE
        if kicks:
            out[i:i + len(k)] += 0.8 * np.sin(2 * np.pi * (50 + 120 * np.exp(-k / 0.03)) * k) * np.exp(-k / 0.12)
        if snares and n % 2:
            noise = np.diff(rng.standard_normal(len(k) + 1))
            out[i:i + len(k)] += 0.35 * (noise * np.exp(-k / 0.08) + np.sin(2 * np.pi * 200 * k) * np.exp(-k / 0.04))
        j = int((start + beat / 2) * RATE)
        h = min(int(0.05 * RATE), len(t) - j)
        if h > 0:
            out[j:j + h] += 0.15 * np.diff(rng.standard_normal(h + 2), 2) * np.exp(-np.arange(h) / RATE / 0.01)
    return out.astype(np.float32)


def run(analyser, samples, start=0.0):
    for i in range(0, len(samples) - music.HOP + 1, music.HOP):
        analyser.feed(samples[i:i + music.HOP], start + (i + music.HOP) / RATE)
    return start + len(samples) / RATE


# --- hearing it
a = music.Analyser(RATE)
now = run(a, np.zeros(RATE, np.float32))
check("silence isn't music", (a.music, a.count), (False, 0))
now = run(a, song(10), now)
check("a song is music", a.music, True)
check(f"it finds the kicks (~20 in 10 s at 124 BPM: {a.count})", 17 <= a.count <= 22, True)
check(f"and the tempo ({a.bpm():.1f} BPM)", abs(a.bpm() - 124) < 3, True)
groove = a.groove(now)
check("the spectrum: 16 bands, 0-1", (len(groove.bands), all(0 <= b <= 1 for b in groove.bands)), (16, True))
now = run(a, np.zeros(int(music.MUSIC_OFF * RATE * 0.5), np.float32), now)
check("a moment's quiet doesn't end it", a.music, True)
now = run(a, np.zeros(int(music.MUSIC_OFF * RATE * 0.7), np.float32), now)
check(f"{music.MUSIC_OFF:.0f} s of silence does", a.music, False)
b = music.Analyser(RATE)
run(b, song(10, bpm=90, seed=1))
check(f"another tempo ({b.bpm():.1f} BPM, wanted 90)", abs(b.bpm() - 90) < 3, True)

# --- the drums apart, breakdowns and drops
c = music.Analyser(RATE)
now = run(c, song(12, snares=True))
g = c.groove(now)
times = {name: [] for name in ("kick", "snare", "hat")}
c2 = music.Analyser(RATE)
samples = song(12, snares=True, seed=2)
for i in range(0, len(samples) - music.HOP + 1, music.HOP):
    t = (i + music.HOP) / RATE
    c2.feed(samples[i:i + music.HOP], t)
    for name in times:
        hits = getattr(c2, name).hits
        if hits and hits[-1][0] == t and t > 3:  # after a few seconds to settle in
            times[name].append(t)
beat = 60 / 124


def on(hit_times, offset, every=1):
    """How many hits land within 60 ms of every `every`th beat from `offset` beats."""
    return sum(1 for t in hit_times if abs(((t - 0.5) / beat - offset) / every % 1 * every - 0) < 0.06 / beat
               or abs(((t - 0.5) / beat - offset) / every % 1 * every - every) < 0.06 / beat)


beats = 9 * 124 / 60  # in the 9 s after settling in
check(f"kicks on every beat (~{beats:.0f}: {len(times['kick'])}, {on(times['kick'], 0)} on the beat)",
      abs(len(times["kick"]) - beats) <= 3 and on(times["kick"], 0) >= 0.9 * len(times["kick"]), True)
check(f"snares on 2 and 4 (~{beats / 2:.0f}: {len(times['snare'])}, {on(times['snare'], 1, 2)} on 2 and 4)",
      abs(len(times["snare"]) - beats / 2) <= 3 and on(times["snare"], 1, 2) >= 0.8 * len(times["snare"]), True)
hats_off, hats_snare = on(times["hat"], 0.5), on(times["hat"], 1, 2)  # a snare's crack has highs too
check(f"hats on the offbeats (~{beats:.0f}: {hats_off}, and {hats_snare} with the snares)",
      abs(hats_off - beats) <= 3 and hats_off + hats_snare == len(times["hat"]), True)
check("loud and busy: a hard scene", music.SCENES[g.scene] in music.SCENES_HARD, True)
now = run(c, song(6, kicks=False, seed=3), now)
g = c.groove(now)
check(f"the kick dropping out is a breakdown (building for {g.building or 0:.1f} s)",
      g.building is not None and g.building > 3, True)
hue = g.hue - now * 0.15
now = run(c, song(1.5, snares=True, seed=4), now)
g = c.groove(now)
check("the kick coming back in is a drop", g.drop is not None, True)
check("with new colours", round((g.hue - now * 0.15 - hue) % 16, 3) != 0, True)
now = run(c, song(3, snares=True, seed=5), now)
check(f"the drop's explosion ends after {music.DROP_TIME:.0f} s", c.groove(now).drop, None)

# --- the lights
colored = [show.COLORED[i] for i in [*show.PADS, *show.STRIP, *show.BUTTONS]]
frames, scenes = [], {}
hits = ((0.0, 1.0), (0.3, 0.8))
for scene, name in enumerate(music.SCENES):
    for age in (0.0, 0.05, 0.2):
        g = groove._replace(scene=scene, count=5, beats=((age, 1.0),), kicks=((age, 1.0),), snares=((age, 0.9),),
                            hats=((age, 0.7),))
        frame = music.music_frame(g, 10 + age)
        scenes.setdefault(name, []).append(frame)
        frames.append(frame[1] + frame[0] + frame[2])
for g in (groove._replace(building=b) for b in (0.5, 4.0, 7.5)):
    frame = music.music_frame(g, 20 + g.building)
    scenes.setdefault("building up", []).append(frame)
    frames.append(frame[1] + frame[0] + frame[2])
for g in (groove._replace(drop=d, kicks=((d, 1.0),)) for d in (0.05, 0.4, 1.2)):
    frame = music.music_frame(g, 30 + g.drop)
    scenes.setdefault("the drop", []).append(frame)
    frames.append(frame[1] + frame[0] + frame[2])
check("sizes: 16 pads, 25 strip, 62 buttons", {len(f) for f in frames}, {103})
valid = all(0 <= v <= 127 and (not c or v == 0 or (4 <= v <= 71 and v % 4 in (0, 2))) for f in frames for v, c in zip(f, colored))
check("every value is one the MK3 takes", valid, True)
check("every scene looks different", len({tuple(f[0][1]) for f in scenes.values()}), len(scenes))
check("a drop starts with everything white and full", set(scenes["the drop"][0][1]), {70})
riser = [sum(1 for v in f[0] if v) for f in scenes["building up"]]
check(f"a build-up fills the strip as it goes ({riser})", riser == sorted(riser) and riser[-1] >= 23, True)
quiet_groove = groove._replace(bands=(0.0,) * 16, level=0.0, beats=(), kicks=())
check("silence: the strip's meter is empty", any(music.music_frame(quiet_groove, 0)[0]), False)
check("loud: the strip's meter is full", all(music.music_frame(groove._replace(level=1.0, kicks=()), 0)[0]), True)
sheet = Image.new("RGB", (3 * 410, len(scenes) * 270), BACKGROUND)
for row, (name, shots) in enumerate(scenes.items()):
    for column, frame in enumerate(shots):
        image = sketch(frame, 4)
        ImageDraw.Draw(image).text((10, 6), name, fill=(200, 200, 210))
        sheet.paste(image, (column * 410, row * 270))
sheet.save(OUTPUT / "dance_lights.png")


# --- when LightShow dances
class FakeListener:
    def __init__(self):
        self.music, self.closed = False, False

    def groove(self, now):
        return groove

    def close(self):
        self.closed = True


device = FakeDevice()
lights = show.LightShow(device, {"sound": False, "idle_after": 60, "music": True})
lights.listener = listener = FakeListener()
lights.last_activity = 100.0
lights.step(105.0)
check("no music: nothing", lights.playing, False)
listener.music = True
lights.step(100.0 + show.MUSIC_AFTER - 1)
check(f"music, but touched under {show.MUSIC_AFTER:.0f} s ago: nothing yet", lights.playing, False)
lights.step(100.0 + show.MUSIC_AFTER + 0.1, busy=True)
check("not while Live is playing", lights.playing, False)
lights.step(100.0 + show.MUSIC_AFTER + 0.1)
check("then it dances", (lights.playing, lights.dancing, device.lights_held, len(device.frames)), (True, True, True, 1))
check("the screens get the music's groove", lights.groove(111.0), groove)
lights.activity(112.0)
check("a touch stops it", (lights.playing, device.lights_held), (False, False))
lights.step(112.0 + show.MUSIC_AFTER + 0.1)
listener.music = False
lights.step(112.0 + show.MUSIC_AFTER + 0.2)
check("the music stopping stops it", (lights.playing, lights.dancing), (False, False))
check("no show: the screens are themselves", lights.groove(130.0), None)
lights.start(200.0, loop=True)
listener.music = True
lights.step(200.5)
check("the idle loop gives way to the music", (lights.playing, lights.dancing), (True, True))
lights.options["music"] = False
lights.step(201.0)
check("switching it off stops listening, and the dance", (listener.closed, lights.listener, lights.dancing),
      (True, None, False))
lights.start(300.0)
check("the built-in show gives the screens its own groove", lights.groove(302.5).title, "LIGHT SHOW")
check("its beats are its kicks", lights.groove(302.51).pulse() > 0.5, True)
lights.start(400.0, sound=True, screens=False)
check("the startup show leaves the screens to power on", (lights.playing, lights.groove(401.0)), (True, None))

boots = []
idle = show.LightShow(FakeDevice(), {"sound": False, "idle_after": 60, "music": True})
idle.listener, idle.power_up = FakeListener(), boots.append
idle.step(60.5)
check("the idle loop powers the screens on with it", (idle.playing, idle.groove(61.0), boots), (True, None, [60.5]))
idle.step(60.5 + show.LENGTH + 0.1)
check("and again every time round", boots, [60.5, 60.5 + show.LENGTH])
idle.listener.music = True
idle.step(60.5 + show.LENGTH + 0.2)
check("music taking over cuts the power-on short", (idle.dancing, boots[-1]), (True, None))

# --- the screens dance along
bridge = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
dash = still_dashboard(bridge)
sheet, timings = [], []
for name, make in (("music", lambda now, age: groove._replace(beats=((age, 1.0),), count=5)),
                   ("show", lambda now, age: music.score_groove(4.5 + age, now))):
    for age in (0.02, 0.25):
        dash.groove = lambda now, make=make, age=age: make(now, age)
        start = time.perf_counter()
        left, right = dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic())
        timings.append((time.perf_counter() - start) / 2)
        sheet.append((left, right))
save_sheet(sheet, "dance_preview.png")
check(f"dancing frames draw in under 25 ms a screen (worst {max(timings) * 1000:.1f} ms)", max(timings) < 0.025, True)
check("the screens keep moving while it dances", dash._animating(0, time.monotonic()), True)
dash.groove = lambda now: None
check("and settle when it ends", dash._animating(0, time.monotonic() + 5), False)

# --- the visualizers: a different one every VISUAL_BEATS beats
wave = tuple(0.7 * math.sin(i / 9) * math.cos(i / 31) for i in range(256))
shots, timings = [], []
for n, visual in enumerate(mk3_dashboard.VISUALS):
    dash.groove = lambda now, n=n: groove._replace(count=n * mk3_dashboard.VISUAL_BEATS + 1, wave=wave,
                                                   beats=((0.05, 1.0),), kicks=((0.05, 1.0), (0.5, 0.8)),
                                                   snares=((0.25, 0.9),))
    for later in (0.0, 0.3):
        start = time.perf_counter()
        pair = (dash.draw(0, time.monotonic() + later), dash.draw(1, time.monotonic() + later))
        timings.append((time.perf_counter() - start) / 2)
    shots.append(pair)
save_sheet(shots, "visualizers_preview.png")
check(f"{len(mk3_dashboard.VISUALS)} visualizers, each different",
      len({left.resize((48, 27)).tobytes() for left, _ in shots}), len(mk3_dashboard.VISUALS))
check(f"and quick to draw (worst {max(timings) * 1000:.1f} ms a screen)", max(timings) < 0.025, True)

# --- now playing: the song from Spotify or Music, on the screens while the lights dance
answers = ["", "spotify\x1fBlinding Lights\x1fThe Weeknd\x1fAfter Hours\x1f",
           "spotify\x1fBlinding Lights\x1fThe Weeknd\x1fAfter Hours\x1f", ""]
song = mk3_nowplaying.NowPlaying(ask=lambda: answers.pop(0))
song.close()
song.update()
check("nothing playing: no song", song.track, None)
song.update()
check("a song: its title and artist", (song.track.title, song.track.artist), ("Blinding Lights", "The Weeknd"))
first = song.track
song.update()
check("the same song isn't fetched again", song.track is first, True)
song.update()
check("paused: no song", song.track, None)
art = Image.new("RGB", (300, 300))
for y in range(300):
    for x in range(0, 300, 30):
        art.paste((255 - y // 2, 40 + x // 2, 120 + y // 3), (x, y, x + 30, y + 1))
dash.groove = lambda now: groove._replace(beats=((0.03, 1.0),), count=5)
shots = []
for track in (mk3_nowplaying.Track("Blinding Lights", "The Weeknd", "After Hours", art),
              mk3_nowplaying.Track("A Song With A Rather Long Title Indeed", "Someone", "Album")):
    dash.now_playing = lambda track=track: track
    shots.append((dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic())))
save_sheet(shots, "now_playing_preview.png")
corner = shots[0][1].crop((20, 36, 100, 116)).resize((1, 1)).getpixel((0, 0))
check("the album art is on the screen", sum(corner) > 150, True)

finish()
