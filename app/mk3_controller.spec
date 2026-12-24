# PyInstaller spec for "OG Control.app". Run it through scripts/build_app.sh, which
# first fetches and patches the Ableton Live script into build/AbletonOSC.
import os
import re

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
with open(os.path.join(ROOT, "mk3_platform.py")) as f:
    VERSION = re.search(r'^VERSION = "(.+)"', f.read(), re.M).group(1)

a = Analysis(
    [os.path.join(ROOT, "mk3_app.py")],
    pathex=[ROOT],
    binaries=[(os.path.join(ROOT, "build", "audiotap"), ".")],  # built by scripts/build_app.sh
    datas=[
        (os.path.join(ROOT, "app", "menubar.png"), "app"),
        (os.path.join(ROOT, "build", "AbletonOSC"), "AbletonOSC"),
    ],
    excludes=["tkinter", "unittest", "pydoc", "PIL.ImageTk"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OG Control",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="OG Control", upx=False)
app = BUNDLE(
    coll,
    name="OG Control.app",
    icon=os.path.join(ROOT, "app", "icon.icns"),
    bundle_identifier="com.omeeganatra.mk3controller",  # kept from MK3 Controller
    version=VERSION,
    info_plist={
        "CFBundleName": "OG Control",
        "CFBundleDisplayName": "OG Control",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHumanReadableCopyright": "© 2026 Omee Ganatra. MIT License.",
        "LSApplicationCategoryType": "public.app-category.music",
        "LSUIElement": True,  # menu bar only: no Dock icon
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "NSAppleEventsUsageDescription": "OG Control asks Spotify or Music what's playing, to show the song "
                                         "and its album art on the Maschine's screens.",
        "NSMicrophoneUsageDescription": "OG Control records from your audio input onto the Maschine's pads "
                                        "when you hold Select and a pad.",
        "NSAudioCaptureUsageDescription": "OG Control listens to the music your Mac plays so the "
                                          "Maschine's lights and screens can dance to the beat.",
    },
)
