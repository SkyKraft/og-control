# OG Control

**Created by Omee Ganatra.**

Turns a **Native Instruments Maschine MK3** into a MIDI controller and a full **Ableton Live**
controller, talking to the hardware directly over USB. No Native Instruments software or
custom firmware involved: it's a Mac menu bar app or a [Windows tray app](#windows) (or a Python program, from source).

![Pads, knobs and the strip in each mode](docs/modes.png)

- **Pads**: velocity and pressure, in drum, keyboard (8 scales) and chord modes, Note
  Repeat locked to Live's grid, Fixed Velocity. With a Drum Rack, the pads are named
  after its sounds.
- **Screens**: a neon heads-up display. Hits flash white-hot and throw sparks and
  shockwaves, the last note lands with chromatic aberration, an energy core shows its
  velocity and clicks round on Live's beat, a timeline scrolls past over Live's beat grid,
  knobs are segmented dials. Mode changes glitch and decode in. At power-on, a diagnostic
  log counts to 100%, the reactor builds itself and ignites, and its shockwave lights up
  the pads. Hard hits shake the screens and throw lightning; play hard and fast and the
  HUD heats up from cyan to red, into **overdrive**. With Live playing, the glow pumps
  on the beat. The idle HUD drifts and goes still after 3 minutes untouched.
- **Touch strip**: pitch bend, mod wheel, expression, or a scale "harp".
- **Light show**: ten seconds on every one of the MK3's 103 lights, with its own
  soundtrack, at startup; then silently, on a loop, after a minute untouched (not while
  Live plays). A heartbeat ripples out from the pads, an arpeggio spirals round them,
  snares fire shockwaves across the panel, a snare roll builds, and after a breath of
  darkness it drops into a white flash and a rainbow explosion. Any touch stops it.
  At startup and in the idle loop the screens play the power-on with it, the reactor
  igniting on the drop; from the menu's Play Light Show they dance: a spectrum analyser
  and the reactor pumping to the beat.
- **Dancing to music**: play a song on the Mac (Spotify, YouTube, anything) and, 10
  seconds after you last touched the MK3, the lights dance to it like a rig at a gig. It
  hears the kicks, snares and hi-hats apart: kicks flash the strip, snares strobe the
  buttons side to side, hats sparkle. Every 16 beats the pads change scene, picked for
  how hard the music's going (an equalizer, shockwaves off the kicks, a rainbow rolling
  on the beat, a snare strobe; a spiral or a slow breath when it's gentle). A breakdown
  builds like a riser, and when the kick drops back in: a white flash, a rainbow
  explosion and new colours. The screens show its spectrum and tempo, turn red through a
  build-up and flash and shake on the drop. It hears whatever the Mac plays, through any
  output, with no extra drivers (macOS 14.2 or newer; the first time, macOS asks to allow
  **System Audio Recording** for OG Control). Not while Live plays; any touch stops it.
- **Built-in kit** (File): no DAW needed. The pads play drums and a synth through the
  Mac's speakers or interface with a few milliseconds' latency: 808, House and Lo-fi
  kits (Shift + File for the next), each with its own synth for Keyboard and Chords.
- **Arpeggiator** (Auto): hold pads or chords and they play one note at a time, up, down,
  up-down, random or as played (Shift + Auto), at Note Repeat's rates (Auto + encoder),
  locked to Live's grid while it plays.
- **Looper** (Sampling): record what you play, press again and it loops in whole bars,
  again to overdub a layer, again to stop overdubbing. Shift + Sampling takes the last
  layer off. Loops play through MIDI and the built-in kit.
