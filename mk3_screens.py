"""Draw on the Maschine MK3's two 480x272 colour screens.

The screens sit on their own USB interface (5, bulk endpoint 0x04), separate from the
pads and buttons, so this works alongside mk3.py. Pixels are RGB565, high byte first;
display 0 is the left screen, 1 the right. Measured on the MK3: the link carries ~6-7 MB/s
and each update costs ~5 ms on top, so a full frame takes 35 ms raw. Two things cut that
down: frames are run-length encoded with the display's repeat command, and only the
rectangle that changed since the last frame is sent (the header's x, y, width and height
fields take any rectangle, pixel pairs wide). A typical frame of the HUD (~125 KB
encoded) takes ~20 ms whole; a turning knob's changes, ~7 ms.

    screens = Screens()
    screens.show(0, Image.new("RGB", (WIDTH, HEIGHT), "navy"))
"""
import libusb_package
import numpy as np
import usb.core
import usb.util
from PIL import Image, ImageChops

VID, PID = 0x17CC, 0x1600
WIDTH, HEIGHT = 480, 272
DISPLAY_INTERFACE = 5
DISPLAY_ENDPOINT = 0x04
TRANSMIT, REPEAT = 0x00, 0x01  # commands: send N pixel pairs / repeat one pixel pair N times
FRAME_END = bytes([0x03, 0, 0, 0, 0x40, 0, 0, 0])  # blit, then end of data
MIN_RUN = 4                    # shorter runs of equal pixel pairs are cheaper sent as is

# On-screen colour for each mk3.COLORS LED colour, so screen and pad colours match.
COLOR_RGB = {
    "red": (230, 45, 45), "orange": (240, 110, 35), "light_orange": (245, 150, 55),
    "warm_yellow": (245, 190, 55), "yellow": (235, 225, 55), "lime": (165, 220, 55),
    "green": (60, 200, 75), "mint": (50, 210, 145), "cyan": (40, 200, 215),
    "turquoise": (40, 160, 230), "blue": (55, 95, 240), "plum": (120, 75, 225),
    "violet": (160, 75, 225), "purple": (200, 65, 215), "magenta": (230, 55, 170),
    "fuchsia": (235, 65, 120),
}


def rgb565(image):
    """Pack an image as RGB565, high byte first."""
    r, g, b = image.convert("RGB").split()
    hi = ImageChops.add(r.point(lambda v: v & 0xF8), g.point(lambda v: v >> 5))
    lo = ImageChops.add(g.point(lambda v: (v & 0x1C) << 3), b.point(lambda v: v >> 3))
    return Image.merge("LA", (hi, lo)).tobytes()


def rgb565_array(image):
    """An image's pixels as RGB565 values: a numpy array, one row per line."""
    a = np.asarray(image.convert("RGB"), dtype=np.uint16)
    return (a[..., 0] >> 3 << 11) | (a[..., 1] >> 2 << 5) | (a[..., 2] >> 3)


def changed_box(old, new):
    """The rectangle (x, y, width, height) around every pixel that differs between two
    RGB565 frames, in whole pixel pairs; None if nothing did. One rectangle, not one per
    change: each update costs the display ~5 ms however small, more than the unchanged
    pixels in between."""
    diff = old != new
    rows, cols = np.flatnonzero(diff.any(axis=1)), np.flatnonzero(diff.any(axis=0))
    if not len(rows):
        return None
    x0, x1 = cols[0] // 2 * 2, cols[-1] // 2 * 2 + 2
    return int(x0), int(rows[0]), int(x1 - x0), int(rows[-1] + 1 - rows[0])


