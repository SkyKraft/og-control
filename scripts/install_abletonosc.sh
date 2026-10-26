#!/bin/bash
# Install AbletonOSC (the Live control-surface script mk3_live.py talks to) into Ableton's
# User Library, at a known-good commit, with this project's patches:
#   - only listen on 127.0.0.1 (upstream listens on every network interface)
#   - /live/device/get/drum_pads/name, for drum names on the pads
#   - a reload no longer crashes when volume/pan listeners exist
# Afterwards, in Live: Preferences > Link, Tempo & MIDI > Control Surface: AbletonOSC
# (if it's already selected, set it to None and back to load the new copy).
set -euo pipefail

COMMIT=0ca68214bd62c9b5cb641ca34006cfd70ba94430
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${ABLETONOSC_DEST:-$HOME/Music/Ableton/User Library/Remote Scripts/AbletonOSC}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

git clone --quiet https://github.com/ideoforms/AbletonOSC.git "$WORK/AbletonOSC"
git -C "$WORK/AbletonOSC" checkout --quiet "$COMMIT"
git -C "$WORK/AbletonOSC" apply "$PROJECT/ableton/abletonosc-mk3.patch"
mkdir -p "$DEST"
rsync -a --exclude .git --exclude .github --exclude tests "$WORK/AbletonOSC/" "$DEST/"
echo "Installed AbletonOSC ${COMMIT:0:7} + MK3 patches to: $DEST"