- **Sample the Mac** (Browser): the last two bars of whatever the Mac is playing, chopped
  in time onto the 16 pads (Shift + Browser: back to the kit's drums). **Record from your
  input**: hold Select and a pad. In Keyboard mode the last sample hit plays pitched.
- **Parts in key** (Variation): a bassline, then chords, then a melody over one chord
  progression in the song's key, added to the looper (Shift + Variation takes one off).
- **Song mode** (Arranger): keep loops on the pads, play them one after another as a song,
  and export it (Shift + Arranger) as a WAV and a MIDI file to `~/Music/OG Control`.
- **MIDI learn**: touch a knob and turn the encoder to change the CC it sends. Each app
  gets its own mapping, switched as you change apps.
- **Settings window** (menu: Settings…, ⌘,): light shows, theme, kit, beat genre, MIDI
  channel, velocity curve and the knob mappings per app.
- **Key Lock** (Lock): it listens to whatever the Mac is playing, works out its key, and
  Keyboard and Chords follow it, so every pad fits the song.
- **Jam Sync**: with music playing on the Mac (and Live not playing), Note Repeat, the
  arpeggiator and the looper lock to its tempo and beat.
- **Beats** (Pattern): a fresh groove in the looper to jam over: house, techno, hip hop,
  trap, dnb or reggaeton (Shift + Pattern for the next), different every time.
- **Kit effects**: with the built-in kit, the touch strip in Perform mode sweeps a filter,
  holding Macro stutters it in time (Shift: faster), and Shift + Rec (without Live)
  bounces it to a WAV in `~/Music/OG Control`.
- **Music remote**: without Live, Shift + Play / Stop / Restart are play-pause, next and
  previous in Spotify or Music; Volume + the encoder turns the Mac's volume.
- **Memory game** (Events): the pads play a sequence in their colours and sounds; play it
  back, one longer each round. Your best is kept.
- **Hit ripples**: every pad hit sends a ring of its colour across the panel's lights.
- **Themes** (Settings, or the menu): Neon Core, Crimson Gold (red and gold), Phosphor,
  Synthwave, Stealth.
- **Now Playing**: while the lights dance to Spotify or Apple Music, the right screen
  shows the song, the artist and the album art (macOS asks once to let OG Control ask
  them). The left screen changes visualizer every 32 beats: spectrum, oscilloscope,
  tunnel, particles.
- **Clip view**: with Live, the right screen shows the selected track's clip, a MIDI
  clip's notes or an audio clip's waveform, with its playhead.
- **Ableton Live** (through [AbletonOSC](https://github.com/ideoforms/AbletonOSC)): a 4x4 clip
  launcher in clip colours, a step sequencer that writes into Live's clips, device
  parameters and mixer on the knobs (named on screen), track select in track colours,
  transport, tempo, metronome, undo, Capture MIDI, and a map of the whole session.
- Settings are remembered between runs; unplugging the MK3 or restarting Live is fine.

![Clip launcher, session map and device knobs](docs/live.png)

![Power-on: diagnostics and the reactor, ignition, the shockwave, the dials' sweep](docs/boot.png)

![The light show, sketched on the MK3](docs/lightshow.gif)

## Install

1. Download `OG-Control-<version>.dmg` from [Releases](../../releases), open it and drag **OG Control** to **Applications**.
2. Quit Maschine and any other Native Instruments software (only one program can use the
   MK3), then open OG Control. Its pad grid icon appears in the menu bar; there's no
   Dock icon or window.
3. The first time, it offers to install its **Ableton Live script** (AbletonOSC with this
   project's fixes). Say yes if you use Live; it's also in the menu later.

It shows up in any music app as the MIDI device **OG Control**. Its window shows the
MK3's two screens, live and sharper than on the hardware: whatever you tap, turn or launch
on the MK3 shows there too, with whether the MK3 and Live are connected. Close the window and
the app keeps running in the menu bar; **Show Screens** in its menu brings it back (it opens
at launch if it was open when you quit).

The menu shows whether the MK3 and Live are connected and the current pad mode, and has
**Show Screens**, **Play Light Show**, **Pause**, **Install Ableton Live Script…**, **Start
at Login**, **Startup Sound**, **Light Show When Idle**, **Dance to Music** and **Hit
Ripples** (all on at first), **Theme**, the log, the
settings folder, and **About**.

## Windows

> **Not yet tried with a real MK3 on Windows.** The automated tests pass and the app opens,
> but the pads, lights, screens and MIDI haven't been tested on hardware there. If you try it,
> please open an issue and say how it went.

Windows 10 or 11, 64-bit. Run `OG-Control-<version>-Setup.exe` from [Releases](../../releases); it needs no administrator
rights. The app lives in the system tray, with the same menu as on the Mac. Quit Maschine
and any other Native Instruments software first. Two things need setting up once:

1. **MIDI ports.** Windows can't make MIDI ports by itself. Install
   [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html) and make two ports,
   named exactly **OG Control** (the pads to your music app) and **OG Control Return** (your
   music app to the pads' lights). Without them, everything but MIDI still works.
2. **The MK3's screens.** Give them Windows' WinUSB driver: in
   [Zadig](https://zadig.akeo.ie), choose Options → List All Devices, pick **Maschine MK3
   (Interface 5)**, choose **WinUSB** and press Replace Driver. Pick only Interface 5: the
   pads and buttons (Interface 4) must stay as they are. Without it, the MK3's screens stay
   dark, while the app's window shows them all the same. If Native Instruments' own software
   is to use the MK3 again, undo this in Device Manager (Uninstall device).

In Ableton Live, turn on Track for the input **OG Control**, and for the output **OG Control
Return** if tracks should light the pads.

Differences from the Mac: **Dancing to music** and **Sample the Mac** hear the built-in kit
as well as your other apps, as there's no leaving it out. **Now Playing** works with any
player that reports to Windows' media controls, and the music remote and volume press the
keyboard's media keys. The screens use Windows' own fonts. The app and installer aren't
signed, so SmartScreen warns about them: choose More info → Run anyway.

To build it, on Windows, with Python 3.12 and [Inno Setup 6](https://jrsoftware.org/isinfo.php)
(the `Windows` GitHub Actions workflow does the same, and runs the tests):

```powershell
scripts\build_windows.ps1
```

From source: `py -3.12 -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt -r app\requirements-windows.txt`,
`.venv\Scripts\python mk3_app_win.py`.

## Ableton Live setup

Ableton Live 11 or newer. In Live's **Preferences → Link, Tempo & MIDI**:

1. Set a **Control Surface** slot to **AbletonOSC**, with Input and Output **None**.
2. Under MIDI Ports, turn on **Track** for the input **OG Control** (so the pads play
   instruments), and for the output **OG Control** if you want tracks to light the pads.
   Leave Sync and MPE off on it.

## Running from source

macOS, Python 3, and Xcode's command line tools (python-rtmidi may build from source).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
scripts/install_abletonosc.sh                 # the Ableton Live script, for Live control
.venv/bin/python mk3_midi.py                  # options: --channel 1-16, --curve 0.5, --aftertouch,
                                              #   --no-sound, --no-idle-show, --no-music
```

Quit the app first if it's running: only one program can use the MK3. The bridge waits for
the MK3 if it isn't plugged in, and connects to Live (and reconnects) by itself. It creates
a virtual MIDI port called **OG Control**. `scripts/install_autostart.sh` starts it
automatically when you log in.

## Building the app

```bash
scripts/build_app.sh
```

This makes `dist/OG Control.app` and `dist/OG-Control-<version>.dmg`. It fetches
what it needs (uv, Python 3.13, the packages, AbletonOSC) into `build/`, and bundles all of
it, so the app needs nothing else installed. The version is `VERSION` in `mk3_platform.py`; the
icons are drawn by `app/make_icons.py`.

The app is signed ad hoc, which is fine on the Mac that built it. On another Mac, macOS will
say it's from an unidentified developer: right-click it and choose **Open**, or allow it in
System Settings → Privacy & Security. To hand it out without that warning, sign it with an
Apple Developer ID and notarize it.

## Controls

**Pad modes** (the active mode's button is lit; the left screen shows the layout):

| Button | Pads |
|---|---|
| Pad Mode | Drums: notes 36-51, bottom-left pad = 36 (C1). Arrows or encoder tilt left/right: next 16 notes |
| Keyboard | A scale upwards from the bottom-left pad (roots in orange). Press again: next scale |
| Chords | Each pad plays the scale's chord on that note (C, Dm, Em, ...). Press again: next scale |
| Scene | Live's clips, 4 tracks × 4 scenes. Hit to launch, Shift + pad stops the track |
| Step | Step sequencer: 16 steps of a clip on the selected MIDI track |

In Keyboard/Chords, arrows or tilting left/right change the octave; Shift + arrows or tilting
up/down change the key.

**Knobs** (each knob's job and value are shown right above it):

| Button | Knobs 1-8 |
|---|---|
| Plug-in | The selected device's parameters (press again: next device, Shift: previous) |
| Mixer | Track volumes with level meters (display button 2: panning) |
| Channel | MIDI CC 14-21 (one full turn = 0-127) |

Hold **Shift** for fine control. The 4-D encoder sends CC 22 unless something below uses it.

**Display buttons** (labelled along the top of the screens): with Live and Plug-in/Mixer
knobs they choose the parameter page (or Volume/Pan). Otherwise, or with **Shift** held,
they serve the pad mode: the 8 scales, the drum bank, scenes 1-8 (fire), or the step
size (1/32 to 1/4).

**Transport and buttons**

| Control | Without Live (MIDI) | With Live |
|---|---|---|
| Play / Rec / Stop / Restart / Tap | CC 102-106 (for MIDI mapping) | Play/stop, session record, stop (Shift: all clips), back to start, tap tempo |
| Shift + Tap | | Metronome |
| Shift + Rec | | Capture MIDI |
| Tempo / Swing / Volume + encoder | | Tempo (Shift: 0.1), groove, selected track volume |
| Group A-H | MIDI channel 1-8 | Select track (lit in track colours); the selected MIDI track is armed. Hold Mute/Solo + group: mute/solo |
| Note Repeat + pads | Rolls at the tempo; harder pressure = louder. Encoder while holding: rate | Same, locked to Live's grid |
| Fixed Vel | Every hit at velocity 127 | |
| Erase + pad | | Delete a clip (Scene) / clear a step (Step). Shift + Erase: undo |
| Duplicate + pad | | Copy a clip into the next empty slot below (Scene). Shift + Duplicate: redo |
| Pitch / Mod / Perform / Notes | Touch strip: pitch bend (springs back), CC 1, CC 11, scale harp | |
| File | Built-in kit on/off (Shift: next kit) | |
| Auto | Arpeggiator on/off (Shift: next pattern; hold + encoder: rate) | |
| Sampling | Looper: record, loop, overdub, stop overdubbing (Shift: undo a layer) | |
| Settings | Next theme (Shift: previous) | |
| Lock | Key Lock: Keyboard/Chords follow the Mac's music's key | |
| Browser | Sample the Mac onto the pads (Shift: back to the drums) | |
| Select + pad (hold) | Record from the audio input onto the pad | |
| Variation | Add a bassline / chords / melody in key to the looper (Shift: take one off) | (Step mode: a rhythm) |
| Arranger | Song mode (Shift: export WAV + MIDI; Select + Arranger: empty the song) | |
| Knob touched + encoder | MIDI learn: the knob's CC, for the app in front | |
| Pattern | A fresh beat in the looper (Shift: next genre) | |
| Macro (hold) | Stutter the built-in kit (Shift: 1/16) | |
| Events | Memory game on/off | |
| Shift + Rec | Bounce the built-in kit to a WAV | (Capture MIDI) |
| Shift + Play / Stop / Restart | Spotify or Music: play-pause / next / previous | (as above) |
| Volume + encoder | The Mac's volume | (track volume) |
| Encoder tilts | Octave / key / drum bank | Scroll the clip grid (Scene); bar and note (Step) |

**Step sequencer** (Step): it edits the clip playing on the selected track, else the
selected scene's slot (an empty one gets a new 1-bar clip). Hit a pad to add the note you
last played there (harder = louder); hit it again to remove it. Encoder or tilt up/down:
which note; arrows: which bar; Follow: pages follow the playhead; **Variation**: a fresh
rhythm for that note (Shift: clear it).

![Step mode](docs/step.png)

## Settings

Mode, scale, key, octave, drum bank, strip mode, channel, knob values and the Live knob and
step settings are saved and restored on the next run: by the app in
`~/Library/Application Support/OG Control/settings.json`, from source in
`mk3_settings.json`. Delete the file to start fresh. The app logs to
`~/Library/Logs/OG Control.log`.

## How it works

| File | |
|---|---|
| [`driver/`](driver) | **og-mk3**, the driver, as a package any Python project can use: the MK3 over USB HID (pads, buttons, knobs, encoder, strip, every light), and its two 480x272 screens over USB bulk transfers |
| `mk3_dashboard.py` | What the screens show: the HUD, drawn with Pillow at 2x with a bloom, animated on a thread |
| `mk3_live.py` | A mirror of the Live set over OSC (AbletonOSC), and the MK3-to-Live mapping |
| `mk3_midi.py` | The bridge: pad modes, MIDI, lights, settings, and the main loop |
| `mk3_app.py` | The menu bar app: runs the bridge on a thread (rumps); packaged by `app/mk3_controller.spec` |
| `mk3_window.py` | The app's window: the dashboard's frames, mirrored live at 2x (AppKit) |
| `mk3_lightshow.py` | The light show: one score drives a numpy-synthesized soundtrack (cached as a WAV, played with afplay) and every light |
| `mk3_fx.py` | Hit ripples over the bridge's lights |
| `mk3_kit.py` | The built-in kit: drums and synths made with numpy, mixed and played through sounddevice |
| `mk3_looper.py` | The looper: layers of recorded notes, played back in time |
| `mk3_nowplaying.py` | What Spotify or Music is playing (AppleScript), with its album art |
| `mk3_waveform.py` | Audio clips' waveforms, read with soundfile, for the clip view |
| `mk3_patterns.py` | Beats by genre, and bass, chords and melodies in key, for the looper |
| `mk3_sampler.py` | Sampling the Mac's sound or the audio input onto the pads |
| `mk3_song.py` | Song mode, and exporting songs as WAV and MIDI |
| `mk3_settings_window.py` | The app's Settings window |
| `mk3_game.py` | The memory game |
| `mk3_music.py` | Dancing to the Mac's music: `app/audiotap.swift` (a Core Audio process tap) pipes in what's playing; beats, tempo and a spectrum come out, for the lights and the screens |

**Building something else with an MK3?** Use [og-mk3](driver) from Python. The hardware's
protocol is written up in [docs/PROTOCOL.md](docs/PROTOCOL.md), for other languages. In short, as found on this MK3 and in the projects credited below: pad reports list
events (3 bytes each) up to the first all-zero slot; anything after it is stale. A press
starts with a hit, or a "soft touch" if it starts gently. The touch strip's position is in
bytes 30-31 (1-1024, 0 = untouched). The screens take RGB565, high byte first, and a
"repeat pixels" command that makes frames ~3x faster to send.

## Testing

```bash
.venv/bin/python tests/run_all.py
```

No hardware or Ableton needed: a fake AbletonOSC (`tests/fake_live.py`) stands in for Live,
on ports 12000/12001. Rendered screens land in `tests/output/`. To check the decoder against
your own playing, record with `tests/record_pads.py` and `test_pad_capture.py` replays it.
The app's window needs PyObjC, so `test_window.py` is skipped unless it runs with the app's
Python: `build/venv/bin/python tests/run_all.py` (after `scripts/build_app.sh`).

## Troubleshooting

- **"Waiting for the Maschine MK3"** (a **!** by the menu bar icon in the app): it's
  unplugged, or Native Instruments software (or another copy of the bridge) has it.
- **Live features don't appear**: check AbletonOSC is the Control Surface and Live's status
  bar said it's listening on port 11000. If AbletonOSC stops answering, set its Control
  Surface slot to None and back.
- **No sound from Live**: if Live started without your audio interface, its audio engine
  is off; pick the device in Preferences → Audio.
- **Pads don't play a track**: the track must be armed (selecting it from the MK3 does that)
  and listen to OG Control (or All Ins).

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Most of it needs
no MK3.

## License

[MIT](LICENSE). The packaged apps also bundle libraries under their own licenses, among them
libusb and libsndfile (LGPL 2.1) and, on Windows, pystray (LGPL 3).

OG Control is an independent project. It isn't made, endorsed or supported by Native
Instruments or Ableton; Maschine and Ableton Live are their trademarks.

## Credits

Created by **Omee Ganatra**.

Hardware protocol from [cabl](https://github.com/Drachenkaetzchen/cabl),
[maschine3-hal](https://github.com/srose-io/maschine3-hal) and
[pymikro](https://github.com/flokapi/pymikro); Live control through
[AbletonOSC](https://github.com/ideoforms/AbletonOSC) (MIT), patched by
`ableton/abletonosc-mk3.patch`, and bundled in the app with its license. The app is built
with [rumps](https://github.com/jaredks/rumps) and [PyInstaller](https://pyinstaller.org).
