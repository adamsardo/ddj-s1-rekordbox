#!/usr/bin/env bash
# Removes the login item installed by install.sh. Leaves your rekordbox mappings alone.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
LABEL="io.github.ddj-s1-rekordbox.helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$PLIST"
rm -rf "$REPO/.venv" "$REPO/helper.mode"
echo "Helper removed. Logs are still in ~/Library/Logs/ddj-s1-rekordbox (safe to delete)."
echo "To remove the mappings too, delete these from rekordbox's MIDI settings or from"
echo "~/Library/Application Support/Pioneer/rekordbox6/MidiMappings while rekordbox is closed:"
echo "  PIONEER DDJ-S1.midi.csv, DDJ-S1 Jog Helper.midi.csv, PIONEER DDJ-ERGO.midi.csv"
