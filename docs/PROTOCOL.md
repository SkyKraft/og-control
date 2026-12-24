# The Maschine MK3's USB protocol

What this project knows about talking to the MK3 directly, for anyone writing their own
driver. In Python, the [og-mk3 package](../driver) already does all this. It describes what
`controls.py` and `screens.py` there do, on one MK3; if yours differs,
please open an issue. Offsets count from the report ID, which is byte 0.

USB vendor `0x17CC`, product `0x1600`.

| Interface | Carries | How |
|---|---|---|
| 4 | Pads, buttons, knobs, encoder, strip, lights | HID reports |
| 5 | The two screens | Bulk transfers to endpoint `0x04` |

They are separate, so one program can use the screens while another reads the pads. Native
Instruments' software must be closed.

## Input report `0x01`: controls (42 bytes)

Sent when something changes. Ask for it once with a HID *get input report* to learn the
starting state.

| Bytes | What |
|---|---|
| 1-10 | Buttons and touches, one bit each, bit 0 first: the table is `BUTTON_BITS` in `controls.py` |
| 11 | Main encoder position, low 4 bits, wrapping |
| 12-27 | Knobs 1-8, 16-bit little-endian, 0-999, endless and wrapping |
| 28-29 | A counter |
| 30-31 | Touch strip, first finger, little-endian: 1 (left) to 1024 (right), 0 = not touched |
| 32-33 | Touch strip, second finger |
| 36-41 | Mic gain, headphones and master pots, 16-bit little-endian, 12-bit values |

Untouched knobs drift by a few steps, and the pots are noisy: ignore small changes.
The bits marked `None` in `BUTTON_BITS` haven't been identified.

## Input report `0x02`: pads (64 bytes)

Up to 21 entries of 3 bytes, from byte 1:

| Byte | What |
|---|---|
| 0 | Pad, 0-15 from the **top left**, row by row |
| 1 | High 4 bits: the entry's type. Low 4 bits: the value's high bits |
| 2 | The value's low 8 bits (so 0-4095) |

| Type | Meaning |
|---|---|
| 0 | Soft touch: a press that starts gently |
| 1 | Hit; the value is how hard |
| 2 | Release after a soft touch |
| 3 | Release after a hit |
| 4 | Pressure while held |

**The list ends at the first all-zero entry.** What follows is left over from earlier
reports; reading it gives phantom hits.

## Output report `0x80`: button lights (63 bytes)

One byte per light after the ID, in the order of `BUTTON_LEDS` in `controls.py`. Most take a
brightness, 0-127. The browser, group and encoder-direction lights take an indexed colour.

## Output report `0x81`: strip and pad lights (42 bytes)

25 strip lights, then 16 pads, each an indexed colour.

**Indexed colours**: `4 * (hue + 1)`, plus 2 for full brightness; 0 is off. Hues 0-15 are
red, orange, light orange, warm yellow, yellow, lime, green, mint, cyan, turquoise, blue,
plum, violet, purple, magenta, fuchsia.

## Screens

Two, 480x272, RGB565 with the **high byte first**. One bulk transfer updates one rectangle:

1. A 16-byte header: `84 00 DD 60 00 00 00 00`, where `DD` is the screen (0 left, 1 right),
   then x, y, width and height, each 16-bit big-endian. Keep x and the width even.
2. Commands. Each starts with a 4-byte word: the command in the first byte, then a count of
   **pixel pairs** in the other three, big-endian.
   - `00`: that many pixel pairs follow, 4 bytes each
   - `01`: one pixel pair follows, and is repeated that many times
3. The end: `03 00 00 00 40 00 00 00`.

Measured here, the link carries about 6-7 MB/s and every update costs about 5 ms on top. A
raw full frame takes about 35 ms. Repeats for flat areas, and sending one rectangle around
everything that changed, bring a whole HUD frame to about 20 ms and a turning knob to 7 ms.

## Credits

Some of this was worked out by [cabl](https://github.com/Drachenkaetzchen/cabl),
[maschine3-hal](https://github.com/srose-io/maschine3-hal) and
[pymikro](https://github.com/flokapi/pymikro); the rest by watching the device.
