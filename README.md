# Mac Remote

Turn your iPhone into a remote for your Mac: point it like a presentation pointer or use it as a trackpad, control
media from the Lock Screen and Dynamic Island, and run one-tap actions. Everyone installs it on their own Mac and
uses their own iPhone; nothing goes through anyone else's computer or any server.

## Install

On the Mac, open Terminal and paste:

```bash
curl -fsSL https://github.com/Xuf313/mac-remote/releases/latest/download/install.sh | bash
```

It downloads only the app (checked against a published SHA-256; every Python package is checked against a locked
checksum), installs it in `~/Library/Application Support/Mac Remote`, and makes it start by itself at every login.
Needs macOS 12.3+, Python 3.11+ ([python.org](https://www.python.org/downloads/macos/) or `brew install python`) and
Apple's command line tools (`xcode-select --install`).

Then:

1. System Settings → Privacy & Security → **Accessibility** opens. Turn on **Mac Remote** (it has a black remote icon).
2. On the iPhone (same Wi-Fi), scan the QR code (Terminal, or the remote icon in the menu bar → **Show Link and QR
   Code**) and open the link in Safari.
3. Safari warns about the certificate: **Show Details → visit this website → Visit Website**. Do this first
   connection on your own home Wi-Fi. If the warning appears again later without you reinstalling, don't continue.
4. Tap **Continue → Allow** motion access, then **Share → Add to Home Screen**.

From then on just tap the Home Screen icon.

- **Menu bar:** the remote icon shows whether it's on and how many iPhones are connected, the link and QR code,
  whether Accessibility and Screen Recording are on (with a shortcut to fix them), updates, Pause and Quit.
- **Updates:** Settings (•••) on the iPhone shows the version and an **Update** button when a new release is out
  (also in the menu bar). It installs in about a minute; the remote reconnects and reloads by itself.
- Link again: menu bar → Show Link and QR Code, or `~/Applications/Mac Remote/show-link.command`
- Remove everything: `~/Applications/Mac Remote/uninstall.command`
- New access code (if you shared the link): `cd "$HOME/Library/Application Support/Mac Remote/app" && .venv/bin/python3 server.py --reset-token && launchctl kickstart -k gui/$(id -u)/com.mac-remote.server`
- Log: `~/Library/Logs/mac-remote.log`
- Stuck on "Connecting…": open `https://<your-mac>.local:8443/remote.crt` on the iPhone, install the profile
  (Settings → Profile Downloaded) and enable it in Settings → General → About → Certificate Trust Settings.
  This certificate can only vouch for local and Tailscale addresses; see [SECURITY.md](SECURITY.md).

Anyone with your link can control your Mac. Read [SECURITY.md](SECURITY.md) for what's protected and how.

### From a copy of this repository

Double-click **install.command** (right-click → Open the first time). Same result, using the files in the folder.
To publish a new version for the one-line install, push a tag like `v1.0.0`; the Release workflow packages the app.
To change Python packages, edit `requirements*.in` and regenerate the locked lists with
`uv pip compile <file>.in --universal --generate-hashes --python-version 3.11 -o <file>.txt`.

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

If the helper is missing or stops working, the remote falls back to asking Spotify and Music directly.

- Check detection: `.venv/bin/python3 server.py --check-now-playing`, or see "Now playing:" lines in
  `~/Library/Logs/mac-remote.log`.

Bar under the touch area: Esc, full screen (⌃⌘F), page back / forward (⌘[ ⌘]), previous / next tab (⌃⇧⇥ ⌃⇥), previous / next desktop or full-screen app (⌃← ⌃→), Return.
Quit shows the app in front (quit it or close its window); Close closes the current tab or window (⌘W).
Edge chevrons are arrow keys; Keyboard types on the Mac; media and volume keys at the bottom.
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

## Third page (My Buttons) and page order

Tap **Add Button** to make a button that presses any keyboard shortcut (⌃ ⌥ ⇧ ⌘ with a letter, number, arrow, F-key…),
opens an app or website, types a text snippet (optionally pressing Return), runs one of your Mac's **Shortcuts**, or
does a media or Mac action (Mission Control, Show Desktop, screenshots, Lock Screen…). Give it a name, an icon and a
colour. **Edit** makes the buttons wiggle: drag one to move it, tap − to delete, tap a button to change it (with
**Try It**). Buttons are saved on the iPhone.

Settings (•••) → **Pages**: change the order of Remote, Actions and My Buttons with the arrows, or turn a page off.

## Away from home (Tailscale)

Install [Tailscale](https://tailscale.com) on the Mac and the iPhone, sign in with the same account, and open
`https://<mac-tailscale-name>:8443/?token=…` (same token). Accept the certificate warning once. Nothing is opened on
your router. Settings (•••) → **Away From Home**:

- **Keep Mac Awake** (on by default): runs `caffeinate` while the remote is connected and for 30 minutes after, so the
  Mac doesn't sleep while you're away. A MacBook with its lid closed still sleeps.
- **Live Screen Preview** (off by default): the Mac's screen in the touch area as 60 fps hardware-encoded H.264 video
  (ScreenCaptureKit + VideoToolbox on the Mac). It's sent over WebRTC (as video calls are) when possible, else over
  the remote's own connection, and lowers quality instead of falling behind on weak Wi-Fi. On slow connections, or if
  the video helper can't run, it falls back to a few pictures a second. Needs System Settings → Privacy & Security →
  **Screen Recording** → Mac Remote. Video uses up to about 8 Mbit/s while the screen is changing, nothing while it's
  still. Tap the expand button for **full screen**: tap to click that spot, hold to right-click, pinch to zoom, drag to
  move around; turn the iPhone sideways for a bigger view.
- **Trackpad on Slow Connections** (Pointer group, on by default): the delay to the Mac is shown next to "Connected";
  above 160 ms round trip the remote switches to Trackpad once, or offers a Switch button if this is off.
- If the Mac can't be reached for 3 seconds, a "Can't reach your Mac" screen shows what to check (Tailscale on the
  iPhone, when the Mac was last heard from, whether the iPhone is online) and reconnects by itself.
- Media Controls turns itself off when music starts on the iPhone.