def pack(pixels):
    """Display commands for RGB565 pixels: each run of MIN_RUN+ identical pixel pairs
    becomes one repeat command, and everything in between is transmitted as is.

    Every command and pixel pair is a 4-byte word, so the commands are laid out as words
    with numpy, without a Python loop over the runs (a frame can have thousands)."""
    pairs = np.frombuffer(pixels, dtype=">u4")
    n = len(pairs)
    starts = np.concatenate(([0], np.flatnonzero(np.diff(pairs)) + 1))
    lengths = np.diff(np.append(starts, n))
    long = lengths >= MIN_RUN
    run_starts, run_lengths = starts[long], lengths[long]
    # what's left between the long runs is transmitted as is
    gap_starts = np.concatenate(([0], run_starts + run_lengths))
    gap_lengths = np.append(run_starts, n) - gap_starts
    gaps = gap_lengths > 0
    gap_starts, gap_lengths = gap_starts[gaps], gap_lengths[gaps]
    # both kinds of command in order along the frame: a repeat takes 2 words, a transmit 1 + its pairs
    seg_starts = np.concatenate((run_starts, gap_starts))
    seg_lengths = np.concatenate((run_lengths, gap_lengths))
    is_run = np.concatenate((np.ones(len(run_starts), bool), np.zeros(len(gap_starts), bool)))
    order = np.argsort(seg_starts, kind="stable")
    seg_starts, seg_lengths, is_run = seg_starts[order], seg_lengths[order], is_run[order]
    sizes = np.where(is_run, 2, 1 + seg_lengths)
    offsets = np.concatenate(([0], np.cumsum(sizes)[:-1]))
    out = np.empty(int(sizes.sum()), dtype=">u4")
    out[offsets] = np.where(is_run, REPEAT, TRANSMIT).astype(np.uint32) << 24 | seg_lengths.astype(np.uint32)
    out[offsets[is_run] + 1] = pairs[seg_starts[is_run]]
    raw_starts, raw_lengths, raw_offsets = seg_starts[~is_run], seg_lengths[~is_run], offsets[~is_run]
    within = np.arange(int(raw_lengths.sum())) - np.repeat(np.cumsum(raw_lengths) - raw_lengths, raw_lengths)
    out[np.repeat(raw_offsets + 1, raw_lengths) + within] = pairs[np.repeat(raw_starts, raw_lengths) + within]
    return out.tobytes()


class NoScreens:
    """Stands in for Screens when they can't be claimed (on Windows, until their USB interface
    has the WinUSB driver), so the dashboard still draws for the app's window."""

    def show(self, display, image):
        pass

    def clear(self):
        pass

    def close(self):
        pass

    def reopen(self):
        pass


class Screens:
    def __init__(self):
        self.dev = None
        self.reopen()

    def reopen(self):
        """Claim the screens; again after the MK3 has been unplugged and plugged back in."""
        if self.dev is not None:
            usb.util.dispose_resources(self.dev)
        self.shown = [None, None]  # per display: the RGB565 pixels it shows, if known
        self.dev = usb.core.find(idVendor=VID, idProduct=PID,
                                 backend=libusb_package.get_libusb1_backend())
        if self.dev is None:
            raise OSError("Maschine MK3 not found")
        usb.util.claim_interface(self.dev, DISPLAY_INTERFACE)

    def show(self, display, image):
        """Show a 480x272 image on display 0 (left) or 1 (right), sending only the
        rectangle that changed since the last one."""
        pixels = rgb565_array(image)
        last, self.shown[display] = self.shown[display], None  # unknown until it has gone
        box = (0, 0, WIDTH, HEIGHT) if last is None else changed_box(last, pixels)
        if box:
            x, y, w, h = box
            self.blit(display, pixels[y:y + h, x:x + w], x, y)
        self.shown[display] = pixels

    def blit(self, display, pixels, x, y):
        """Send RGB565 pixels (rows of an even width) to the rectangle of `display` at (x, y)."""
        h, w = pixels.shape
        header = bytes([0x84, 0, display, 0x60, 0, 0, 0, 0, x >> 8, x & 255, y >> 8, y & 255, w >> 8, w & 255, h >> 8, h & 255])
        self.dev.write(DISPLAY_ENDPOINT, header + pack(pixels.astype(">u2").tobytes()) + FRAME_END, timeout=1000)

    def clear(self):
        black = Image.new("RGB", (WIDTH, HEIGHT))
        for display in (0, 1):
            self.show(display, black)

    def close(self):
        try:
            usb.util.release_interface(self.dev, DISPLAY_INTERFACE)
        except OSError:
            pass  # already unplugged
        usb.util.dispose_resources(self.dev)
