"""The features past Maschine's own: Key Lock (Lock) and Jam Sync from the Mac's music,
generated beats (Pattern), the kit's filter, stutter (Macro) and bounce (Shift + Rec),
the music remote, and the memory game (Events). Renders tests/output/game_preview.png."""
import time
import wave

import numpy as np

from helpers import OUTPUT, FakeDevice, FakeMidi, check, finish, press, quiet, save_sheet, still_dashboard

import mk3_game
import mk3_kit
import mk3_midi
import mk3_music
import mk3_nowplaying
import mk3_patterns
from og_mk3 import Event

mk3_midi.SETTINGS_FILE = OUTPUT / "test_settings.json"  # never the real one
RealKit = mk3_kit.Kit
mk3_kit.Kit = lambda: RealKit(open_stream=False)  # no audio device in the tests
mk3_kit.BOUNCES = OUTPUT / "bounces"
RATE = 48000


def handle(bridge, *events):
    with quiet():
        for ev in events:
            bridge.handle(ev)


def chords(progression, seconds=12):
    """Sine chords with a bass note under each, and a little noise."""
    t = np.arange(int(seconds * RATE)) / RATE
    out = 0.01 * np.random.default_rng(0).standard_normal(len(t))
    part = len(t) // len(progression)
    for i, notes in enumerate(progression):
        for n in notes + [notes[0] - 12]:
            out[i * part:(i + 1) * part] += 0.1 * np.sin(2 * np.pi * 440 * 2 ** ((n - 69) / 12) * t[i * part:(i + 1) * part])
    return out.astype(np.float32)


# --- hearing the key
for name, progression, key in (("C F G C", [[60, 64, 67], [65, 69, 72], [67, 71, 74], [60, 64, 67]], (0, False)),
                               ("C#m A E B", [[61, 64, 68], [57, 61, 64], [64, 68, 71], [59, 63, 66]], (1, True)),
                               ("Dm Bb F C", [[62, 65, 69], [58, 62, 65], [53, 57, 60], [60, 64, 67]], (5, False))):
    a = mk3_music.Analyser(RATE)
    song = chords(progression * 2)
    for i in range(0, len(song) - mk3_music.HOP, mk3_music.HOP):
        a.feed(song[i:i + mk3_music.HOP], i / RATE)
    heard = a.key()
    same_notes = heard and (heard[:2] == key or (heard[0] + (3 if heard[1] else -3)) % 12 == key[0])
    check(f"the key of {name}: {heard and mk3_music.NOTE_NAMES[heard[0]]}{' minor' if heard and heard[1] else ''}",
          bool(same_notes), True)

# --- Key Lock and Jam Sync
midi = FakeMidi()
bridge = mk3_midi.MidiBridge(FakeDevice(), midi)
handle(bridge, *press("keyboard"), *press("lock"))
bridge.song_key = lambda: (9, True, 0.3)  # A minor
with quiet():
    bridge.tick()
check("Key Lock: Keyboard takes on the music's key", (bridge.root, bridge.scale, bridge.key_label()), (9, 1, "KEY AM"))
check("and Lock lights", bridge.device.button("lock"), mk3_midi.LIGHT_ON)
beat_at = time.monotonic() - 0.1
bridge.music_clock = lambda: (100.0, beat_at)
check("Jam Sync: the tempo comes from the music", (bridge.tempo(), bridge.clock()[2]), (100.0, "music"))
interval, first = bridge._step_interval(3)  # 1/16 at 100 BPM
check("and steps land on its beat grid", round(((first - beat_at) / interval) % 1, 6) in (0.0, 1.0), True)

# --- beats
for genre in mk3_patterns.GENRES:
    hits = mk3_patterns.generate(genre, seed=1)
    kicks = [h.beat for h in hits if h.note == mk3_patterns.KICK]
    if not (hits and kicks and all(0 <= h.beat < 8 and 1 <= h.velocity <= 127 for h in hits)):
        break
check("every genre makes two bars of beat with kicks in", genre, list(mk3_patterns.GENRES)[-1])
check("each beat's a little different", mk3_patterns.generate("HOUSE", 1) != mk3_patterns.generate("HOUSE", 2), True)
check("house: four on the floor", sorted({h.beat for h in mk3_patterns.generate("HOUSE", 3) if h.note == 36})[:4],
      [0.0, 1.0, 2.0, 3.0])
fresh = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
handle(fresh, *press("pattern"))
check("Pattern: a beat in the looper, and the kit on to play it",
      (fresh.looper.state, fresh.looper.title, fresh.kit_on, fresh.looper.beats), ("playing", "HOUSE", True, 8.0))
handle(fresh, Event("button", "shift", "press"), *press("pattern"), Event("button", "shift", "release"))
check("Shift + Pattern: the next genre", fresh.looper.title, "TECHNO")

# --- parts in key (Variation)
steps = mk3_midi.SCALES[1][1]  # A minor
for kind in mk3_patterns.PARTS:
    for seed in range(20):
        hits = mk3_patterns.part(kind, 9, steps, (0, 5, 3, 4), seed)
        if not hits or any((h.note - 9) % 12 not in steps or h.drum for h in hits) or max(h.beat for h in hits) >= 8:
            break
    else:
        continue
    break
check("bass, chords and melody: in the key, two bars, for the synth", (kind, seed), ("melody", 19))
bass = mk3_patterns.part("bass", 9, steps, (0, 5, 3, 4), 1)
check("the bass follows the chords (A, F, D, E on each)", [h.note % 12 for h in bass if h.beat in (0, 2, 4, 6)],
      [9, 5, 2, 4])
