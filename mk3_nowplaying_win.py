"""mk3_nowplaying's system half on Windows: what's playing comes from the media session
Windows keeps for Spotify, browsers and most players (shown by its own volume flyout), and
the remote and volume are the keyboard's media keys."""
import asyncio
import threading

import mk3_platform
import mk3_win32

ART_FILE = mk3_platform.CACHE / "artwork"
SEPARATOR = "\x1f"
VOLUME_STEP = 2  # percent a press of the volume key moves it


async def _save_art(properties):
    """The session's thumbnail into ART_FILE; its location, or "" if there's none."""
    from winrt.windows.storage.streams import DataReader
    if not properties.thumbnail:
        return ""
    stream = await properties.thumbnail.open_read_async()
    reader = DataReader(stream.get_input_stream_at(0))
    size = await reader.load_async(stream.size)
    ART_FILE.write_bytes(bytes(reader.read_buffer(size)))
    return str(ART_FILE)


async def _ask():
    from winrt.windows.media.control import (GlobalSystemMediaTransportControlsSessionManager as Manager,
                                             GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
    session = (await Manager.request_async()).get_current_session()
    if not session or session.get_playback_info().playback_status != Status.PLAYING:
        return ""
    properties = await session.try_get_media_properties_async()
    try:
        art = await _save_art(properties)
    except Exception:  # no art is no reason to lose the song
        art = ""
    app = session.source_app_user_model_id or ""
    return SEPARATOR.join((app, properties.title or "", properties.artist or "", properties.album_title or "", art))


def ask():
    """Like mk3_nowplaying's osascript answer: (app, title, artist, album, art location)
    joined by SEPARATOR, or "" with nothing playing, or if Windows won't say."""
    ART_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        return asyncio.run(_ask())
    except Exception:  # the library raises all sorts; without it, there's just nothing to show
        return ""


def control(command):
    """Play/pause, next or previous, in whichever app has the media keys."""
    mk3_win32.press(command)


def change_volume(step):
    """Turn the output volume up or down by about `step` percent, in the background."""
    key = "volume_up" if step > 0 else "volume_down"
    threading.Thread(target=mk3_win32.press, args=(key, max(1, abs(step) // VOLUME_STEP)), daemon=True).start()
