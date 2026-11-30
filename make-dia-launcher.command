#!/bin/bash
set -euo pipefail
LAUNCHER="$HOME/Applications/Dia (Remote).app"
mkdir -p "$HOME/Applications"
rm -rf "$LAUNCHER"
osacompile -o "$LAUNCHER" <<'APPLESCRIPT'
set diaRunning to (do shell script "pgrep -x Dia >/dev/null && echo yes || echo no") is "yes"
if diaRunning then
  set flagCount to do shell script "ps -axo command | grep -c '[D]ia.*--enable-applescript-javascript' || true"
  if flagCount is "0" then
    tell application "Dia" to quit
    repeat 40 times
      if (do shell script "pgrep -x Dia >/dev/null && echo yes || echo no") is "no" then exit repeat
      delay 0.25
    end repeat
  end if
end if
do shell script "open -a Dia --args --enable-applescript-javascript"
APPLESCRIPT
DIA_APP="$(mdfind "kMDItemCFBundleIdentifier == 'company.thebrowser.dia'" | head -1)"
DIA_APP="${DIA_APP:-/Applications/Dia.app}"
DIA_ICON="$(find "$DIA_APP/Contents/Resources" -maxdepth 1 -name '*.icns' 2>/dev/null | head -1 || true)"
if [ -n "$DIA_ICON" ]; then
  cp "$DIA_ICON" "$LAUNCHER/Contents/Resources/applet.icns"
  touch "$LAUNCHER"
fi
open -R "$LAUNCHER"
cat <<TEXT
Created: $LAUNCHER

Open Dia with "Dia (Remote)" from now on (drag it to the Dock in place of Dia).
If Dia is already open without the setting, it quits Dia and reopens it with your tabs.
Optional: System Settings > General > Login Items > + > "Dia (Remote)" to start it at login.
TEXT
