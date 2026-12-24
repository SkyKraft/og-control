"""The bits of Windows the app needs, through ctypes and winreg: which apps are open, one
copy at a time, Start at Login, and the media and volume keys."""
import ctypes
import sys
import winreg
from ctypes import wintypes
from pathlib import Path

from mk3_platform import OLD_NAMES

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "OG Control"
MUTEX = "Local\\OGControlOneCopy"
ERROR_ALREADY_EXISTS = 183
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
KEYEVENTF_KEYUP = 2
KEYS = {"playpause": 0xB3, "next": 0xB0, "previous": 0xB1, "volume_up": 0xAF, "volume_down": 0xAE}
HIDDEN_APPS = {"explorer", "applicationframehost", "textinputhost", "shellexperiencehost", "searchhost",
               "startmenuexperiencehost", "systemsettings"}  # own windows, but not apps to map knobs for

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]


def _app_of(window):
    """The name of the program a window belongs to ("Ableton Live 12 Suite"), or None."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return None
    try:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            return None
        return Path(path.value).stem
    finally:
        kernel32.CloseHandle(process)


def front_app():
    window = user32.GetForegroundWindow()
    return _app_of(window) if window else None


def running_apps():
    """The names of the programs with a window on the screen."""
    names = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window, _):
        if user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            name = _app_of(window)
            if name and name.lower() not in HIDDEN_APPS:
                names.add(name)
        return True

    user32.EnumWindows(look, 0)
    return names


def first_copy():
    """Whether this is the only copy running: there's only one MK3. The mutex lasts as long
    as the process, which keeps its handle by never closing it."""
    made = kernel32.CreateMutexW(None, False, MUTEX)
    return bool(made) and ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def starts_at_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
        return True
    except OSError:
        return False


def set_start_at_login(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            winreg.DeleteValue(key, RUN_VALUE)


def update_start_at_login(old_names=OLD_NAMES):
    """Start at Login, if it was turned on under an old name, opens this app instead."""
    for name in old_names:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except OSError:
            continue  # it wasn't on
        set_start_at_login(True)


def press(name, times=1):
    """Press a media or volume key, for whichever app is listening."""
    for _ in range(times):
        user32.keybd_event(KEYS[name], 0, 0, 0)
        user32.keybd_event(KEYS[name], 0, KEYEVENTF_KEYUP, 0)
