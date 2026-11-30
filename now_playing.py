import asyncio
import logging
import hashlib
import json
import math
import re
from urllib.parse import urlparse

POLL_SECONDS = 2.5
REFRESH_AFTER_SEEK_SECONDS = 0.35
SCRIPT_TIMEOUT_SECONDS = 4
YOUTUBE_VIDEO_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
NOTIFICATION_COUNT = re.compile(r"^\(\d+\)\s*")
KNOWN_MEDIA_SITES = {
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "netflix.com": "Netflix",
    "primevideo.com": "Prime Video",
    "disneyplus.com": "Disney+",
    "max.com": "Max",
    "hulu.com": "Hulu",
    "tv.apple.com": "Apple TV+",
    "music.apple.com": "Apple Music",
    "open.spotify.com": "Spotify",
    "twitch.tv": "Twitch",
    "vimeo.com": "Vimeo",
    "dailymotion.com": "Dailymotion",
    "crunchyroll.com": "Crunchyroll",
    "soundcloud.com": "SoundCloud",
    "bilibili.com": "bilibili",
}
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

PICK_MEDIA_JAVASCRIPT = (
    "const pickMedia = () => { const all = [...document.querySelectorAll('video, audio')].filter(media => media.readyState > 0);"
    " return all.find(media => !media.paused) || all.sort((first, second) =>"
    " (second.videoWidth || 0) * (second.videoHeight || 0) - (first.videoWidth || 0) * (first.videoHeight || 0))[0]; };"
)
MEDIA_STATE_JAVASCRIPT = (
    "(() => { " + PICK_MEDIA_JAVASCRIPT +
    " const metadata = navigator.mediaSession && navigator.mediaSession.metadata;"
    " const images = metadata && metadata.artwork ? [...metadata.artwork] : [];"
    " const largest = images.sort((first, second) => parseInt(second.sizes || '0') - parseInt(first.sizes || '0'))[0];"
    " const openGraphImage = [...document.querySelectorAll('meta')].find(meta => meta.getAttribute('property') === 'og:image');"
    " let artwork = largest ? largest.src : '';"
    " if (!artwork && openGraphImage) { try { artwork = new URL(openGraphImage.content, location.href).href; } catch (error) {} }"
    " const title = (metadata && metadata.title) || ''; const artist = (metadata && metadata.artist) || '';"
    " const media = pickMedia();"
    " if (!media) { const player = [...document.querySelectorAll('iframe')].find(frame => {"
    " const box = frame.getBoundingClientRect(); return box.width >= 320 && box.height >= 180; });"
    " if (!player) return 'none';"
    " return JSON.stringify({ url: location.href, pageTitle: document.title, title, artist, artwork,"
    " position: null, duration: null, paused: false, embedded: true }); }"
    " return JSON.stringify({ url: location.href, pageTitle: document.title, title, artist, artwork,"
    " position: media.currentTime, duration: media.duration, paused: media.paused }); })()"
)
MEDIA_SEEK_JAVASCRIPT = (
    "(() => { if (location.hostname.endsWith('netflix.com')) return ''; " + PICK_MEDIA_JAVASCRIPT +
    " const media = pickMedia(); if (!media) return ''; media.currentTime = {target}; return 'ok'; })()"
)


log = logging.getLogger("remote")
reported_errors = set()


def report_error(message):
    if message and message not in reported_errors and len(reported_errors) < 200:
        reported_errors.add(message)
        log.warning("Now playing: %s", message)


