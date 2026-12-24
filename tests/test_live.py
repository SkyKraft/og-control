"""The Live integration (mk3_live) against fake_live: syncing, device/mixer knobs, track
select, clip launching, transport, display buttons, drum names, Note Repeat on the grid,
Erase/Duplicate/undo. Ends by rendering previews to tests/output/live_preview.png."""
import time

import fake_live
from helpers import FAKE_PORTS, FakeDevice, FakeMidi, check, finish, press, quiet, save_sheet, still_dashboard, tap

import og_mk3 as mk3
import mk3_live
import mk3_midi
from og_mk3 import Event

fake_live.start(*FAKE_PORTS)
device, midi = FakeDevice(), FakeMidi()
bridge = mk3_midi.MidiBridge(device, midi)
live = mk3_live.Live(*FAKE_PORTS)
surface = bridge.surface = mk3_live.LiveSurface(live, bridge)
dash = still_dashboard(bridge, surface)


def run(*events, seconds=0.3):
    """Feed events like the main loop does, then keep polling Live for `seconds`."""
    with quiet():
        for ev in events:
            if ev.kind == "encoder":
                bridge.flash_encoder(ev.value)
            if not surface.handle(ev):
                bridge.handle(ev)
            dash.handle(ev)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if surface.update(live.poll()):
                bridge.refresh_pads()
                bridge.refresh_buttons()
            for pad, vel in bridge.tick():
                dash.retrigger(pad, vel)
            time.sleep(0.005)


def sent(address):
    return [args for a, args in fake_live.received if a == address]


def rounded(calls):
    return [tuple(round(v, 4) if isinstance(v, float) else v for v in args) for args in calls]


hold = lambda name: Event("button", name, "press")
let_go = lambda name: Event("button", name, "release")

# --- connecting and syncing
run(seconds=1.5)
check("connected", live.connected, True)
check("tracks mirrored", [t.name for t in live.tracks], ["Drums", "Bass", "Keys", "Vox", "FX", "Pad"])
check("scenes", live.num_scenes, 8)
check("selected track and device", (live.selected_track, live.device), (1, (1, 0)))
check("Operator: 13 parameters, page 1 skips Device On", (len(live.params), live.page_params()), (13, [1, 2, 3, 4, 5, 6, 7, 8]))
check("2 pages", live.num_pages(), 2)
check("value text arrived", live.params[1].text, "10 dB")
check("clip grid", (live.clip(0, 0)[0], live.clip(1, 1)[0], live.clip(3, 0)), ("Beat A", "Acid", None))
check("the selected MIDI track gets armed", sent("/live/track/set/arm")[-1:], [(1, 1)])
check("AbletonOSC's log level lowered", sent("/live/api/set/log_level")[-1:], [("warning",)])
check("group lights in track colours, unused groups off",
      (device.button("group_b"), device.lit("group_f"), device.button("group_g")),
      (mk3.led_value(mk3_live.nearest_led_color(0x3DA5FF), True), "dim", 0))
check("Browser light green while connected", device.button("browser"), mk3.led_value("green"))

# --- device knobs and their display buttons
run(Event("knob", 1, "turn", 100))
check("knob 1 -> Osc 1 +10%", rounded(sent("/live/device/set/parameter/value")[-1:]), [(1, 0, 1, 0.2)])
check("its value text follows", (live.params[1].text, surface.knob_view(0)[:2]), ("20 dB", ("Osc 1", "20 dB")))
check("display buttons page the knobs", bridge.display_buttons()[:3], [("Osc 1", True), ("Osc 9", False), ("", False)])
check("page lights", (device.button("display_1"), device.button("display_2"), device.button("display_3")),
      (127, mk3_live.LIGHT_DIM, 0))
run(hold("shift"))
check("Shift held: they serve the pad mode instead (drum banks)", bridge.display_buttons()[2], ("36-51", True))
run(let_go("shift"), *press("display_2"))
check("display 2 -> page 2", (live.page, live.page_params()[:4]), (1, [9, 10, 11, 12]))
run(Event("knob", 4, "turn", 150))
check("a stepped parameter (Algorithm) moves whole steps", sent("/live/device/set/parameter/value")[-1:], [(1, 0, 12, 5)])
run(*press("plugin"), seconds=1.3)
check("Plug-in again: next device (Auto Filter)", (live.device, live.params[2].name if len(live.params) > 2 else None),
      ((1, 1), "Resonance"))

# --- track select, mute, auto-arm
run(*press("group_c"), seconds=1.2)
check("Group C selects Keys", (live.selected_track, live.device), (2, (2, 0)))
check("the arm moved with it", sent("/live/track/set/arm")[-2:], [(1, 0), (2, 1)])
run(hold("mute"), *press("group_d"), let_go("mute"))
check("Mute + Group D mutes Vox", (sent("/live/track/set/mute")[-1:], live.tracks[3].mute), ([(3, 1)], 1))
check("Mute light dim while a track is muted", device.button("mute"), mk3_live.LIGHT_DIM)
run(*press("group_d"), seconds=0.6)
check("a track without devices clears the device", (live.selected_track, live.device, live.params), (3, None, []))
run(*press("group_b"), seconds=0.6)

