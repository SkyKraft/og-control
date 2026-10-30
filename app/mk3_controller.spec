# PyInstaller spec for "OG Kontrol.app". Run it through scripts/build_app.sh, which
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
    name="OG Kontrol",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="OG Kontrol", upx=False)
app = BUNDLE(
    coll,
    name="OG Kontrol.app",
    icon=os.path.join(ROOT, "app", "icon.icns"),
    bundle_identifier="com.omeeganatra.mk3controller",  # kept from MK3 Controller
    version=VERSION,
    info_plist={
        "CFBundleName": "OG Kontrol",
        "CFBundleDisplayName": "OG Kontrol",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHumanReadableCopyright": "© 2026 Omee Ganatra. All rights reserved.",
        "LSApplicationCategoryType": "public.app-category.music",
        "LSUIElement": True,  # menu bar only: no Dock icon
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "NSAppleEventsUsageDescription": "OG Kontrol asks Spotify or Music what's playing, to show the song "
                                         "and its album art on the Maschine's screens.",
        "NSMicrophoneUsageDescription": "OG Kontrol records from your audio input onto the Maschine's pads "
                                        "when you hold Select and a pad.",
        "NSAudioCaptureUsageDescription": "OG Kontrol listens to the music your Mac plays so the "
                                          "Maschine's lights and screens can dance to the beat.",
    },
)
