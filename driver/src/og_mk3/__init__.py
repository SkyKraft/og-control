"""og-mk3: the Maschine MK3 from Python, talking to it directly over USB.

    from og_mk3 import MK3

    with MK3() as mk3:
        for event in mk3.events():
            print(event)

The two screens are in og_mk3.screens, which needs the "screens" extra.
"""
from .controls import (BUTTON_LEDS, COLOR_RGB, COLORS, KNOB_RANGE, MK3, PAD_HIT, PAD_PRESSURE, PAD_RELEASE,
                       PAD_SOFT_TOUCH, PAD_TOUCH_RELEASE, PID, POTS, STRIP_RANGE, VID, Decoder, Event, connect,
                       led_value, present)

__version__ = "0.1.0"
__all__ = ["BUTTON_LEDS", "COLOR_RGB", "COLORS", "KNOB_RANGE", "MK3", "PAD_HIT", "PAD_PRESSURE", "PAD_RELEASE",
           "PAD_SOFT_TOUCH", "PAD_TOUCH_RELEASE", "PID", "POTS", "STRIP_RANGE", "VID", "Decoder", "Event", "connect",
           "led_value", "present"]
