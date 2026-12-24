"""Hit ripples: every pad you hit sends a ring of its colour out across the MK3's lights,
the strip and the buttons, harder hits further and brighter, like the screens' shockwaves.

They're drawn over the bridge's own lights (which mk3.MK3 remembers while
lights_held is set) and lit lights stay as they are, so a ripple passes over the panel
without hiding what's on it; when the last one's gone the bridge's lights go back.
"""
import math

import og_mk3 as mk3
from mk3_lightshow import COLORED, PADS, PLACES, Frame

FPS = 50
SPEED = 130          # panel units (the MK3 is ~100 wide) a second
WIDTH = 10           # the ring's thickness
LIFE = 0.7           # seconds a ripple lasts at full strength


class HitLights:
    def __init__(self, device, options=None):
        self.device = device
        self.options = options if options is not None else {"ripples": True}
        self.ripples = []      # (start, centre (x, y), hue 0-16, strength 0-1)
        self.next_frame = 0.0

    @property
    def active(self):
        return bool(self.ripples)

    def hit(self, pad, color, strength, now):
        """Pad `pad` was hit at `strength` 0-1; `color` is one of mk3.COLORS."""
        if not self.options.get("ripples") or color not in mk3.COLORS:
            return
        self.ripples.append((now, PLACES[pad], mk3.COLORS.index(color), max(0.3, strength)))
        self.ripples = self.ripples[-6:]  # a drum roll: the newest few

    def cancel(self):
        """Let go of the lights at once (a light show is taking them)."""
        self.ripples = []

    def step(self, now):
        """Call often: sends the next frame while ripples are out, and gives the lights back
        to the bridge when they've all gone."""
        self.ripples = [r for r in self.ripples if now - r[0] < LIFE * r[3] + 0.1]
        if not self.ripples:
            if self.device.lights_held and self.next_frame:
                self.next_frame = 0.0
                self.device.lights_held = False
                self.device.show()
                self.device.show_buttons()
            return
        if now < self.next_frame:
            return
        self.next_frame = now + 1 / FPS
        self.device.lights_held = True
        self.device.show_frame(*self.frame(now))

    def frame(self, now):
        """The bridge's lights with the ripples over them: (strip, pads, buttons)."""
        f = Frame()
        for start, centre, hue, strength in self.ripples:
            age = now - start
            radius = age * SPEED * (0.6 + 0.4 * strength)
            fade = max(0.0, 1 - age / (LIFE * strength))
            for i, place in enumerate(PLACES):
                if i in PADS:
                    continue  # the pads show what's being played
                closeness = 1 - abs(math.dist(place, centre) - radius) / WIDTH
                if closeness > 0:
                    f.light(i, hue, strength * fade * closeness)
        strip, pads, buttons = f.encode()
        base = self.device
        return ([b or r for b, r in zip(base.strip_leds, strip)], list(base.pad_leds),
                [b or r if COLORED[41 + i] else max(b, r) for i, (b, r) in enumerate(zip(base.button_leds, buttons))])