async def run_command(*arguments):
    try:
        process = await asyncio.create_subprocess_exec(
            *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except OSError as error:
        report_error(f"cannot run {arguments[0]}: {error}")
        return ""
    try:
        output, errors = await asyncio.wait_for(process.communicate(), SCRIPT_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        process.kill()
        report_error(f"{arguments[0]} timed out")
        return ""
    if process.returncode != 0:
        report_error(errors.decode("utf-8", "replace").strip())
        return ""
    return output.decode("utf-8", "replace").strip()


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


def finite_number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def known_site_name(host):
    for domain, name in KNOWN_MEDIA_SITES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def site_label(host):
    return known_site_name(host) or (host[4:] if host.startswith("www.") else host)


def clean_title(title, site):
    title = NOTIFICATION_COUNT.sub("", title).strip()
    title = re.sub(r"\s*[-|\u2013\u2014]\s*" + re.escape(site) + r"\s*$", "", title, flags=re.IGNORECASE).strip()
    return title or site


def summarize(info):
    if not info:
        return "nothing detected"
    progress = "no progress" if info.get("duration") is None else "with progress"
    artwork = "artwork" if info.get("artwork") else "no artwork"
    return f"{info['title']} ({info['subtitle']}, {artwork}, {progress})"


def media_seek_javascript(target_expression):
    return MEDIA_SEEK_JAVASCRIPT.replace("{target}", target_expression)


def unwrap_javascript_result(result):
    if len(result) >= 2 and result.startswith('"') and result.endswith('"'):
        try:
            value = json.loads(result)
        except ValueError:
            return result
        if isinstance(value, str):
            return value
    return result


async def run_browser_javascript(browser, code):
    if browser == "Safari":
        script = SAFARI_JAVASCRIPT_SCRIPT.format(code=applescript_string(code))
    else:
        script = CHROMIUM_JAVASCRIPT_SCRIPT.format(app=browser, code=applescript_string(code))
    return unwrap_javascript_result(await run_applescript(script))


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
                if summarize(info) != summarize(self.current):
                    log.info("Now playing: %s", summarize(info))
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
        url, _, tab_title = (await run_applescript(script)).partition("\n")
        page_state = await run_browser_javascript(browser, MEDIA_STATE_JAVASCRIPT)
        if page_state == "none":
            return None
        try:
            details = json.loads(page_state) if page_state else None
        except ValueError:
            details = None
        if not isinstance(details, dict):
            details = None
        if details:
            url = details.get("url") or url
            tab_title = details.get("pageTitle") or tab_title
        if not url.startswith(("http://", "https://")):
            return None
        host = (urlparse(url).hostname or "").lower()
        site = site_label(host)
        video_id = youtube_video_id(url)
        youtube_thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else None
        if details:
            artwork = details.get("artwork") or ""
            artist = details.get("artist") or ""
            return {
                "title": details.get("title") or clean_title(tab_title, site),
                "subtitle": f"{artist} · {site}" if artist else f"{site} · {browser}",
                "artwork": artwork if artwork.startswith(("http://", "https://")) else youtube_thumbnail,
                "source": browser,
                "playing": not details.get("paused", False),
                "duration": finite_number(details.get("duration")),
                "position": finite_number(details.get("position")),
            }
        if not known_site_name(host):
            return None
        return {
            "title": clean_title(tab_title, site),
            "subtitle": f"{site} · {browser}",
            "artwork": youtube_thumbnail,
            "source": browser,
            "playing": True,
            "duration": None,
            "position": None,
        }

    async def seek_by(self, seconds, press_arrow):
        source = self.current["source"] if self.current else None
        if source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_BY_SCRIPT.format(app=source, seconds=float(seconds)))
        elif source in BROWSERS and await run_browser_javascript(
            source, media_seek_javascript(f"Math.max(0, media.currentTime + ({float(seconds)}))")
        ) == "ok":
            pass
        else:
            press_arrow("right" if seconds > 0 else "left")
        await self.refresh_soon()

    async def seek_to(self, seconds):
        source = self.current["source"] if self.current else None
        if source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_TO_SCRIPT.format(app=source, seconds=float(seconds)))
        elif source in BROWSERS:
            await run_browser_javascript(source, media_seek_javascript(str(float(seconds))))
        await self.refresh_soon()

    async def refresh_soon(self):
        await asyncio.sleep(REFRESH_AFTER_SEEK_SECONDS)
        if self.refresh_requested is not None:
            self.refresh_requested.set()
