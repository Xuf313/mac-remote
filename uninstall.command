#!/bin/bash
LABEL="com.mac-remote.server"
INSTALL_ROOT="$HOME/Library/Application Support/Mac Remote"
PROJECT_DIR="$(cd "$(dirname "$(readlink "$0" || echo "$0")")" && pwd)"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
rm -rf "$HOME/Applications/Mac Remote/Mac Remote.app"
if [ "$PROJECT_DIR" = "$INSTALL_ROOT/app" ]; then
  rm -rf "$INSTALL_ROOT" "$HOME/Applications/Mac Remote"
  echo "Mac Remote is removed."
else
  echo "Mac Remote no longer starts at login. You can delete this folder now."
fi
echo "You can also remove Mac Remote from System Settings > Privacy & Security > Accessibility and Screen Recording."
