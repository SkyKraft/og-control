# og-mk3

The Native Instruments Maschine MK3 from Python, talking to it directly over USB: pads,
buttons, knobs, encoder and touch strip in, every light and both colour screens out. No
Native Instruments software or custom firmware involved.

It's the driver from [OG Control](https://github.com/SkyKraft/og-control), on its own, for
building something else with an MK3.

> **0.1.0 is an early release.** Its code comes from an app used with a real MK3, but the package
> itself has only had automated tests, and nobody has tried it on Linux with an MK3. Please
> [say how it goes](https://github.com/SkyKraft/og-control/issues).

## Install

Python 3.10 or newer.

```bash
pip install og-mk3
```

With the screens, which also need NumPy, Pillow and PyUSB:

```bash
pip install "og-mk3[screens]"
```

Close Maschine and other Native Instruments software, then see what your MK3 sends:

```bash
python -m og_mk3
```

### Linux

Linux only lets root open the MK3 until you add a udev rule. Once, then unplug the MK3 and plug
it back in:

```bash
python -m og_mk3 --udev-rule | sudo tee /etc/udev/rules.d/70-og-mk3.rules
sudo udevadm control --reload-rules
```

## Use

```python
from og_mk3 import MK3

with MK3() as mk3:
    for event in mk3.events():
        if event.kind == "pad" and event.action == "hit":
            mk3.set_pad(event.target, "cyan")
            mk3.show()
        elif event.kind == "pad" and event.action == "release":
            mk3.set_pad(event.target, None)
            mk3.show()
```

To do other work in the same loop, call `mk3.poll(timeout_ms)` instead: it returns a list of
events, empty if nothing happened in time.

### Events

An `Event` has a `kind`, a `target`, an `action` and a `value`.

| kind | target | action | value |
|---|---|---|---|
| `pad` | 0-15, from the top left | `hit`, `pressure`, `release` | strength or pressure, 0-4095 |
| `button` | a name, such as `play` or `group_a` | `press`, `release` | |
| `touch` | `knob_1_touch` to `knob_8_touch`, `encoder_touch` | `press`, `release` | |
| `knob` | 1-8 | `turn` | how far, + or -; a full turn is 1000 |
| `encoder` | `main` | `turn` | steps, + or - |
| `strip` | finger 1 or 2 | `touch`, `move`, `release` | 1 (left) to 1024 (right) |
| `pot` | `mic_gain`, `headphones`, `master` | `set` | 0-4095 |
| `status` | `pedal_connected`, `mic_connected` | `on`, `off` | |

### Lights

Set as many as you like, then send them together.

| | Set | Send |
|---|---|---|
| Pads | `mk3.set_pad(0, "red", bright=True)`; `None` is off | `mk3.show()` |
| Strip | `mk3.strip_leds[0] = led_value("green")`, 25 of them | `mk3.show()` |
| Buttons | `mk3.set_button("play", 127)`, 0-127 | `mk3.show_buttons()` |

The browser, group and encoder-direction lights have colours: give those a `led_value()`.
The colour names are in `COLORS`, and the button lights' names in `BUTTON_LEDS`.

### Screens

```python
from PIL import Image
from og_mk3.screens import HEIGHT, WIDTH, Screens

screens = Screens()
screens.show(0, Image.new("RGB", (WIDTH, HEIGHT), "navy"))  # 0 is the left one, 1 the right
screens.close()
```

Each is 480x272. Only the part that changed since the last image is sent.

### Plugging and unplugging

- `connect(wait=True)` waits for the MK3 to be plugged in; `present()` says if it is.
- Once the MK3 is unplugged, reading it raises `OSError`. Open a new `MK3()` when it's back;
  `Screens` has `reopen()`.

### Without an MK3

`Decoder().decode(report)` turns raw reports into the same events, for tests and recordings.

## What it runs on

| | Pads, knobs, lights | Screens |
|---|---|---|
| macOS | Developed on a real MK3 | Developed on a real MK3 |
| Windows | Tests pass; not tried with a real MK3 | Need the WinUSB driver ([how](https://github.com/SkyKraft/og-control#windows)); not tried with a real MK3 |
| Linux | Tests pass; not tried with a real MK3, and it needs [a udev rule](#linux) | The same |

If you try one of the untested ones, please
[say how it went](https://github.com/SkyKraft/og-control/issues).

## Examples

In [examples](https://github.com/SkyKraft/og-control/tree/main/driver/examples), to use or to
start from:

- `midi.py`: the MK3 as a MIDI controller for any music program
- `osc.py`: everything it does sent over OSC, for TouchDesigner, Max, Resolume and the like
- `pads.py` and `screens.py`: the shortest use of the lights and of the screens

The USB protocol is written up in
[PROTOCOL.md](https://github.com/SkyKraft/og-control/blob/main/docs/PROTOCOL.md).

## License

[MIT](https://github.com/SkyKraft/og-control/blob/main/driver/LICENSE). An independent project: it isn't made, endorsed or supported by Native
Instruments. Maschine is their trademark, used here only to say what this works with.

Built on what [cabl](https://github.com/Drachenkaetzchen/cabl),
[maschine3-hal](https://github.com/srose-io/maschine3-hal) and
[pymikro](https://github.com/flokapi/pymikro) worked out.
