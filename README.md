# Mac Remote

iPhone → Mac air-mouse remote. Point and turn the phone to move the cursor (gyroscope, like a smart-TV pointer remote).

## Run (on the Mac)

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python3 server.py
```

1. Grant your terminal app **Accessibility** (System Settings → Privacy & Security → Accessibility), then rerun.
2. iPhone on the same Wi-Fi: scan the QR code printed in the terminal.
3. Safari warns about the certificate: **Show Details → visit this website**.
4. Tap **Start → Allow** motion access.

If the status stays "Connecting…": open `https://<mac-ip>:8443/remote.crt` on the iPhone, install the profile
(Settings → Profile Downloaded), then enable it in Settings → General → About → Certificate Trust Settings.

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

Edge chevrons are arrow keys; Back = Esc; Return; Keyboard types on the Mac; media and volume keys at the bottom.
Settings (•••): pointer speed (how far you turn to cross the screen), Always Aim, Natural Scrolling.

`--port 9000` to change port, `--dry-run` to test without controlling the Mac.
