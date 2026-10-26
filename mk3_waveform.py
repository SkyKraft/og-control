"""Waveforms of Live's audio clips, for the screens: each file read once, on a thread, and
boiled down to the loudest and quietest sample of each column (soundfile reads wav, aiff,
flac, mp3 and more)."""
import threading
from collections import OrderedDict

import numpy as np

COLUMNS = 456        # one a pixel across the clip view
KEEP = 16            # files remembered


class Waveforms:
    def __init__(self, on_ready=None):
        self.on_ready = on_ready    # called when a file's been read
        self.done = OrderedDict()   # path -> (COLUMNS, 2) array of min, max (-1 to 1), or None if unreadable
        self.loading = set()
        self.lock = threading.Lock()

    def get(self, path):
        """The waveform of `path` if it's ready, else None (and it starts loading)."""
        if not path:
            return None
        with self.lock:
            if path in self.done:
                self.done.move_to_end(path)
                return self.done[path]
            if path not in self.loading:
                self.loading.add(path)
                threading.Thread(target=self._load, args=(path,), daemon=True).start()
        return None

    def _load(self, path):
        shape = read(path)
        with self.lock:
            self.loading.discard(path)
            self.done[path] = shape
            while len(self.done) > KEEP:
                self.done.popitem(last=False)
        if self.on_ready:
            self.on_ready()


def read(path, columns=COLUMNS):
    """The file's waveform as (columns, 2) min/max, normalised to its peak; None if it can't
    be read."""
    try:
        import soundfile
        with soundfile.SoundFile(path) as f:
            frames = f.frames
            if frames <= 0:
                return None
            per = max(1, frames // columns)
            shape = np.zeros((columns, 2), np.float32)
            column = 0
            for block in f.blocks(blocksize=per * 64, dtype="float32", always_2d=True):
                mono = block.mean(axis=1)
                for start in range(0, len(mono), per):
                    if column >= columns:
                        break
                    part = mono[start:start + per]
                    shape[column] = part.min(), part.max()
                    column += 1
            peak = float(np.max(np.abs(shape))) or 1.0
            return shape / peak
    except Exception:  # missing, unreadable or an unknown format: no waveform
        return None
