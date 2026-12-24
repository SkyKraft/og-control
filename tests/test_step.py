"""The step sequencer against fake_live: following the right clip, toggling steps with
velocity, note and bar selection, the playhead and Follow, step sizes, Variation, Erase,
and creating a clip in an empty slot."""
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
    with quiet():
        for ev in events:
            if not surface.handle(ev):
                bridge.handle(ev)
            dash.handle(ev)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if surface.update(live.poll()):
                bridge.refresh_pads()
                bridge.refresh_buttons()
            time.sleep(0.01)


def sent(address):
    return [args for a, args in fake_live.received if a == address]


def bright(pad):
    return device.pad_leds[pad] % 4 == 2  # led_value: +2 bright, +0 dim


run(seconds=1.5)
run(*tap(12))  # the kick in drum mode: note 36
run(*press("step"), seconds=0.6)
check("Step mode takes the last pad's note", (bridge.mode, surface.step_note), ("step", 36))
check("edits the selected track's clip in the selected scene", live.clip_key, (1, 0))
check("existing notes read", sorted(live.clip_notes), [(36, 0.0, 0.25, 100), (36, 2.0, 0.25, 90), (38, 1.0, 0.25, 110)])
check("a 2-bar clip has 2 pages", (live.clip_length, surface.num_step_pages()), (8.0, 2))
check("header", bridge.mode_detail(), "C1, bar 1/2, Sub line")
check("kicks on steps 1 and 9 lit bright", (bright(0), bright(8)), (True, True))
check("step 5 (a snare, not the step note) only a dim beat mark", (device.pad_leds[4] > 0, bright(4)), (True, False))
check("step 2 off", device.pad_leds[1], 0)
check("Variation and Erase lit dim in Step mode", (device.button("variation"), device.button("erase")),
      (mk3_live.LIGHT_DIM, mk3_live.LIGHT_DIM))

run(*tap(1, 4095), seconds=0.4)
check("hit step 2: note added with the hit's velocity", sent("/live/clip/add/notes")[-1:], [(1, 0, 36, 0.25, 0.25, 127, False)])
check("Live has it", (36, 0.25, 0.25, 127) in live.clip_notes, True)
check("no MIDI notes in Step mode", [m for m in midi.sent if m[0] & 0xF0 == 0x90 and m[1] == 36][1:], [])
run(*tap(0), seconds=0.4)
check("hit step 1 again: removed", sent("/live/clip/remove/notes")[-1:], [(1, 0, 36, 1, -0.125, 0.25)])
check("gone from Live", any(n[0] == 36 and n[1] == 0.0 for n in live.clip_notes), False)

run(Event("encoder", "main", "turn", 2))
check("encoder: step note D1 (38), its notes lit", (surface.step_note, bright(4)), (38, True))
run(Event("encoder", "main", "turn", -2), *press("arrow_right"))
check("right arrow: bar 2", (surface.step_page, bridge.mode_detail()), (1, "C1, bar 2/2, Sub line"))
run(*press("arrow_right"))
check("can't go past the last bar", surface.step_page, 1)
run(*press("arrow_left"), *press("encoder_up"))
check("tilting up also changes the note", surface.step_note, 37)
run(*press("encoder_down"))

# playhead and Follow
run(*press("play"))
fake_live.on_message("/live/clip_slot/fire", 1, 0)
run(seconds=1.2)
check("clip playing, playhead known", (live.tracks[1].playing_slot, surface.playhead_step() is not None), (0, True))
run(*press("follow"), seconds=0.3)  # so the pads show the bar that's playing
head = surface.lit_step  # the step the lights were last drawn for
check("the playhead's pad lit in the playhead colour", (surface.step_page, device.pad_leds[head % 16] // 4 * 4),
      (head // 16, mk3.led_value(mk3_live.PLAYHEAD_COLOR) // 4 * 4))
frames = [dash.draw(0, time.monotonic())]
pages = set()
for _ in range(40):
    run(seconds=0.1)
    pages.add(surface.step_page)
check("Follow flips the pages with the playhead", pages, {0, 1})
run(*press("follow"))

# step sizes (display buttons, with the knobs in MIDI mode so they serve Step mode)
run(*press("channel"))
check("display buttons: step sizes", bridge.display_buttons()[:4], [("1/32", False), ("1/16", True), ("1/8", False), ("1/4", False)])
run(*press("display_1"))
check("1/32 steps: the 2-bar clip is 4 pages", (surface.step_size, surface.num_step_pages()), (0.125, 4))
run(*press("display_2"), *press("plugin"))

# Variation and Erase
run(*press("variation"), seconds=0.4)
added = sent("/live/clip/add/notes")[-1]
notes = [added[i:i + 5] for i in range(2, len(added), 5)]
check("Variation writes 3-9 kicks on 16th steps of this bar",
      (3 <= len(notes) <= 9, all(n[0] == 36 for n in notes), all(n[1] * 4 == int(n[1] * 4) and 0 <= n[1] < 4 for n in notes)),
      (True, True, True))
check("accented on the beats", all(n[3] == 120 for n in notes if n[1] == int(n[1])), True)
check("...and it's in Live's clip", sorted(n[1] for n in live.clip_notes if n[0] == 36 and n[1] < 4), sorted(n[1] for n in notes))
run(Event("button", "shift", "press"), *press("variation"), Event("button", "shift", "release"), seconds=0.4)
check("Shift + Variation clears the kick on this bar", [n for n in live.clip_notes if n[0] == 36 and n[1] < 4], [])
run(*tap(2), seconds=0.3)
run(Event("button", "erase", "press"), *tap(2), Event("button", "erase", "release"), seconds=0.3)
check("Erase + pad clears every note on step 3", sent("/live/clip/remove/notes")[-1], (1, 0, 0, 128, 0.375, 0.25))

# an empty slot: a new clip
fake_live.on_message("/live/view/set/selected_scene", 3)
fake_live.on_message("/live/track/stop_all_clips", 1)
run(seconds=0.6)
check("now on an empty slot", (live.clip_key, live.clip(1, 3)), ((1, 3), None))
check("header says a new clip", bridge.mode_detail(), "C1, bar 1/1, new clip in scene 4")
run(*tap(4, 2000), seconds=0.6)
check("the first step makes a 1-bar clip, then the note",
      (sent("/live/clip_slot/create_clip")[-1:], sent("/live/clip/add/notes")[-1:]), ([(1, 3, 4.0)], [(1, 3, 36, 1.0, 0.25, 89, False)]))
run(seconds=2.5)
check("the clip shows up and the note is read back", (live.clip(1, 3) is not None, live.clip_notes), (True, [(36, 1.0, 0.25, 89)]))
frames.append(dash.draw(0, time.monotonic()))
save_sheet([(frames[0], frames[1])], "step_preview.png")

finish()
