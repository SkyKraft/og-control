"""A stand-in for Ableton Live + AbletonOSC: answers OSC the way AbletonOSC does (including
our drum pad names addition), for a small made-up set, with beats at 124 BPM.

    fake_live.start(12000, 12001)   # listen, and reply, on these ports
    fake_live.received                # every (address, args) it was sent
"""
import threading
import time

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

# name, colour, MIDI track?, devices: [(name, [(parameter, value, min, max, quantized, unit)])]
TRACKS = [
    ("Drums", 0xFF3A6E, True, [("Drum Rack", [("Device On", 1, 0, 1, True, ""), ("Macro 1", 0.5, 0, 1, False, "%")])]),
    ("Bass", 0x3DA5FF, True, [("Operator", [("Device On", 1, 0, 1, True, "")]
                               + [(f"Osc {i}", 0.1 * i, 0, 1, False, "dB") for i in range(1, 12)]
                               + [("Algorithm", 3, 0, 10, True, "")]),
                              ("Auto Filter", [("Device On", 1, 0, 1, True, ""), ("Frequency", 0.6, 0, 1, False, "Hz"),
                                               ("Resonance", 0.3, 0, 1, False, "%")])]),
    ("Keys", 0xFFC93D, True, [("Electric", [("Device On", 1, 0, 1, True, ""), ("Mallet Volume", 0.8, 0, 1, False, "dB")])]),
    ("Vox", 0x62D96B, False, []),
    ("FX", 0xB46BFF, False, [("Reverb", [("Device On", 1, 0, 1, True, ""), ("Decay Time", 0.4, 0, 1, False, "s")])]),
    ("Pad", 0x40E0D0, True, [("Wavetable", [("Device On", 1, 0, 1, True, "")])]),
]
SCENES = 8
CLIPS = {(0, 0): "Beat A", (0, 1): "Beat B", (0, 2): "Fill", (1, 0): "Sub line", (1, 1): "Acid",
         (2, 0): "Chords", (2, 2): "Stabs", (3, 1): "Hook vocal", (4, 3): "Riser", (5, 0): "Strings long name"}
DRUM_PADS = [(36, "Kick 808"), (37, "Rim"), (38, "Snare Tight Long Name"), (42, "Closed Hat")]

received = []
notes = {(1, 0): [[36, 0.0, 0.25, 100, False], [36, 2.0, 0.25, 90, False], [38, 1.0, 0.25, 110, False]]}
lengths = {(1, 0): 8.0}
AUDIO_FILES = {}  # (track, scene) -> the file of an audio clip; set before start()
positions = set()  # clips whose play position is being listened to
state = {"tempo": 124.0, "is_playing": 0, "session_record": 0, "metronome": 0, "groove_amount": 0.0,
         "selected_track": 1, "selected_scene": 0, "selected_device": {i: 0 for i in range(len(TRACKS))}}
tracks = [{"name": n, "color": c, "mute": 0, "solo": 0, "arm": 0, "volume": 0.85, "panning": 0.0,
           "output_meter_level": 0.0, "playing_slot_index": -1, "fired_slot_index": -1, "midi": m,
           "devices": [(dn, [list(p) for p in ps]) for dn, ps in d]} for n, c, m, d in TRACKS]
reply = None


def send(address, *args):
    reply.send_message(address, list(args))


def param_text(p):
    name, value, lo, hi, quantized, unit = p
    return f"{int(value)}" if quantized else f"{value * 100:.0f} {unit}".strip()


def on_message(address, *args):
    received.append((address, args))
    parts = address.split("/")
    if address == "/live/song/get/num_tracks":
        send(address, len(tracks))
    elif address == "/live/song/get/num_scenes":
        send(address, SCENES)
    elif parts[2] == "song" and parts[3] == "start_listen":
        if parts[4] != "beat":
            send(f"/live/song/get/{parts[4]}", state[parts[4]])
    elif address in ("/live/song/start_playing", "/live/song/stop_playing"):
        state["is_playing"] = int(address.endswith("start_playing"))
        send("/live/song/get/is_playing", state["is_playing"])
    elif address in ("/live/song/set/tempo", "/live/song/set/metronome"):
        state[parts[4]] = args[0]
        send(f"/live/song/get/{parts[4]}", args[0])
    elif address in ("/live/view/start_listen/selected_track", "/live/view/get/selected_track"):
        send("/live/view/get/selected_track", state["selected_track"])
    elif address == "/live/view/set/selected_track":
        state["selected_track"] = args[0]
        send("/live/view/get/selected_track", args[0])
    elif address == "/live/view/start_listen/selected_scene":
        send("/live/view/get/selected_scene", state["selected_scene"])
    elif address == "/live/view/set/selected_scene":
        state["selected_scene"] = args[0]
        send("/live/view/get/selected_scene", args[0])
    elif address == "/live/view/get/selected_device":
        t = state["selected_track"]
        if tracks[t]["devices"]:
            send(address, t, state["selected_device"][t])
        else:
            send("/live/error", "no device")
    elif address == "/live/view/set/selected_device":
        state["selected_device"][args[0]] = args[1]
    elif address == "/live/clip_slot/create_clip":
        t, s, length = args
        CLIPS[(t, s)], notes[(t, s)], lengths[(t, s)] = "New clip", [], length
    elif address == "/live/clip_slot/delete_clip":
        CLIPS.pop((args[0], args[1]), None)
        notes.pop((args[0], args[1]), None)
    elif address == "/live/clip_slot/duplicate_clip_to":
        t, s, t2, s2 = args
        CLIPS[(t2, s2)] = CLIPS[(t, s)]
        notes[(t2, s2)] = [list(n) for n in notes.get((t, s), [])]
    elif address == "/live/clip_slot/fire":
        _fire(*args)
    elif parts[2] == "clip":
        _clip(address, (args[0], args[1]), args)
    elif parts[2] == "track":
        _track(address, parts, args)
    elif address == "/live/device/get/drum_pads/name":
        t, d = args[0], args[1]
        if tracks[t]["devices"][d][0] == "Drum Rack":
            send(address, t, d, *[v for pair in DRUM_PADS for v in pair])
    elif parts[2] == "device":
        _device(address, parts, args)


