"""What differs between the systems: the version, where things are kept, and the app's log."""
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

VERSION = "1.3.1"
APP_NAME = "OG Control"
OLD_NAMES = ("OG Kontrol", "MK3 Controller")  # what it was called before, newest first: only to find its data
WINDOWS = sys.platform == "win32"
LOG_LIMIT = 2_000_000  # bytes; then the log moves to "<name>.log.1" and starts again


def _documents():
    """Windows' Documents folder, which OneDrive may have moved."""
    import ctypes
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, path) == 0:  # 5: CSIDL_PERSONAL
        return Path(path.value)
    return Path.home() / "Documents"


if WINDOWS:
    _ROAMING = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    _LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    SUPPORT = _ROAMING / APP_NAME
    CACHE = _LOCAL / APP_NAME / "Cache"
    LOG_FILE = _LOCAL / APP_NAME / "Logs" / f"{APP_NAME}.log"
    LIVE_SCRIPTS = _documents() / "Ableton" / "User Library" / "Remote Scripts"
else:
    SUPPORT = Path.home() / "Library" / "Application Support" / APP_NAME
    CACHE = Path.home() / "Library" / "Caches" / APP_NAME
    LOG_FILE = Path.home() / "Library" / "Logs" / f"{APP_NAME}.log"
    LIVE_SCRIPTS = Path.home() / "Music" / "Ableton" / "User Library" / "Remote Scripts"


def adopt_old_data(support=None):
    """On the first run under this name, take over the settings and samples saved under an
    old one. Returns the folder they came from, or None. An empty folder doesn't count as a
    run: macOS makes one as the app starts, before this."""
    support = support or SUPPORT
    if support.exists() and any(support.iterdir()):
        return None
    for name in OLD_NAMES:
        old = support.with_name(name)
        if old.is_dir():
            try:
                if support.exists():
                    support.rmdir()  # Windows can't rename onto it
                old.rename(support)
            except OSError:  # Windows, with something in it still open
                shutil.copytree(old, support, dirs_exist_ok=True)
            return old
    return None


class LogStream:
    """Stands in for stdout and stderr in the built app (there's no terminal): the bridge's
    messages, a line per note, go to a log that's kept to two files of LOG_LIMIT."""

    def __init__(self):
        self.handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=LOG_LIMIT, backupCount=1, encoding="utf-8")
        self.handler.terminator = ""

    def write(self, text):
        self.handler.handle(logging.makeLogRecord({"msg": text}))  # under its lock: two threads print

    def flush(self):
        self.handler.flush()
