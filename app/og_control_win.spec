# PyInstaller spec for OG Control on Windows: "OG Control.exe" and audiotap.exe, side by side.
# Run it through scripts/build_windows.ps1, which first fetches and patches the Ableton Live
# script into build/AbletonOSC and makes app/icon.ico.
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(ROOT, "app", "icon.ico")
UTF8 = [("X utf8", None, "OPTION")]
usb_datas, usb_binaries, usb_imports = collect_all("libusb_package")

app = Analysis(
    [os.path.join(ROOT, "mk3_app_win.py")],
    pathex=[ROOT],
    binaries=usb_binaries,
    datas=[
        (ICON, "app"),
        (os.path.join(ROOT, "build", "AbletonOSC"), "AbletonOSC"),
        *usb_datas,
    ],
    hiddenimports=[*usb_imports, "pystray._win32", "PIL._tkinter_finder", *collect_submodules("winrt")],
    excludes=["unittest", "pydoc", "AppKit", "objc", "rumps"],
)
tap = Analysis(
    [os.path.join(ROOT, "mk3_audiotap_win.py")],
    pathex=[ROOT],
    excludes=["tkinter", "unittest", "pydoc", "PIL"],
)
app_exe = EXE(PYZ(app.pure), app.scripts, [], UTF8, exclude_binaries=True, name="OG Control",
              console=False, icon=ICON, upx=False)
tap_exe = EXE(PYZ(tap.pure), tap.scripts, [], UTF8, exclude_binaries=True, name="audiotap",
              console=True, upx=False)  # for its stdout: started with no window (mk3_music.NO_WINDOW)
COLLECT(app_exe, tap_exe, app.binaries, app.datas, tap.binaries, tap.datas, name="OG Control", upx=False)
