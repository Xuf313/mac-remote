#!/bin/bash
set -euo pipefail

REPOSITORY="Xuf313/mac-remote"
LABEL="com.mac-remote.server"
INSTALL_ROOT="$HOME/Library/Application Support/Mac Remote"
SHORTCUT_DIR="$HOME/Applications/Mac Remote"
AGENT_PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_FILE="$HOME/Library/Logs/mac-remote.log"
USER_DOMAIN="gui/$(id -u)"
ADAPTER_COMMIT="9e9dcbe4f05e322a35e818c256b3e960c3a74f28"
CMAKE_VERSION="4.4.5"

say() { printf '%s\n' "$*"; }

if [ "$(uname -s)" != "Darwin" ]; then
  say "Mac Remote runs on macOS only."
  exit 1
fi

if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  say "Mac Remote needs Python 3.10 or newer. Install Apple's command line tools with: xcode-select --install"
  exit 1
fi

SCRIPT_SOURCE="${BASH_SOURCE[0]:-}"
if [ -n "$SCRIPT_SOURCE" ] && [ -f "$(dirname "$SCRIPT_SOURCE")/server.py" ]; then
  PROJECT_DIR="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"
else
  VERSION="${MAC_REMOTE_VERSION:-latest}"
  if [ "$VERSION" = "latest" ]; then
    DOWNLOAD_BASE="${MAC_REMOTE_DOWNLOAD_BASE:-https://github.com/$REPOSITORY/releases/latest/download}"
  else
    DOWNLOAD_BASE="${MAC_REMOTE_DOWNLOAD_BASE:-https://github.com/$REPOSITORY/releases/download/$VERSION}"
  fi
  PROJECT_DIR="$INSTALL_ROOT/app"
  WORK_DIR="$(mktemp -d)"
  trap 'rm -rf "$WORK_DIR"' EXIT
  say "Downloading Mac Remote ($VERSION)…"
  curl -fsSL "$DOWNLOAD_BASE/mac-remote.tar.gz" -o "$WORK_DIR/mac-remote.tar.gz"
  curl -fsSL "$DOWNLOAD_BASE/mac-remote.tar.gz.sha256" -o "$WORK_DIR/mac-remote.tar.gz.sha256"
  (cd "$WORK_DIR" && shasum -a 256 -c mac-remote.tar.gz.sha256 >/dev/null) || { say "Download check failed. Nothing was installed."; exit 1; }
  mkdir -p "$PROJECT_DIR"
  chmod 700 "$INSTALL_ROOT"
  tar -xzf "$WORK_DIR/mac-remote.tar.gz" -C "$PROJECT_DIR"
fi

cd "$PROJECT_DIR"
say "Installing Mac Remote in $PROJECT_DIR…"
if [ ! -x .venv/bin/python3 ]; then
  python3 -m venv .venv
fi
.venv/bin/python3 -m pip install --quiet --upgrade pip
.venv/bin/python3 -m pip install --quiet -r requirements.txt

ADAPTER_DIR="vendor/mediaremote-adapter"
if [ ! -d "$ADAPTER_DIR/build/MediaRemoteAdapter.framework" ] || [ "$(git -C "$ADAPTER_DIR" rev-parse HEAD 2>/dev/null)" != "$ADAPTER_COMMIT" ]; then
  say "Building the Now Playing helper (one time, about a minute)…"
  rm -rf "$ADAPTER_DIR"
  mkdir -p vendor
  if command -v git >/dev/null \
    && git clone --quiet https://github.com/ungive/mediaremote-adapter.git "$ADAPTER_DIR" \
    && git -C "$ADAPTER_DIR" checkout --quiet "$ADAPTER_COMMIT" \
    && .venv/bin/python3 -m pip install --quiet "cmake==$CMAKE_VERSION" \
    && .venv/bin/cmake -S "$ADAPTER_DIR" -B "$ADAPTER_DIR/build" -DCMAKE_BUILD_TYPE=Release >/dev/null \
    && .venv/bin/cmake --build "$ADAPTER_DIR/build" --config Release >/dev/null; then
    say "Now Playing helper ready."
  else
    say "Could not build the Now Playing helper. Media info will use browser scripting instead."
  fi
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
touch "$LOG_FILE"
chmod 600 "$LOG_FILE"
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
  say "Could not start the Mac Remote service. Run the installer again, or see $LOG_FILE"
  exit 1
fi

if [ "$PROJECT_DIR" = "$INSTALL_ROOT/app" ]; then
  mkdir -p "$SHORTCUT_DIR"
  for shortcut in show-link.command uninstall.command; do
    ln -sf "$PROJECT_DIR/$shortcut" "$SHORTCUT_DIR/$shortcut"
  done
fi

.venv/bin/python3 server.py --print-url
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" || true

cat <<TEXT
Done. Mac Remote now starts by itself every time you log in.

One last step (first time only):
  System Settings > Privacy & Security > Accessibility just opened.
  Turn on the switch next to "Python" (or "python3").
  The remote starts working a few seconds later. No restart needed.

On the iPhone: open the link above in Safari, then Share > Add to Home Screen.
Anyone with that link can control this Mac. Keep it private; to change it, run:
  "$PROJECT_DIR/.venv/bin/python3" "$PROJECT_DIR/server.py" --reset-token

Show the link again: $( [ "$PROJECT_DIR" = "$INSTALL_ROOT/app" ] && echo "~/Applications/Mac Remote/show-link.command" || echo "show-link.command" )
Remove: uninstall.command   ·   Log: $LOG_FILE
TEXT
