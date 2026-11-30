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
playing on the Mac (title, artist, artwork, progress) and its play/pause, skip back/forward and progress bar control
the Mac, even with the iPhone locked. It plays a silent audio track to do this, so it stops music on the iPhone.

The info comes from macOS's own Now Playing (what Control Center shows), read through the open-source
[mediaremote-adapter](https://github.com/ungive/mediaremote-adapter) (BSD-3), which install.command downloads at a
fixed version and builds once. It works with any app that reports to Control Center: normal Dia, Safari, Chrome,
Spotify, Music, VLC, IINA… with no browser settings or special launch. It relies on a workaround for Apple's
macOS 15.4 restriction, so a macOS update could break it.

If the helper is missing or stops working, the remote falls back to asking Spotify/Music and the front browser tab via
AppleScript (browser page scripts must then be allowed; Dia needs make-dia-launcher.command).

- Check detection: `.venv/bin/python3 server.py --check-now-playing`, or see "Now playing:" lines in
  `~/Library/Logs/mac-remote.log`.

Bar under the touch area: page back / forward (⌘[ ⌘]), previous / next tab (⌃⇧⇥ ⌃⇥), previous / next desktop or full-screen app (⌃← ⌃→), full screen (⌃⌘F).
Close key closes the current tab or window (⌘W).
Edge chevrons are arrow keys; Esc; Keyboard types on the Mac (Return from its keyboard); media and volume keys at the bottom.
Settings (•••): pointer speed (how far you turn to cross the screen), Always Aim, Natural Scrolling.

`--port 9000` to change port, `--dry-run` to test without controlling the Mac.

## Second page (deck)

Swipe left on the page dots under the keys (or tap the right dot) for a grid of one-tap actions; swipe anywhere on it to
go back:

| Tile | What it does on the Mac |
|---|---|
| Screenshot | ⌘⇧3, saved wherever your screenshots go |
| Record Screen / Stop Recording | ⌘⇧5 recording toolbar (click Record with the pointer) / ⌃⌘Esc |
| Mission Control / Show Desktop | Asks the Dock directly, like the Mission Control key |
| Find in Finder | Type a name; results from Spotlight appear on the phone, tap one to show it in Finder |
| Open App | Pick from the Mac's apps (search, recent first). Tap the pin to put one on the tile with its icon; tap opens it, long-press changes it |
| Open Website | Type an address or a search (recent list below). Pin one to show its icon on the tile; long-press changes it |
| Quit | Shows the app in front: quit it, or close its window |

## Away from home (Tailscale)

Install [Tailscale](https://tailscale.com) on the Mac and the iPhone, sign in with the same account, and open
`https://<mac-tailscale-name>:8443/?token=…` (same token). Accept the certificate warning once. Nothing is opened on
your router. Settings (•••) → **Away From Home**:

- **Keep Mac Awake** (on by default): runs `caffeinate` while the remote is connected and for 30 minutes after, so the
  Mac doesn't sleep while you're away. A MacBook with its lid closed still sleeps.
- **Live Screen Preview** (off by default): a small picture of the Mac's screen in the touch area, about every 1.5 s.
  Needs System Settings → Privacy & Security → **Screen Recording** → Python on the Mac. Uses noticeably more
  mobile data (roughly 50–100 MB an hour).
- **Trackpad on Slow Connections** (Pointer group, on by default): the delay to the Mac is shown next to "Connected";
  above 160 ms round trip the remote switches to Trackpad once, or offers a Switch button if this is off.
- If the Mac can't be reached for 3 seconds, a "Can't reach your Mac" screen shows what to check (Tailscale on the
  iPhone, when the Mac was last heard from, whether the iPhone is online) and reconnects by itself.
- Media Controls turns itself off when music starts on the iPhone.
