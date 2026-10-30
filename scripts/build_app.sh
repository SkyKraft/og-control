#!/bin/bash
# Build "OG Kontrol.app" and its installer, dist/OG-Kontrol-<version>.dmg.
# Needs git, Python 3 and an internet connection (for uv, Python 3.13, the packages and
# AbletonOSC). PyInstaller doesn't support Python 3.14+ yet, so the app is built with 3.13
# in build/venv, apart from the project's own .venv.
set -euo pipefail

PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' mk3_platform.py)"
VENV=build/venv
APP="dist/OG Kontrol.app"
DMG="dist/OG-Kontrol-$VERSION.dmg"

echo "== Python 3.13 and packages"
UV="$(command -v uv || true)"
if [ -z "$UV" ]; then  # uv fetches Python 3.13; borrow it from pip if it isn't installed
    [ -x build/uv/bin/uv ] || { python3 -m venv build/uv && build/uv/bin/pip install --quiet --disable-pip-version-check uv; }
    UV=build/uv/bin/uv
fi
[ -x "$VENV/bin/python" ] || "$UV" venv --quiet --python 3.13 "$VENV"
"$UV" pip install --quiet --python "$VENV/bin/python" -r requirements.txt -r app/requirements.txt

echo "== The Ableton Live script (AbletonOSC + this project's patches)"
rm -rf build/AbletonOSC
ABLETONOSC_DEST="$PROJECT/build/AbletonOSC" scripts/install_abletonosc.sh

echo "== audiotap (hears the Mac's music, for the lights to dance to)"
swiftc -O -target arm64-apple-macos14.2 app/audiotap.swift -o build/audiotap

echo "== Icons"
[ -f app/icon.icns ] && [ -f app/menubar.png ] || "$VENV/bin/python" app/make_icons.py

echo "== $APP"
"$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --distpath dist --workpath build/pyinstaller app/mk3_controller.spec
rm -rf "dist/OG Kontrol"  # the loose copy PyInstaller leaves next to the .app
codesign --verify --deep "$APP"

echo "== $DMG"
STAGE=build/dmg
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/OG Kontrol.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -quiet -volname "OG Kontrol $VERSION" -srcfolder "$STAGE" -format UDZO "$DMG"
rm -rf "$STAGE"

echo
echo "Built $APP ($(du -sh "$APP" | cut -f1)) and $DMG ($(du -h "$DMG" | cut -f1))"
