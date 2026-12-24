"""Turn the MK3 into a plain MIDI controller for any music program.

Needs python-rtmidi (pip install python-rtmidi). On macOS and Linux it makes a MIDI port called
"og-mk3". Windows can't make ports: install loopMIDI, make one called "og-mk3" and run this.

Pads play notes 36-51 from the bottom left, with velocity and per-pad pressure. The knobs are
controllers 16-23 and the touch strip is the mod wheel.
"""
import sys

from og_mk3 import KNOB_RANGE, MK3, STRIP_RANGE

NOTE_ON, NOTE_OFF, PRESSURE, CONTROL = 0x90, 0x80, 0xA0, 0xB0
knobs = {knob: 64.0 for knob in range(1, 9)}  # the MK3 sends movement; MIDI wants a position


def pad_note(pad):
    """Pads are numbered from the top left, notes from the bottom left."""
    row, column = divmod(pad, 4)
    return 36 + (3 - row) * 4 + column


def midi_message(event):
    """The MIDI message for an event, or None."""
    if event.kind == "pad":
        note, level = pad_note(event.target), event.value * 127 // 4095
        if event.action == "hit":
            return [NOTE_ON, note, max(1, level)]  # velocity 0 would mean note off
        if event.action == "pressure":
            return [PRESSURE, note, level]
        return [NOTE_OFF, note, 0]
    if event.kind == "knob":
        level = knobs[event.target] + event.value * 128 / KNOB_RANGE  # one full turn is the whole range
        knobs[event.target] = min(127.0, max(0.0, level))
        return [CONTROL, 15 + event.target, int(knobs[event.target])]
    if event.kind == "strip" and event.target == 1 and event.action != "release":
        return [CONTROL, 1, event.value * 127 // STRIP_RANGE]
    return None


def open_port():
    import rtmidi

    port = rtmidi.MidiOut()
    if sys.platform != "win32":
        port.open_virtual_port("og-mk3")
        return port
    for number, name in enumerate(port.get_ports()):
        if name.startswith("og-mk3"):
            port.open_port(number)
            return port
    sys.exit('No MIDI port called "og-mk3": make one in loopMIDI first.')


def main():
    port = open_port()
    with MK3() as mk3:
        try:
            for event in mk3.events():
                message = midi_message(event)
                if message:
                    port.send_message(message)
                if event.kind == "pad" and event.action != "pressure":
                    mk3.set_pad(event.target, "cyan" if event.action == "hit" else None)
                    mk3.show()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
