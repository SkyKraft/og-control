#!/bin/bash
# Start the MK3 bridge automatically when you log in (and again if it ever stops),
# as a macOS LaunchAgent. Its output goes to ~/Library/Logs/mk3-controller.log.
#
#   scripts/install_autostart.sh            install and start it now
#   scripts/install_autostart.sh --remove   stop it and remove it
#
# While it's installed, don't also run mk3_midi.py by hand: there's only one MK3.
set -euo pipefail

LABEL=com.mk3controller.bridge
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/mk3-controller.log"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true  # stop a running copy first
if [ "${1:-}" = "--remove" ]; then
    rm -f "$PLIST"
    echo "Auto-start removed."
    exit 0
fi

mkdir -p "$(dirname "$PLIST")" "$(dirname "$LOG")"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PROJECT/.venv/bin/python</string>
        <string>-u</string>
        <string>$PROJECT/mk3_midi.py</string>
    </array>
    <key>WorkingDirectory</key><string>$PROJECT</string>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>$LOG</string>
    <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
PLIST
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "The MK3 bridge now starts at login (running now; log: $LOG)."
echo "Remove with: $0 --remove"
