# Changelog

## Unreleased

- The MK3 driver is now a package of its own, [og-mk3](driver), that other projects can
  install. The app works as before. Running from source? Run
  `pip install -r requirements.txt` again; `python mk3.py` is now `python -m og_mk3`.

## 1.3.1

- **A new name: OG Control.** The first time it opens, it takes over your settings, samples
  and Start at Login. What it can't change for you:
  - Mac: delete the old app from Applications.
  - In your music app, turn on the MIDI input **OG Control** (it was under the old name).
  - Windows: rename your two loopMIDI ports to **OG Control** and **OG Control Return**.
  - Songs and bounces are saved in `~/Music/OG Control`; earlier ones stay where they are.
- Three screen themes have new names: Neon Core, Crimson Gold and Phosphor. If you used one,
  choose it again.
- Open source, under the MIT license.
- `docs/PROTOCOL.md`: the MK3's USB protocol, written up.

## 1.2.0

- **Windows**: a system tray app and installer, built by `scripts/build_windows.ps1`. See
  the README for its setup (loopMIDI, and WinUSB for the screens) and how it differs.
- Fixed: a selected Live track could stay unarmed if Live said it was selected before
  saying it takes MIDI.

## 1.1.2

- Fixed: the app could close at launch when it was reopened right after quitting (or just
  after another MIDI app quit). macOS's MIDI service sometimes refuses new clients for a
  moment then, and the MIDI library aborted instead of reporting it. OG Control now asks
  the MIDI service first and waits until it's ready.

## 1.1.1

The light show reworked, and fixes from testing on the MK3.

- The startup and idle light show keeps in step with the screens' power-on: a bright
  flash and a radar sweep through the heartbeat, the pads drawn in on the arpeggio, the
  left-hand buttons checking in with the diagnostics, the display buttons counting up,
  and the pads landing in their colours after the drop. Each idle round looks different.
- Loops snap to whole bars.
- Sampling, Pattern and Variation in Scene or Step mode switch the pads to drums.
- Song mode shows its empty slots and says what to do.
- Sample the Mac chops to Live's beat while Live plays.

## 1.1.0

Sampling, songs and a Settings window, on top of 1.0.

- **Sample the Mac** (Browser): the last two bars of whatever's playing, chopped in time
  onto the pads. **Record from the audio input** onto a pad (hold Select and the pad). In
  Keyboard mode the last sample hit plays pitched.
- **Parts in key** (Variation): a bassline, chords and a melody over one progression in
  the song's key, layered onto the looper.
- **Song mode** (Arranger): loops kept on the pads, played as a song, exported as WAV and
  MIDI.
- **MIDI learn**: touch a knob, turn the encoder; mappings kept per app.
- **Settings window** (⌘,).
- The tempo of the Mac's music is now judged by autocorrelation: steadier, and right more
  often.
- Fixed: tests could write to the real samples and export folders.

## 1.0.0

The first release: the MK3 as a MIDI and Ableton Live controller with a neon
HUD and a ten-second power-on, light shows and lights that dance to the Mac's music, Now
Playing and visualizers, themes, a built-in kit and synth, arpeggiator, looper, beats,
kit effects and bounce, Key Lock and Jam Sync, hit ripples, a music remote and a memory
game.
