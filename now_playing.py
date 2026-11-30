import asyncio
import hashlib
import math
import re

POLL_SECONDS = 2.5
REFRESH_AFTER_SEEK_SECONDS = 0.35
SCRIPT_TIMEOUT_SECONDS = 4
YOUTUBE_VIDEO_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
YOUTUBE_TITLE_NOISE = re.compile(r"^\(\d+\)\s*|\s*-\s*YouTube$")
CHROMIUM_BROWSERS = ["Dia", "Google Chrome", "Arc", "Brave Browser", "Microsoft Edge"]
BROWSERS = ["Safari", *CHROMIUM_BROWSERS]
PLAYER_APPS = ["Spotify", "Music"]

PLAYER_TRACK_SCRIPT = """
tell application "{app}"
  if player state is stopped then return ""
  return (player state as text) & linefeed & (name of current track) & linefeed & (artist of current track) & linefeed & (duration of current track) & linefeed & (player position)
end tell
"""

SPOTIFY_ARTWORK_SCRIPT = 'tell application "Spotify" to return artwork url of current track'

MUSIC_ARTWORK_SCRIPT = """
tell application "Music" to set artworkData to raw data of artwork 1 of current track
set fileReference to open for access (POSIX file "{path}") with write permission
set eof fileReference to 0
write artworkData to fileReference
close access fileReference
return "saved"
"""

PLAYER_SEEK_BY_SCRIPT = 'tell application "{app}" to set player position to (player position + ({seconds}))'
PLAYER_SEEK_TO_SCRIPT = 'tell application "{app}" to set player position to {seconds}'

SAFARI_TAB_SCRIPT = """
tell application "Safari"
  if (count of windows) is 0 then return ""
  return (URL of current tab of front window) & linefeed & (name of current tab of front window)
end tell
"""

CHROMIUM_TAB_SCRIPT = """
tell application "{app}"
  if (count of windows) is 0 then return ""
  set tabAddress to URL of active tab of front window
  set tabTitle to ""
  try
    set tabTitle to title of active tab of front window
  on error
    try
      set tabTitle to name of active tab of front window
    end try
  end try
  return tabAddress & linefeed & tabTitle
end tell
"""

SAFARI_JAVASCRIPT_SCRIPT = 'tell application "Safari" to do JavaScript "{code}" in current tab of front window'
CHROMIUM_JAVASCRIPT_SCRIPT = 'tell application "{app}" to execute active tab of front window javascript "{code}"'

VIDEO_STATE_JAVASCRIPT = (
    "(() => { const video = document.querySelector('video');"
    " return video ? [video.currentTime, video.duration, video.paused].join(',') : ''; })()"
)
VIDEO_SEEK_BY_JAVASCRIPT = (
    "(() => { const video = document.querySelector('video');"
    " if (!video) return ''; video.currentTime = Math.max(0, video.currentTime + ({seconds})); return 'ok'; })()"
)
VIDEO_SEEK_TO_JAVASCRIPT = (
    "(() => { const video = document.querySelector('video');"
    " if (!video) return ''; video.currentTime = {seconds}; return 'ok'; })()"
)


