#!/usr/bin/env bash
# Installs the DDJ-S1 helper as a login item (LaunchAgent) for the current user.
# Re-run it any time; it replaces the previous install. Undo with ./uninstall.sh.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
LABEL="io.github.ddj-s1-rekordbox.helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/ddj-s1-rekordbox"
PYTHON="${PYTHON:-python3}"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "This installer is for macOS only (see the README's Windows note)." >&2
  exit 1
fi
command -v "$PYTHON" >/dev/null || { echo "python3 not found. Install it (e.g. xcode-select --install) and re-run." >&2; exit 1; }

echo "==> Creating Python environment in $REPO/.venv"
"$PYTHON" -m venv "$REPO/.venv"
"$REPO/.venv/bin/python" -m pip install --quiet --upgrade pip
"$REPO/.venv/bin/python" -m pip install --quiet -r "$REPO/requirements.txt"

# Optional helper flags, e.g. HELPER_ARGS="--scale 0.8" ./install.sh
EXTRA_ARGS=""
for arg in ${HELPER_ARGS:-}; do
  EXTRA_ARGS+=$'\n'"    <string>$arg</string>"
done

echo "==> Installing login item $LABEL"
mkdir -p "$LOG_DIR" "$(dirname "$PLIST")"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$REPO/.venv/bin/python</string>
    <string>-u</string>
    <string>$REPO/ddj_s1_helper.py</string>$EXTRA_ARGS
  </array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>$LOG_DIR/helper.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/helper.log</string>
</dict>
</plist>
EOF
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "==> Waiting for the helper's MIDI ports"
for _ in $(seq 1 20); do
  if "$REPO/.venv/bin/python" -c 'import rtmidi,sys; p=rtmidi.MidiIn().get_ports(); sys.exit(0 if "PIONEER DDJ-ERGO" in p else 1)' 2>/dev/null; then
    "$REPO/.venv/bin/python" -c 'import rtmidi; print("   MIDI sources:", ", ".join(rtmidi.MidiIn().get_ports()))'
    break
  fi
  sleep 0.5
done
tail -n 3 "$LOG_DIR/helper.log" 2>/dev/null | sed 's/^/   /' || true

cat <<EOF

Done. The helper now starts at login and restarts itself if it stops.
Log: $LOG_DIR/helper.log

Next, in rekordbox (see README for details):
  1. Quit and reopen rekordbox so it sees the helper's ports.
  2. Open MIDI settings, select "PIONEER DDJ-S1", click IMPORT, pick:
       $REPO/mappings/PIONEER DDJ-S1.midi.csv
  3. Select "DDJ-S1 Jog Helper", click IMPORT, pick:
       $REPO/mappings/DDJ-S1 Jog Helper.midi.csv
  4. Leave "PIONEER DDJ-ERGO" as it is. That's the helper; rekordbox handles it.
EOF
