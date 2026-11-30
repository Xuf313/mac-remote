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
  CSP, frame-blocking, no-referrer and nosniff headers.
- **Narrow actions.** Commands run without a shell. Open App only opens installed apps, Open Website only
  http(s) addresses, Find and reveal stay inside your home folder. Typed text, searches and addresses are length-limited.
- **Private files.** The `state/` folder (access code, certificate key) and the log are readable only by your user.
  The background service never writes the link to its log.
- **Nothing on the internet.** The Mac only listens on your network (or your Tailscale network). Nothing is opened
  on your router, and no data goes to any server run by this project.

## What the access code allows

Anyone with the link, on a network that can reach your Mac, can move the pointer, type, open apps and websites,
quit apps, see file names from Find in Finder, see what's playing, and (if Live Screen Preview is on) see your screen.
Don't share the link. If you did, reset the code.

## Third-party code

- Python packages pinned in `requirements.txt`.
- [mediaremote-adapter](https://github.com/ungive/mediaremote-adapter) (BSD-3) at a fixed commit, built on your Mac
  to read Now Playing. It uses `/usr/bin/perl` to reach macOS's Now Playing framework.

## Reporting a problem

Please open a private security advisory on the GitHub repository rather than a public issue.
