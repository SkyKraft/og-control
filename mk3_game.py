"""A memory game on the pads (Events): the MK3 plays a sequence, each pad in its own
colour and drum sound; play it back. Every round it's one longer and a little faster; a
wrong pad (or taking too long) and it's over. The screens keep the level and your best.
"""
import random

import og_mk3 as mk3
from mk3_lightshow import Frame

START_GAP = 0.55      # seconds between the sequence's pads in round 1
FASTEST_GAP = 0.22
TOO_LONG = 6.0        # seconds to play the next pad
CHEER = 0.8           # seconds of green after a round
GAME_OVER = 2.0       # seconds of red when it ends


class Game:
    def __init__(self, device, sound=None, seed=None):
        self.device = device
        self.sound = sound          # called with a pad to play its sound
        self.rng = random.Random(seed)
        self.state = "off"          # off, watch, play, cheer, over
        self.sequence = []
        self.shown = 0              # how many of the sequence have been played to you
        self.played = 0             # how many you've played back
        self.since = 0.0            # when the state (or the last step of it) began
        self.flashes = {}           # pad -> when it was lit
        self.best = 0
        self.next_frame = 0.0

    @property
    def active(self):
        return self.state != "off"

    @property
    def level(self):
        return len(self.sequence)

    def gap(self):
        return max(FASTEST_GAP, START_GAP * 0.93 ** (self.level - 1))

    def start(self, now):
        self.device.lights_held = True
        self.sequence = []
        self._next_round(now)

    def stop(self):
        if self.active:
            self.state = "off"
            self.device.lights_held = False
            self.device.show()
            self.device.show_buttons()

    def _next_round(self, now):
        self.sequence.append(self.rng.randrange(16))
        self.state, self.shown, self.played, self.since = "watch", 0, 0, now + 0.4

    def hit(self, pad, now):
        """A pad hit while the game's on."""
        self.flashes[pad] = now
        if self.sound:
            self.sound(pad)
        if self.state != "play":
            return
        if pad != self.sequence[self.played]:
            self._over(now)
            return
        self.played += 1
        self.since = now
        if self.played == len(self.sequence):
            self.best = max(self.best, self.level)
            self.state, self.since = "cheer", now

    def _over(self, now):
        self.best = max(self.best, self.level - 1)
        self.state, self.since = "over", now

    def step(self, now):
        """Call often: plays the sequence, runs the clock, and sends the lights."""
        if not self.active:
            return
        if self.state == "watch" and now >= self.since:
            if self.shown < len(self.sequence):
                pad = self.sequence[self.shown]
                self.flashes[pad] = now
                if self.sound:
                    self.sound(pad)
                self.shown += 1
                self.since = now + self.gap()
            else:
                self.state, self.since = "play", now
        elif self.state == "play" and now - self.since > TOO_LONG:
            self._over(now)
        elif self.state == "cheer" and now - self.since > CHEER:
            self._next_round(now)
        elif self.state == "over" and now - self.since > GAME_OVER:
            self.state = "over-idle"  # shows the score until Events or a pad starts again
        if now >= self.next_frame:
            self.next_frame = now + 1 / 50
            self.device.show_frame(*self.frame(now))

    def restart_if_over(self, now):
        """A pad after the game's ended starts a new one. Returns True if it did."""
        if self.state == "over-idle":
            self.start(now)
            return True
        return False

    def frame(self, now):
        f = Frame()
        for pad in range(16):
            hue = pad  # each pad its own colour, as in drum mode
            lit = now - self.flashes.get(pad, -9)
            if self.state == "cheer":
                f.light(pad, mk3.COLORS.index("green"), 1.0)
            elif self.state in ("over", "over-idle"):
                blink = self.state == "over-idle" or int((now - self.since) * 6) % 2 == 0
                f.light(pad, 0, 0.6 if blink else 0.0)
            elif lit < self.gap() * 0.8:
                f.light(pad, hue, 1.0)
            else:
                f.light(pad, hue, 0.3)  # dim: where to hit
        progress = self.played / len(self.sequence) if self.sequence and self.state == "play" else 0
        for j in range(25):  # the strip: how far through the sequence you are
            if j < progress * 25:
                f.light(16 + j, mk3.COLORS.index("cyan"), 1.0)
        strip, pads, _ = f.encode()
        return strip, pads, list(self.device.button_leds)

    def caption(self):
        """For the screens: what to do now."""
        return {"watch": "WATCH", "play": "YOUR TURN", "cheer": "NICE!", "over": "GAME OVER",
                "over-idle": "HIT A PAD TO PLAY AGAIN"}.get(self.state, "")
