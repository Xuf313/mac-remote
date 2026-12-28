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
BUNDLE_IDENTIFIER="io.github.xuf313.mac-remote"

say() { printf '%s\n' "$*"; }

if [ "$(uname -s)" != "Darwin" ]; then
  say "Mac Remote runs on macOS only."
  exit 1
fi

PYTHON=""
for candidate in "${MAC_REMOTE_PYTHON:-}" python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
  /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
  "$HOME/miniconda3/bin/python3" "$HOME/anaconda3/bin/python3" "$HOME/miniforge3/bin/python3" "$HOME/.pyenv/shims/python3"; do
  if [ -n "$candidate" ] && command -v "$candidate" >/dev/null 2>&1 \
    && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
if [ -z "$PYTHON" ]; then
  say "Mac Remote needs Python 3.11 or newer (python3 --version shows yours)."
  say "Get it from https://www.python.org/downloads/macos/ or with Homebrew: brew install python"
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
  say "Downloading Mac Remote ($VERSION)..."
  curl -fsSL "$DOWNLOAD_BASE/mac-remote.tar.gz" -o "$WORK_DIR/mac-remote.tar.gz"
  curl -fsSL "$DOWNLOAD_BASE/mac-remote.tar.gz.sha256" -o "$WORK_DIR/mac-remote.tar.gz.sha256"
  (cd "$WORK_DIR" && shasum -a 256 -c mac-remote.tar.gz.sha256 >/dev/null) || { say "Download check failed. Nothing was installed."; exit 1; }
  mkdir -p "$PROJECT_DIR"
  chmod 700 "$INSTALL_ROOT"
  tar -xzf "$WORK_DIR/mac-remote.tar.gz" -C "$PROJECT_DIR"
fi

cd "$PROJECT_DIR"
say "Installing Mac Remote in ${PROJECT_DIR}..."
if [ -x .venv/bin/python3 ] && ! .venv/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  rm -rf .venv
fi
if [ ! -x .venv/bin/python3 ]; then
  "$PYTHON" -m venv .venv
fi
.venv/bin/python3 -m pip install --quiet --require-hashes -r requirements.txt
if ! .venv/bin/python3 -m pip install --quiet --require-hashes -r requirements-webrtc.txt; then
  say "Could not install WebRTC. Live Screen Preview will use its WebSocket stream instead."
fi

ADAPTER_DIR="vendor/mediaremote-adapter"
if [ ! -d "$ADAPTER_DIR/build/MediaRemoteAdapter.framework" ] || [ "$(git -C "$ADAPTER_DIR" rev-parse HEAD 2>/dev/null)" != "$ADAPTER_COMMIT" ]; then
  say "Building the Now Playing helper (one time, about a minute)..."
  rm -rf "$ADAPTER_DIR"
  mkdir -p vendor
  if command -v git >/dev/null \
    && git clone --quiet https://github.com/ungive/mediaremote-adapter.git "$ADAPTER_DIR" \
    && git -C "$ADAPTER_DIR" checkout --quiet "$ADAPTER_COMMIT" \
    && .venv/bin/python3 -m pip install --quiet --require-hashes -r requirements-build.txt \
    && .venv/bin/cmake -S "$ADAPTER_DIR" -B "$ADAPTER_DIR/build" -DCMAKE_BUILD_TYPE=Release >/dev/null \
    && .venv/bin/cmake --build "$ADAPTER_DIR/build" --config Release >/dev/null; then
    say "Now Playing helper ready."
  else
    say "Could not build the Now Playing helper. Media info will use browser scripting instead."
  fi
fi

mkdir -p "$SHORTCUT_DIR"
APP_BUNDLE="$PROJECT_DIR/Mac Remote.app"
APP_EXECUTABLE="$APP_BUNDLE/Contents/MacOS/Mac Remote"
LAUNCHER_FINGERPRINT="$(cat launcher/MacRemote.m assets/MacRemote.icns | shasum -a 256 | cut -c1-16)"
if command -v clang >/dev/null && command -v codesign >/dev/null; then
  if [ ! -x "$APP_EXECUTABLE" ] || [ "$(cat "$APP_BUNDLE/Contents/Resources/fingerprint" 2>/dev/null)" != "$LAUNCHER_FINGERPRINT" ]; then
    say "Building the Mac Remote app..."
    rm -rf "$APP_BUNDLE"
    mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
    clang -O2 -fobjc-arc -o "$APP_EXECUTABLE" launcher/MacRemote.m \
      -framework Cocoa -framework CoreImage -framework ApplicationServices
    cp assets/MacRemote.icns "$APP_BUNDLE/Contents/Resources/MacRemote.icns"
    printf '%s' "$LAUNCHER_FINGERPRINT" > "$APP_BUNDLE/Contents/Resources/fingerprint"
    cat > "$APP_BUNDLE/Contents/Info.plist" <<INFO
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>Mac Remote</string>
  <key>CFBundleIdentifier</key><string>$BUNDLE_IDENTIFIER</string>
  <key>CFBundleName</key><string>Mac Remote</string>
  <key>CFBundleDisplayName</key><string>Mac Remote</string>
  <key>CFBundleIconFile</key><string>MacRemote</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>NSAppleEventsUsageDescription</key><string>Mac Remote reads what's playing so your iPhone can show and control it.</string>
</dict>
</plist>
INFO
    codesign --force --sign - --identifier "$BUNDLE_IDENTIFIER" "$APP_BUNDLE" >/dev/null 2>&1 || true
  fi
fi