# --- clip launching
run(*press("scene"))
check("Scene -> clip launcher", bridge.mode, "session")
run(*tap(0), seconds=0.15)
check("pad 0 fires Drums scene 1", sent("/live/clip_slot/fire")[-1:], [(0, 0)])
check("no notes sent from the clip launcher", [m for m in midi.sent if m[0] & 0xF0 == 0x90], [])
run(seconds=0.5)
check("the clip plays and its pad is lit in the clip colour", (live.tracks[0].playing_slot, device.pad_leds[0] // 4 * 4),
      (0, mk3.led_value(mk3_live.nearest_led_color(0xFF3A6E), False)))
check("an empty slot stays dark", device.pad_leds[12], 0)
check("encoder arrows: right and down available", [device.lit(f"encoder_{d}") for d in ("up", "down", "left", "right")],
      ["off", "dim", "off", "dim"])
run(Event("encoder", "main", "turn", 1), *press("arrow_right"))
check("the encoder scrolls scenes, arrows page tracks", (surface.scene_offset, surface.track_offset), (1, 4))
run(*press("arrow_left"), Event("encoder", "main", "turn", -1))
run(hold("shift"), *press("display_3"), let_go("shift"))
check("Shift + display 3 fires scene 3", sent("/live/scene/fire")[-1:], [(2,)])

# --- transport and tempo
run(*press("play"), seconds=1.2)
check("Play starts Live; beats arrive", (live.playing, live.beat >= 1), (1, True))
run(hold("tempo"), Event("encoder", "main", "turn", 2), let_go("tempo"))
check("Tempo + encoder", sent("/live/song/set/tempo")[-1:], [(126.0,)])
run(hold("shift"), *press("tap"), let_go("shift"))
check("Shift + Tap: metronome, Tap lit", (live.metronome, device.button("tap")), (1, 127))

# --- mixer, then plain MIDI knobs
run(*press("mixer"), Event("knob", 1, "turn", 100))
check("Mixer: knob 1 -> Drums volume", rounded(sent("/live/track/set/volume")[-1:]), [(0, 0.95)])
check("mixer display buttons", bridge.display_buttons()[:2], [("VOLUME", True), ("PAN", False)])
run(*press("display_2"), Event("knob", 2, "turn", -250))
check("PAN page: knob 2 pans Bass left", sent("/live/track/set/panning")[-1:], [(1, -0.5)])
run(*press("display_1"), *press("channel"), Event("knob", 3, "turn", 500))
check("Channel: knobs send CCs again", midi.sent[-1], [0xB0, 16, 64])
check("...and Scene's display buttons fire scenes without Shift", bridge.display_buttons()[0], ("SCENE 1", False))
run(*press("plugin"))

# --- Erase / Duplicate / undo in the clip launcher
run(hold("erase"), *tap(1), let_go("erase"), seconds=0.2)
check("Erase + pad deletes the clip", (sent("/live/clip_slot/delete_clip")[-1:], live.clip(1, 0)), ([(1, 0)], None))
run(hold("duplicate"), *tap(5), let_go("duplicate"), seconds=0.2)
check("Duplicate + pad copies into the next empty slot below", sent("/live/clip_slot/duplicate_clip_to")[-1:], [(1, 1, 1, 2)])
check("no clips fired while erasing or duplicating", sent("/live/clip_slot/fire"), [(0, 0)])
run(hold("shift"), *press("erase"), *press("duplicate"), *press("rec"), let_go("shift"))
check("Shift + Erase / Duplicate / Rec: undo, redo, capture MIDI",
      (len(sent("/live/song/undo")), len(sent("/live/song/redo")), len(sent("/live/song/capture_midi"))), (1, 1, 1))

# --- drum names and Note Repeat on Live's grid
run(*press("pad_mode"), *press("group_a"), seconds=1.0)
check("Drum Rack pad names read", live.drum_names.get(36), "Kick 808")
check("pads named after their drums (note name where empty)", [bridge.pad_label(p) for p in (12, 13, 14, 15)],
      ["Kick 808", "Rim", "Snare Tight Long Name", "D#1"])
run(*tap(12))
check("the last hit is named after its drum", bridge.last_hit[3], "Kick 808")
run(*press("keyboard"))
check("keyboard mode keeps note names", bridge.pad_label(12), "C3")
run(*press("pad_mode"), hold("note_repeat"), Event("pad", 13, "hit", 3000), seconds=0.0)
with quiet():
    bridge.tick()
offset = (bridge.repeat_due[13] - live.beat_at) / (60 / live.tempo / 4)
check("the first repeat lands on Live's 1/16 grid", abs(offset - round(offset)) < 0.01, True)
midi.sent.clear()
run(seconds=0.6)
check("rolls keep going (~4-6 in 0.6 s)", 3 <= sum(1 for m in midi.sent if m[0] & 0xF0 == 0x90) <= 7, True)
run(Event("pad", 13, "release"), let_go("note_repeat"))

# --- previews
frames = []
run(Event("pad", 14, "hit", 4000))
now = time.monotonic()
frames.append((dash.draw(0, now + 0.05), dash.draw(1, now + 0.05)))
run(Event("pad", 14, "release"), *press("mixer"), *press("scene"), seconds=2.5)
now = time.monotonic()
frames.append((dash.draw(0, now), dash.draw(1, now)))
save_sheet(frames, "live_preview.png")

finish()
