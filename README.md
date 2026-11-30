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

| Action | Gesture |
|---|---|
| Aim | Hold the pad, move the phone (or toggle **Always aim**) |
| Click / double-click | Tap / double-tap pad |
| Right click | Two-finger tap or **Right click** |
| Scroll | Swipe on pad |
| Drag | Hold **Hold to drag** while moving the phone |
| Arrows, OK (Return), Back (Esc), Tab, Space, Delete | D-pad |
| Media / volume | Bottom rows (system media keys) |
| Typing | **Keyboard** |

`--port 9000` to change port, `--dry-run` to test without controlling the Mac.