OPENER_APP="$SHORTCUT_DIR/Mac Remote.app"
OPENER_EXECUTABLE="$OPENER_APP/Contents/MacOS/Mac Remote"
OPENER_FINGERPRINT="$(cat launcher/open.c assets/MacRemote.icns | shasum -a 256 | cut -c1-16)"
if command -v clang >/dev/null && [ "$(cat "$OPENER_APP/Contents/Resources/fingerprint" 2>/dev/null)" != "$OPENER_FINGERPRINT" ]; then
  rm -rf "$OPENER_APP"
  mkdir -p "$OPENER_APP/Contents/MacOS" "$OPENER_APP/Contents/Resources"
  if clang -O2 -o "$OPENER_EXECUTABLE" launcher/open.c 2>/dev/null; then
    cp assets/MacRemote.icns "$OPENER_APP/Contents/Resources/MacRemote.icns"
    printf '%s' "$OPENER_FINGERPRINT" > "$OPENER_APP/Contents/Resources/fingerprint"
    cat > "$OPENER_APP/Contents/Info.plist" <<OPENER
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>Mac Remote</string>
  <key>CFBundleIdentifier</key><string>$BUNDLE_IDENTIFIER.opener</string>
  <key>CFBundleName</key><string>Mac Remote</string>
  <key>CFBundleDisplayName</key><string>Mac Remote</string>
  <key>CFBundleIconFile</key><string>MacRemote</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
OPENER
    codesign --force --sign - --identifier "$BUNDLE_IDENTIFIER.opener" "$OPENER_APP" >/dev/null 2>&1 || true
  else
    rm -rf "$OPENER_APP"
  fi
fi

LASER_HELPER="$PROJECT_DIR/bin/laser-overlay"
LASER_FINGERPRINT="$(shasum -a 256 launcher/laser.m | cut -c1-16)"
if command -v clang >/dev/null && [ "$(cat "$LASER_HELPER.fingerprint" 2>/dev/null)" != "$LASER_FINGERPRINT" ]; then
  mkdir -p "$PROJECT_DIR/bin"
  if clang -O2 -fobjc-arc -o "$LASER_HELPER" launcher/laser.m -framework Cocoa 2>/dev/null; then
    codesign --force --sign - --identifier "$BUNDLE_IDENTIFIER.laser" "$LASER_HELPER" >/dev/null 2>&1 || true
    printf '%s' "$LASER_FINGERPRINT" > "$LASER_HELPER.fingerprint"
  else
    say "Could not build the laser pointer. Presentation mode works without it."
  fi
fi

STREAM_HELPER="$PROJECT_DIR/bin/screen-stream"
STREAM_FINGERPRINT="$(shasum -a 256 launcher/screen-stream.m | cut -c1-16)"
if command -v clang >/dev/null && [ "$(cat "$STREAM_HELPER.fingerprint" 2>/dev/null)" != "$STREAM_FINGERPRINT" ]; then
  mkdir -p "$PROJECT_DIR/bin"
  if clang -O2 -fobjc-arc -o "$STREAM_HELPER" launcher/screen-stream.m \
    -framework Foundation -framework ScreenCaptureKit -framework VideoToolbox \
    -framework CoreMedia -framework CoreVideo -framework CoreGraphics -framework QuartzCore 2>/dev/null; then
    codesign --force --sign - --identifier "$BUNDLE_IDENTIFIER.screen-stream" "$STREAM_HELPER" >/dev/null 2>&1 || true
    printf '%s' "$STREAM_FINGERPRINT" > "$STREAM_HELPER.fingerprint"
  else
    say "Could not build the video helper (needs macOS 12.3+). Live Screen Preview will use pictures instead."
  fi
fi
if [ -x "$APP_EXECUTABLE" ]; then
  PROGRAM_ARGUMENTS="<string>$APP_EXECUTABLE</string>"
  PERMISSION_NAME="Mac Remote"
else
  say "Apple's command line tools aren't installed, so permissions will go to Python instead of Mac Remote."
  say "For a safer setup, run: xcode-select --install   and then this installer again."
  PROGRAM_ARGUMENTS="<string>$PROJECT_DIR/.venv/bin/python3</string><string>$PROJECT_DIR/server.py</string>"
  PERMISSION_NAME="Python"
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
  <array>$PROGRAM_ARGUMENTS</array>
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
  for shortcut in show-link.command uninstall.command; do
    ln -sf "$PROJECT_DIR/$shortcut" "$SHORTCUT_DIR/$shortcut"
  done
fi

if [ "${MAC_REMOTE_UPDATE:-}" = "1" ]; then
  say "Mac Remote is updated to ${VERSION:-this version}."
  exit 0
fi

.venv/bin/python3 server.py --print-url
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" || true

cat <<TEXT
Done. Mac Remote now starts by itself every time you log in.

One last step (first time only):
  System Settings > Privacy & Security > Accessibility just opened.
  Turn on the switch next to "$PERMISSION_NAME".
  The remote starts working a few seconds later. No restart needed.
  If you used an older version, turn Python OFF in that list: Mac Remote no longer needs it.

On the iPhone: open the link above in Safari, then Share > Add to Home Screen.
Anyone with that link can control this Mac. Keep it private; to change it, run:
  "$PROJECT_DIR/.venv/bin/python3" "$PROJECT_DIR/server.py" --reset-token

Show the link again: $( [ "$PROJECT_DIR" = "$INSTALL_ROOT/app" ] && echo "~/Applications/Mac Remote/show-link.command" || echo "show-link.command" )
Remove: uninstall.command   |   Log: $LOG_FILE
TEXT
