#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
LABEL="com.mac-remote.server"
AGENT_PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_FILE="$HOME/Library/Logs/mac-remote.log"
USER_DOMAIN="gui/$(id -u)"

echo "Installing Mac Remote…"
if [ ! -x .venv/bin/python3 ]; then
  python3 -m venv .venv
fi
.venv/bin/python3 -m pip install --quiet --upgrade pip
.venv/bin/python3 -m pip install --quiet -r requirements.txt

ADAPTER_COMMIT="9e9dcbe4f05e322a35e818c256b3e960c3a74f28"
ADAPTER_DIR="vendor/mediaremote-adapter"
if [ ! -d "$ADAPTER_DIR/build/MediaRemoteAdapter.framework" ] || [ "$(git -C "$ADAPTER_DIR" rev-parse HEAD 2>/dev/null)" != "$ADAPTER_COMMIT" ]; then
  echo "Building the Now Playing helper (one time, about a minute)…"
  rm -rf "$ADAPTER_DIR"
  mkdir -p vendor
  if git clone --quiet https://github.com/ungive/mediaremote-adapter.git "$ADAPTER_DIR" \
    && git -C "$ADAPTER_DIR" checkout --quiet "$ADAPTER_COMMIT" \
    && .venv/bin/python3 -m pip install --quiet cmake \
    && .venv/bin/cmake -S "$ADAPTER_DIR" -B "$ADAPTER_DIR/build" -DCMAKE_BUILD_TYPE=Release >/dev/null \
    && .venv/bin/cmake --build "$ADAPTER_DIR/build" --config Release >/dev/null; then
    echo "Now Playing helper ready."
  else
    echo "Could not build the Now Playing helper. Media info will use browser scripting instead."
  fi
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$AGENT_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PROJECT_DIR/.venv/bin/python3</string>
    <string>$PROJECT_DIR/server.py</string>
  </array>
  <key>WorkingDirectory</key><string>$PROJECT_DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
    <key>MAC_REMOTE_SERVICE</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>StandardOutPath</key><string>$LOG_FILE</string>
  <key>StandardErrorPath</key><string>$LOG_FILE</string>
</dict>
</plist>
PLIST

launchctl bootout "$USER_DOMAIN/$LABEL" 2>/dev/null || true
for attempt in 1 2 3 4 5 6 7 8 9 10; do
  launchctl print "$USER_DOMAIN/$LABEL" >/dev/null 2>&1 || break
  sleep 0.5
done
SERVICE_STARTED=no
for attempt in 1 2 3 4 5; do
  if launchctl bootstrap "$USER_DOMAIN" "$AGENT_PLIST" 2>/dev/null; then
    SERVICE_STARTED=yes
    break
  fi
  sleep 1
done
if [ "$SERVICE_STARTED" = no ] && ! launchctl print "$USER_DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo "Could not start the Mac Remote service. Run install.command again, or see $LOG_FILE"
  exit 1
fi

.venv/bin/python3 server.py --print-url
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"

cat <<TEXT
Done. Mac Remote now starts by itself every time you log in.

One last step (first time only):
  System Settings > Privacy & Security > Accessibility just opened.
  Turn on the switch next to "Python" (or "python3").
  The remote starts working a few seconds later. No restart needed.

On the iPhone: open the link above in Safari, then Share > Add to Home Screen.

Log file: $LOG_FILE
To remove: double-click uninstall.command
TEXT
