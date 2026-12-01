# Security

Mac Remote lets an iPhone control a Mac's mouse, keyboard and apps. Treat it like remote desktop.

## What protects it

- **Access code.** Every request needs a random 128-bit code (in the link). It's compared in constant time.
  After 20 wrong codes from one device in 10 minutes, that device is blocked for 10 minutes.
  Change it with `server.py --reset-token`; old links stop working after the service restarts.
- **Encryption.** All traffic is HTTPS/WSS. On first run the Mac makes a one-off local certificate authority,
  restricted (name constraints) to `.local`, `localhost`, `.ts.net`, private and Tailscale addresses, signs the
  Mac's own certificate with it, and **throws the authority's private key away**. Trusting `/remote.crt` on a phone
  therefore can't be used later to impersonate any other website, even if the Mac's files are stolen.
- **Same-site only.** The control connection is refused if another website tries to open it. The page sends
  CSP (no inline scripts), frame-blocking, no-referrer and nosniff headers.
- **Narrow actions.** Commands run without a shell. Open App only opens installed apps, Open Website only
  http(s) addresses, Find and reveal stay inside your home folder. Typed text, searches and addresses are length-limited.
- **Permissions go to Mac Remote, not Python.** The installer builds a tiny "Mac Remote" app that starts the server,
  so macOS grants Accessibility, Screen Recording and Automation to Mac Remote only. Other Python scripts on the Mac
  don't inherit them. (Without Apple's command line tools it falls back to Python and says so.)
- **Private files.** The `state/` folder (access code, certificate key) and the log are readable only by your user.
  The background service never writes the link, typed text or message contents to its log.
- **Screen sharing only on request.** The screen is captured only while a connected remote has Live Screen Preview on,
  and only after you grant Screen Recording to Mac Remote. The video goes over the encrypted control connection, or
  over WebRTC (DTLS-SRTP encrypted) set up through that connection, so only the phone that has the code receives it.
- **Release pipeline.** Releases are built by GitHub Actions pinned to exact commits; the installer checks the
  download against its published SHA-256 before installing anything, and installs every Python package with
  `--require-hashes` from locked lists. Updates use the same installer, for a version number checked against a strict
  pattern, and only start when you tap Update.
- **Nothing on the internet.** The Mac only listens on your network (or your Tailscale network). Nothing is opened
  on your router, and no data goes to any server run by this project.

## Limits to be aware of

- **First connection.** Safari's certificate warning can't tell your Mac from someone else on the same Wi-Fi. Make the
  first connection on a network you trust. If the warning comes back later and you didn't reinstall, stop.
- **Not audited.** This is a personal project reviewed by its author, not an independent security audit.
- **Software already on your Mac.** Mac Remote's files live in your user folder. A program already running as you
  could change them and borrow Mac Remote's Accessibility and Screen Recording permissions, as it could with any app
  you've given those permissions. Only install Mac Remote from this repository's releases.
- **Public Wi-Fi.** The remote listens on every network the Mac joins. On a café or hotel network others can see that
  it's there, but can't use it without the code. Turn the service off there if you prefer
  (`launchctl bootout gui/$(id -u)/com.mac-remote.server`; it comes back at next login).
- **Update check.** About every 6 hours the Mac asks GitHub for the latest release number, so GitHub sees your IP
  address. Nothing else is sent.
- **Artwork from websites.** For media playing in a browser, the phone loads the cover image from the website that
  provided it, as Safari would.
- **Undocumented macOS features.** Mission Control/Show Desktop use the Dock's private notification, and Now Playing
  uses mediaremote-adapter. macOS updates can break them; they don't affect the protections above.

## What the access code allows

Anyone with the link, on a network that can reach your Mac, can move the pointer, type, open apps and websites,
quit apps, see file names from Find in Finder, see what's playing, and (once Screen Recording is allowed) watch your
screen live.
Don't share the link. If you did, reset the code.

## Third-party code

- Python packages locked with checksums in `requirements.txt`, `requirements-webrtc.txt` (aiortc, PyAV) and
  `requirements-build.txt` (CMake).
- [mediaremote-adapter](https://github.com/ungive/mediaremote-adapter) (BSD-3) at a fixed commit, built on your Mac
  to read Now Playing. It uses `/usr/bin/perl` to reach macOS's Now Playing framework.

## Reporting a problem

Please open a private security advisory on the GitHub repository rather than a public issue.
