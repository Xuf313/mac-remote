#!/bin/bash
LABEL="com.mac-remote.server"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "Mac Remote no longer starts at login. You can delete this folder now."