writer = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
handle(writer, *press("keyboard"), *press("variation"))
check("Variation: a bassline in the looper", (writer.looper.state, len(writer.looper.layers), writer.notice[1]),
      ("playing", 1, "+ BASS"))
handle(writer, *press("variation"), *press("variation"))
check("then chords, then a melody, on top", (len(writer.looper.layers), writer.notice[1]), (3, "+ MELODY"))
handle(writer, Event("button", "shift", "press"), *press("variation"), Event("button", "shift", "release"))
check("Shift + Variation: the last one off", len(writer.looper.layers), 2)

# --- the kit: filter, stutter, bounce
kit = RealKit(open_stream=False)
kit.play(36, 127, drum=True)
loud = kit.mix(4096)
kit.start_stutter(0.05)
repeated = np.concatenate([kit.mix(128) for _ in range(40)])
piece = int(0.05 * RATE)
check("a stutter repeats the last slice", np.allclose(repeated[:1000], repeated[piece:piece + 1000]), True)
kit.stop_stutter()
kit.play(42, 127, drum=True)
open_hat = np.abs(np.fft.rfft(kit.mix(2048)))
kit.cutoff = 0.1
kit.play(42, 127, drum=True)
filtered = np.abs(np.fft.rfft(kit.mix(2048)))
check("the filter takes the top off", filtered[400:].sum() < 0.2 * open_hat[400:].sum(), True)
handle(bridge, *press("file"), Event("button", "shift", "press"), *press("rec"), Event("button", "shift", "release"))
check("Shift + Rec with the kit on: bouncing", bridge.bounce_start is not None, True)
handle(bridge, Event("pad", 12, "hit", 4000))
bridge.kit.mix(48000)
handle(bridge, Event("button", "shift", "press"), *press("rec"), Event("button", "shift", "release"))
files = sorted((OUTPUT / "bounces").glob("*.wav"))
with wave.open(str(files[-1])) as f:
    check("and again: a WAV of what it played", (f.getframerate(), f.getnframes() >= 48000), (48000, True))
handle(bridge, Event("pad", 12, "release"), Event("button", "macro", "press"))
check("holding Macro stutters the kit", bridge.kit.stutter is not None, True)
handle(bridge, Event("button", "macro", "release"))
check("letting go stops it", bridge.kit.stutter, None)

# --- MIDI learn, per app
learner = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
learner.set_app("Logic Pro")
handle(learner, Event("touch", "knob_2_touch", "press"), Event("encoder", "", "turn", 5),
       Event("touch", "knob_2_touch", "release"))
check("touch a knob, turn the encoder: it sends another CC", learner.knob_cc(1), 20)
check("in the front app's own mapping, the default untouched",
      (learner.profile, learner.profiles["Default"]["knobs"][1]), ("Logic Pro", 15))
learner.midi_out.sent.clear()
handle(learner, Event("knob", 2, "turn", 100))
check("and the knob sends it", learner.midi_out.sent[-1][:2], [0xB0, 20])
learner.set_app("Safari")
check("another app: the default mapping", (learner.profile, learner.knob_cc(1)), ("Default", 15))
learner.set_app("Logic Pro")
check("back again: its own", learner.knob_cc(1), 20)

# --- the remote
asked = []
mk3_nowplaying.control = asked.append
handle(bridge, Event("button", "shift", "press"), *press("play"), *press("stop"), *press("restart"),
       Event("button", "shift", "release"))
check("Shift + Play / Stop / Restart: play-pause, next, previous", asked, ["playpause", "next", "previous"])

# --- the memory game
lit = []
game = mk3_game.Game(FakeDevice(), sound=lit.append, seed=4)
game.start(0.0)
t = 0.0
while game.state == "watch":
    t += 0.05
    game.step(t)
check("it plays you the sequence", (lit, game.state), ([game.sequence[0]], "play"))
game.hit(game.sequence[0], t + 0.3)
check("play it back: a round won", game.state, "cheer")
game.step(t + 0.3 + mk3_game.CHEER + 0.1)
check("and the next is one longer", (game.state, game.level), ("watch", 2))
t += 2
while game.state == "watch":
    t += 0.05
    game.step(t)
game.hit((game.sequence[0] + 1) % 16, t + 0.2)
check("a wrong pad: game over, best kept", (game.state, game.best), ("over", 1))
game.step(t + 0.2 + mk3_game.GAME_OVER + 0.1)
check("then a pad starts again", (game.restart_if_over(t + 5), game.level), (True, 1))

player = mk3_midi.MidiBridge(FakeDevice(), FakeMidi())
handle(player, *press("events"))
check("Events starts it; the pads are the game's", (player.game.active, player.device.lights_held), (True, True))
player.midi_out.sent.clear()
handle(player, Event("pad", 3, "hit", 3000))
check("so hitting them sends no MIDI", player.midi_out.sent, [])
dash = still_dashboard(player)
player.game.state, player.game.sequence, player.game.played, player.game.best = "play", [5, 2, 9, 14, 0], 3, 7
shots = [(dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic()))]
player.game.state = "over-idle"
shots.append((dash.draw(0, time.monotonic()), dash.draw(1, time.monotonic())))
save_sheet(shots, "game_preview.png")
handle(player, *press("events"))
check("Events again: back to the pads", (player.game.active, player.device.lights_held), (False, False))

finish()
