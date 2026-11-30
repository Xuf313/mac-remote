# Mac Remote

iPhone → Mac remote: point the phone like a presentation pointer, or use it as a trackpad.

## Set up once (runs by itself after that)

1. In Finder, double-click **install.command** (first time: right-click → Open if macOS asks).
   It installs everything and makes Mac Remote start automatically every time you log in.
2. System Settings → Privacy & Security → **Accessibility** opens. Turn on **Python** (or python3).
   The remote starts working a few seconds later.
3. On the iPhone (same Wi-Fi), scan the QR code in the Terminal window, or open the
   `https://<your-mac>.local:8443/?token=…` link in Safari.
4. Safari warns about the certificate: **Show Details → visit this website → Visit Website**.
5. Tap **Continue → Allow** motion access, then **Share → Add to Home Screen**.

From then on just tap the Home Screen icon. Nothing to start on the Mac.

- Need the link again: double-click **show-link.command**.
- Stop it starting at login: double-click **uninstall.command**.
- Something wrong: see `~/Library/Logs/mac-remote.log`.
- If the status stays "Connecting…": open `https://<your-mac>.local:8443/remote.crt` on the iPhone, install the
  profile (Settings → Profile Downloaded), then enable it in Settings → General → About → Certificate Trust Settings.

Run by hand instead (for testing): `source .venv/bin/activate && python3 server.py` (grant Terminal Accessibility).

## Controls

Switch between **Point** and **Trackpad** at the top.

**Point** works like a presentation pointer: the cursor follows where the top of the iPhone points.
It uses the phone's fused orientation (gyroscope + gravity), smoothed with a One Euro filter,
at a fixed angle-to-pixel ratio, so pointing back to the same spot returns the cursor to the same place.
If aim and cursor drift apart, point at the middle of the screen and press **Center**.

| Action | Point | Trackpad |
|---|---|---|
| Move cursor | Hold touch area and aim (or **Always aim**) | Drag one finger |
| Click / double-click | Tap / double-tap | Tap / double-tap |
| Right click | Two-finger tap | Two-finger tap |
| Scroll | Swipe | Two-finger drag |
| Drag | Hold the move key while aiming | Hold the move key while dragging a finger |

**Dynamic Island / Lock Screen:** Settings (•••) → Media Controls. The iPhone's Now Playing then shows what is
playing on the Mac with its artwork and progress: Spotify, Apple Music, or video/audio on any website in the front
tab of Safari, Dia, Chrome, Arc, Brave or Edge. Play/pause, skip back/forward and dragging the progress bar control
the Mac, even with the iPhone locked. It plays a silent audio track to do this, so it stops music on the iPhone.

- The first time, macOS asks whether Python may control Spotify/Music/your browser: click **OK**.
- Websites need the browser to allow page scripts from Apple Events (title, artwork and progress for any site,
  exact seeking). Without it, YouTube shows title + thumbnail, known streaming sites show their title, and skip uses
  the arrow keys.
  Safari: Settings → Advanced → "Show features for web developers", then Develop → **Allow JavaScript from Apple Events**.
  Chrome/Brave/Edge: View → Developer → **Allow JavaScript from Apple Events**.
  Dia: double-click **make-dia-launcher.command** once, then open Dia with the "Dia (Remote)" app it creates
  (Dia only allows this when started with `--enable-applescript-javascript`).
- Sites whose player is embedded from another site (many anime/streaming mirrors) show the page title and preview
  image only; their progress can't be read.
- Check detection: `.venv/bin/python3 server.py --check-now-playing`, or see "Now playing:" lines in
  `~/Library/Logs/mac-remote.log` (errors from macOS permissions are logged there too).
- Netflix: skipping always uses the arrow keys (Netflix breaks if a script changes the position).

Bar under the touch area: page back / forward (⌘[ ⌘]), previous / next tab (⌃⇧⇥ ⌃⇥), next window (⌘`).
Edge chevrons are arrow keys; Esc; Return; Keyboard types on the Mac; media and volume keys at the bottom.
Settings (•••): pointer speed (how far you turn to cross the screen), Always Aim, Natural Scrolling.

`--port 9000` to change port, `--dry-run` to test without controlling the Mac.
