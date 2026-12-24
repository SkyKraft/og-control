"""What Spotify or Apple Music is playing, for the screens while the lights dance: the song,
the artist and the album art. And a remote for them (play/pause, next, previous), and the
Mac's volume.

Asked with AppleScript every couple of seconds, and only of an app that's already running
(asking would open it otherwise, or ask where it is if it isn't installed). The first
time, macOS asks to let OG Control control Spotify or Music; without that, there's simply
nothing to show.
"""
import io
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import NamedTuple

from PIL import Image

import mk3_platform

EVERY = 2.0          # seconds between asks
ART_FILE = mk3_platform.CACHE / "artwork"
SEPARATOR = "\x1f"

APPS = {  # process name: the script asking it, run only while it's running
    "Spotify": '''
tell application "Spotify"
    if player state is playing then
        set t to current track
        set sep to (ASCII character 31)
        return "spotify" & sep & (name of t) & sep & (artist of t) & sep & (album of t) & sep & (artwork url of t)
    end if
end tell
return ""
''',
    "Music": f'''
tell application "Music"
    if player state is playing then
        set t to current track
        set sep to (ASCII character 31)
        set art to ""
        try
            set f to open for access (POSIX file "{ART_FILE}") with write permission
            set eof f to 0
            write (raw data of artwork 1 of t) to f
            close access f
            set art to "{ART_FILE}"
        on error
            try
                close access f
            end try
        end try
        return "music" & sep & (name of t) & sep & (artist of t) & sep & (album of t) & sep & art
    end if
end tell
return ""
''',
}


class Track(NamedTuple):
    title: str
    artist: str
    album: str
    art: object = None   # a PIL image, or None


def parse(output):
    """osascript's answer as (app, title, artist, album, art location), or None."""
    fields = output.strip("\n").split(SEPARATOR)
    return fields if len(fields) == 5 and fields[1] else None


def load_art(location):
    """The album art from a URL (Spotify) or a file (Music), or None."""
    if not location:
        return None
    try:
        if location.startswith("http"):
            with urllib.request.urlopen(location, timeout=5) as response:
                data = response.read()
        else:
            data = Path(location).read_bytes()
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (OSError, ValueError):
        return None


class NowPlaying:
    """Asks on a thread while `wanted` is set; `track` is the latest answer (or None)."""

    def __init__(self, ask=None):
        self.ask = ask or SYSTEM_ASK or self._osascript
        self.wanted = False
        self.track = None
        self.key = None      # (title, artist, album) of the art loaded
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def close(self):
        self.running = False

    def _run(self):
        while self.running:
            if self.wanted:
                self.update()
            else:
                self.track = None
            time.sleep(EVERY)

    def update(self):
        fields = parse(self.ask())
        if not fields:
            self.track = None
            return
        _, title, artist, album, art = fields
        key = (title, artist, album)
        if key != self.key or self.track is None:  # a new song (or back from a pause): its art, once
            self.key = key
            self.track = Track(title, artist, album, load_art(art))

    @staticmethod
    def _osascript():
        ART_FILE.parent.mkdir(parents=True, exist_ok=True)
        for app, script in APPS.items():
            try:
                if subprocess.run(["pgrep", "-xq", app]).returncode:
                    continue  # not running
                answer = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5).stdout
            except (OSError, subprocess.TimeoutExpired):
                continue
            if answer.strip():
                return answer
        return ""


COMMANDS = {"playpause": "playpause", "next": "next track", "previous": "previous track"}


def control(command):
    """Play/pause, next or previous in whichever of Spotify and Music is running (Spotify
    first), in the background."""
    def run():
        for app in APPS:
            if subprocess.run(["pgrep", "-xq", app]).returncode == 0:
                subprocess.run(["osascript", "-e", f'tell application "{app}" to {COMMANDS[command]}'],
                               capture_output=True, timeout=5)
                return
    threading.Thread(target=run, daemon=True).start()


def change_volume(step):
    """Turn the Mac's output volume up or down by `step` percent, in the background."""
    script = f"set volume output volume ((output volume of (get volume settings)) + {step})"
    threading.Thread(target=lambda: subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5),
                     daemon=True).start()


SYSTEM_ASK = None  # how to ask, where it isn't the Mac's AppleScript
if mk3_platform.WINDOWS:
    from mk3_nowplaying_win import ask as SYSTEM_ASK, change_volume, control  # noqa: F811