async def run_command(*arguments):
    try:
        process = await asyncio.create_subprocess_exec(
            *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError:
        return ""
    try:
        output, _ = await asyncio.wait_for(process.communicate(), SCRIPT_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        process.kill()
        return ""
    return output.decode("utf-8", "replace").strip() if process.returncode == 0 else ""


async def run_applescript(script):
    return await run_command("osascript", "-e", script)


async def running_app_names():
    listing = await run_command("ps", "-axco", "command")
    return set(listing.splitlines())


def applescript_string(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def parse_number(text):
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def image_content_type(data):
    return "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"


def youtube_video_id(url):
    match = YOUTUBE_VIDEO_ID.search(url)
    return match.group(1) if match else None


async def run_browser_javascript(browser, code):
    if browser == "Safari":
        script = SAFARI_JAVASCRIPT_SCRIPT.format(code=applescript_string(code))
    else:
        script = CHROMIUM_JAVASCRIPT_SCRIPT.format(app=browser, code=applescript_string(code))
    return await run_applescript(script)


class NowPlayingWatcher:
    def __init__(self, artwork_path, broadcast):
        self.artwork_path = artwork_path
        self.broadcast = broadcast
        self.subscribers = set()
        self.current = None
        self.poll_task = None
        self.refresh_requested = None
        self.artwork_track_key = None
        self.artwork_reference = None

    def subscribe(self, connection):
        self.subscribers.add(connection)
        if self.refresh_requested is None:
            self.refresh_requested = asyncio.Event()
        if self.poll_task is None or self.poll_task.done():
            self.poll_task = asyncio.create_task(self.poll())

    def unsubscribe(self, connection):
        self.subscribers.discard(connection)

    async def poll(self):
        while self.subscribers:
            try:
                info = await self.read()
            except Exception:
                info = None
            if info != self.current:
                self.current = info
                await self.broadcast(self.subscribers, info)
            self.refresh_requested.clear()
            try:
                await asyncio.wait_for(self.refresh_requested.wait(), POLL_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def read(self):
        running = await running_app_names()
        paused_player = None
        for app in PLAYER_APPS:
            if app not in running:
                continue
            info = await self.read_player(app)
            if info and info["playing"]:
                return info
            paused_player = paused_player or info
        for browser in BROWSERS:
            if browser in running:
                info = await self.read_browser(browser)
                if info:
                    return info
        return paused_player

    async def read_player(self, app):
        fields = (await run_applescript(PLAYER_TRACK_SCRIPT.format(app=app))).split("\n")
        if len(fields) < 5 or not fields[1]:
            return None
        state, name, artist, duration_text, position_text = fields[:5]
        duration = parse_number(duration_text)
        if duration is not None and app == "Spotify":
            duration /= 1000
        track_key = (app, name, artist)
        if track_key != self.artwork_track_key:
            self.artwork_track_key = track_key
            self.artwork_reference = await self.read_artwork(app, track_key)
        return {
            "title": name,
            "subtitle": f"{artist} · {app}" if artist else app,
            "artwork": self.artwork_reference,
            "source": app,
            "playing": state == "playing",
            "duration": duration,
            "position": parse_number(position_text),
        }

    async def read_artwork(self, app, track_key):
        if app == "Spotify":
            return await run_applescript(SPOTIFY_ARTWORK_SCRIPT) or None
        saved = await run_applescript(MUSIC_ARTWORK_SCRIPT.format(path=applescript_string(str(self.artwork_path))))
        if saved != "saved":
            return None
        digest = hashlib.sha1(repr(track_key).encode()).hexdigest()[:12]
        return f"/artwork/{digest}"

    async def read_browser(self, browser):
        script = SAFARI_TAB_SCRIPT if browser == "Safari" else CHROMIUM_TAB_SCRIPT.format(app=browser)
        url, _, title = (await run_applescript(script)).partition("\n")
        video_id = youtube_video_id(url)
        if not video_id:
            return None
        current_time, duration, paused = None, None, False
        state_fields = (await run_browser_javascript(browser, VIDEO_STATE_JAVASCRIPT)).split(",")
        if len(state_fields) == 3:
            current_time = parse_number(state_fields[0])
            duration = parse_number(state_fields[1])
            paused = state_fields[2] == "true"
        return {
            "title": YOUTUBE_TITLE_NOISE.sub("", title).strip() or "YouTube",
            "subtitle": f"YouTube · {browser}",
            "artwork": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "source": browser,
            "playing": not paused,
            "duration": duration,
            "position": current_time,
        }

    async def seek_by(self, seconds, press_arrow):
        source = self.current["source"] if self.current else None
        if source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_BY_SCRIPT.format(app=source, seconds=float(seconds)))
        elif source in BROWSERS and await run_browser_javascript(source, VIDEO_SEEK_BY_JAVASCRIPT.replace("{seconds}", str(float(seconds)))) == "ok":
            pass
        else:
            press_arrow("right" if seconds > 0 else "left")
        await self.refresh_soon()

    async def seek_to(self, seconds):
        source = self.current["source"] if self.current else None
        if source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_TO_SCRIPT.format(app=source, seconds=float(seconds)))
        elif source in BROWSERS:
            await run_browser_javascript(source, VIDEO_SEEK_TO_JAVASCRIPT.replace("{seconds}", str(float(seconds))))
        await self.refresh_soon()

    async def refresh_soon(self):
        await asyncio.sleep(REFRESH_AFTER_SEEK_SECONDS)
        if self.refresh_requested is not None:
            self.refresh_requested.set()