def _fire(t, s):
    tracks[t]["fired_slot_index"] = s
    send("/live/track/get/fired_slot_index", t, s)

    def start():  # clips start a little later, like on Live's launch quantization
        time.sleep(0.3)
        tracks[t]["playing_slot_index"] = s
        send("/live/track/get/playing_slot_index", t, s)
    threading.Thread(target=start, daemon=True).start()


def _clip(address, key, args):
    if key not in CLIPS:
        send("/live/error", "no clip")
    elif address == "/live/clip/get/is_audio_clip":
        send(address, *key, int(not tracks[key[0]]["midi"]))
    elif address == "/live/clip/get/file_path":
        send(address, *key, AUDIO_FILES.get(key, "")) if key in AUDIO_FILES else send("/live/error", "no file")
    elif address == "/live/clip/get/notes" and not tracks[key[0]]["midi"]:
        send("/live/error", "an audio clip has no notes")
    elif address == "/live/clip/get/notes":
        send(address, *key, *[v for n in notes.get(key, []) for v in n])
    elif address == "/live/clip/get/length":
        send(address, *key, lengths.get(key, 4.0))
    elif address == "/live/clip/add/notes":
        for i in range(2, len(args), 5):
            notes.setdefault(key, []).append(list(args[i:i + 5]))
    elif address == "/live/clip/remove/notes":
        p0, span, t0, tspan = args[2:6]
        notes[key] = [n for n in notes.get(key, []) if not (p0 <= n[0] < p0 + span and t0 <= n[1] < t0 + tspan)]
    elif address == "/live/clip/start_listen/playing_position":
        positions.add(key)
    elif address == "/live/clip/stop_listen/playing_position":
        positions.discard(key)


def _track(address, parts, args):
    t = args[0]
    tr = tracks[t]
    if parts[3] == "start_listen":
        send(f"/live/track/get/{parts[4]}", t, tr[parts[4]])
    elif parts[3] == "set":
        tr[parts[4]] = args[1]
        send(f"/live/track/get/{parts[4]}", t, args[1])
    elif address == "/live/track/get/has_midi_input":
        send(address, t, int(tr["midi"]))
    elif address == "/live/track/get/clips/name":
        send(address, t, *[CLIPS.get((t, s)) for s in range(SCENES)])
    elif address == "/live/track/get/clips/color":
        send(address, t, *[tr["color"] if (t, s) in CLIPS else None for s in range(SCENES)])
    elif address == "/live/track/get/devices/name":
        send(address, t, *[d[0] for d in tr["devices"]])
    elif address == "/live/track/get/devices/class_name":
        send(address, t, *["DrumGroupDevice" if d[0] == "Drum Rack" else d[0] for d in tr["devices"]])
    elif address == "/live/track/stop_all_clips":
        tr["playing_slot_index"] = -2
        send("/live/track/get/playing_slot_index", t, -2)


def _device(address, parts, args):
    t, d = args[0], args[1]
    params = tracks[t]["devices"][d][1]
    if parts[3] == "get" and parts[4] == "parameters":
        column = {"name": 0, "value": 1, "min": 2, "max": 3, "is_quantized": 4}[parts[5]]
        send(address, t, d, *[p[column] for p in params])
    elif address in ("/live/device/start_listen/parameter/value", "/live/device/set/parameter/value"):
        p = params[args[2]]
        if address.endswith("set/parameter/value"):
            p[1] = args[3]
        send("/live/device/get/parameter/value", t, d, args[2], p[1])
        send("/live/device/get/parameter/value_string", t, d, args[2], param_text(p))


def _beats():
    beat = 0
    while True:
        time.sleep(60 / state["tempo"])
        if state["is_playing"]:
            send("/live/song/get/beat", beat)
            beat += 1
            for t, tr in enumerate(tracks):  # wobbly meters on playing tracks
                level = 0.0 if tr["playing_slot_index"] < 0 else 0.5 + 0.4 * ((beat + t) % 3) / 2
                send("/live/track/get/output_meter_level", t, level)


def _play_positions():
    start = time.time()
    while True:
        time.sleep(0.02)
        if state["is_playing"]:
            beats_now = (time.time() - start) * state["tempo"] / 60
            for t, s in list(positions):
                if tracks[t]["playing_slot_index"] == s:
                    send("/live/clip/get/playing_position", t, s, beats_now % lengths.get((t, s), 4.0))


def start(port=11000, reply_port=11001):
    global reply
    reply = SimpleUDPClient("127.0.0.1", reply_port)
    dispatcher = Dispatcher()
    dispatcher.set_default_handler(on_message)
    server = BlockingOSCUDPServer(("127.0.0.1", port), dispatcher)
    for target in (server.serve_forever, _beats, _play_positions):
        threading.Thread(target=target, daemon=True).start()
    return server
