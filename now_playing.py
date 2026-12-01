import asyncio
import base64
import logging
import hashlib
import json
import math
import time
from pathlib import Path

POLL_SECONDS = 2.5
ADAPTER_DIRECTORY = Path(__file__).resolve().parent / "vendor" / "mediaremote-adapter"
ADAPTER_SCRIPT = ADAPTER_DIRECTORY / "bin" / "mediaremote-adapter.pl"
ADAPTER_FRAMEWORK = ADAPTER_DIRECTORY / "build" / "MediaRemoteAdapter.framework"
SYSTEM_PERL = "/usr/bin/perl"
ADAPTER_RESTART_SECONDS = 5
ADAPTER_LINE_LIMIT_BYTES = 64 * 1024 * 1024
SYSTEM_SOURCE = "system"
APP_NAMES = {
    "com.apple.Safari": "Safari",
    "com.google.Chrome": "Chrome",
    "company.thebrowser.Browser": "Arc",
    "company.thebrowser.dia": "Dia",
    "com.brave.Browser": "Brave",
    "com.microsoft.edgemac": "Edge",
    "org.mozilla.firefox": "Firefox",
    "com.spotify.client": "Spotify",
    "com.apple.Music": "Music",
    "com.apple.TV": "TV",
    "com.apple.podcasts": "Podcasts",
    "com.apple.QuickTimePlayerX": "QuickTime",
    "org.videolan.vlc": "VLC",
    "com.colliderli.iina": "IINA",
}
REFRESH_AFTER_SEEK_SECONDS = 0.35
SCRIPT_TIMEOUT_SECONDS = 4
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


def finite_number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def summarize(info):
    if not info:
        return "nothing detected"
    progress = "no progress" if info.get("duration") is None else "with progress"
    artwork = "artwork" if info.get("artwork") else "no artwork"
    return f"{info['title']} ({info['subtitle']}, {artwork}, {progress})"


def app_display_name(bundle_identifier):
    if not bundle_identifier:
        return "Mac"
    if bundle_identifier in APP_NAMES:
        return APP_NAMES[bundle_identifier]
    for known_identifier, name in APP_NAMES.items():
        if known_identifier.lower() == bundle_identifier.lower():
            return name
    last_part = bundle_identifier.split(".")[-1]
    return last_part[:1].upper() + last_part[1:]


class SystemNowPlaying:
    def __init__(self, artwork_path, on_change):
        self.artwork_path = artwork_path
        self.on_change = on_change
        self.state = {}
        self.artwork_digest = None
        self.process = None
        self.stream_task = None
        self.healthy = False

    @staticmethod
    def available():
        return ADAPTER_SCRIPT.exists() and ADAPTER_FRAMEWORK.exists() and Path(SYSTEM_PERL).exists()

    def start(self):
        if self.available() and (self.stream_task is None or self.stream_task.done()):
            self.stream_task = asyncio.create_task(self.stream())

    def stop(self):
        if self.stream_task:
            self.stream_task.cancel()
            self.stream_task = None
        if self.process and self.process.returncode is None:
            self.process.terminate()
        self.process = None
        self.healthy = False

    async def stream(self):
        while True:
            try:
                self.process = await asyncio.create_subprocess_exec(
                    SYSTEM_PERL, str(ADAPTER_SCRIPT), str(ADAPTER_FRAMEWORK), "stream", "--micros", "--debounce=150",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    limit=ADAPTER_LINE_LIMIT_BYTES,
                )
                async for line in self.process.stdout:
                    self.handle(line)
                errors = await self.process.stderr.read()
                await self.process.wait()
                report_error(f"now-playing helper stopped: {errors.decode('utf-8', 'replace').strip()}")
            except asyncio.CancelledError:
                raise
            except Exception as error:
                report_error(f"now-playing helper failed: {error}")
            self.healthy = False
            self.state = {}
            self.on_change()
            await asyncio.sleep(ADAPTER_RESTART_SECONDS)

    def handle(self, line):
        try:
            message = json.loads(line)
        except ValueError:
            return
        payload = message.get("payload") or {}
        if not message.get("diff"):
            self.state = dict(payload)
        else:
            for key, value in payload.items():
                if value is None:
                    self.state.pop(key, None)
                else:
                    self.state[key] = value
        if "artworkData" in payload:
            self.save_artwork(self.state.get("artworkData"))
        self.healthy = True
        self.on_change()

    def save_artwork(self, encoded):
        if not encoded:
            self.artwork_digest = None
            return
        try:
            data = base64.b64decode(encoded)
        except ValueError:
            self.artwork_digest = None
            return
        self.artwork_path.parent.mkdir(exist_ok=True)
        self.artwork_path.write_bytes(data)
        self.artwork_digest = hashlib.sha1(data).hexdigest()[:12]

    def info(self):
        state = self.state
        title = state.get("title")
        if not title:
            return None
        playing = bool(state.get("playing"))
        duration_micros = finite_number(state.get("durationMicros"))
        elapsed_micros = finite_number(state.get("elapsedTimeMicros"))
        timestamp_micros = finite_number(state.get("timestampEpochMicros"))
        rate = finite_number(state.get("playbackRate"))
        if rate is None:
            rate = 1.0 if playing else 0.0
        position = None
        if elapsed_micros is not None:
            position = elapsed_micros / 1_000_000
            if playing and timestamp_micros is not None:
                position += max(0.0, time.time() - timestamp_micros / 1_000_000) * rate
        duration = duration_micros / 1_000_000 if duration_micros else None
        if duration is not None and position is not None:
            position = min(position, duration)
        app = app_display_name(state.get("parentApplicationBundleIdentifier") or state.get("bundleIdentifier"))
        artist = state.get("artist") or ""
        return {
            "title": title,
            "subtitle": f"{artist} · {app}" if artist else app,
            "artwork": f"/artwork/{self.artwork_digest}" if self.artwork_digest else None,
            "source": SYSTEM_SOURCE,
            "playing": playing,
            "duration": duration,
            "position": position,
        }

    async def seek_to(self, seconds):
        await run_command(SYSTEM_PERL, str(ADAPTER_SCRIPT), str(ADAPTER_FRAMEWORK), "seek", str(int(max(0.0, seconds) * 1_000_000)))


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
        self.system = SystemNowPlaying(Path(artwork_path), self.request_refresh)

    def request_refresh(self):
        if self.refresh_requested is not None:
            self.refresh_requested.set()

    def subscribe(self, connection):
        self.subscribers.add(connection)
        if self.refresh_requested is None:
            self.refresh_requested = asyncio.Event()
        self.system.start()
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
        self.system.stop()

    async def snapshot(self):
        self.refresh_requested = asyncio.Event()
        if not self.system.available():
            missing = [str(path) for path in (ADAPTER_SCRIPT, ADAPTER_FRAMEWORK) if not path.exists()]
            log.info("Now Playing helper: not installed (missing %s). Run install.command.", ", ".join(missing))
        self.system.start()
        if self.system.stream_task:
            for _ in range(50):
                if self.system.healthy:
                    break
                await asyncio.sleep(0.1)
            log.info("Now Playing helper: %s", "working" if self.system.healthy else "installed but gave no answer in 5 seconds")
            await asyncio.sleep(0.3)
        info = await self.read()
        self.system.stop()
        return info

    async def read(self):
        if self.system.healthy:
            return self.system.info()
        running = await running_app_names()
        paused_player = None
        for app in PLAYER_APPS:
            if app not in running:
                continue
            info = await self.read_player(app)
            if info and info["playing"]:
                return info
            paused_player = paused_player or info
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

    async def seek_by(self, seconds, press_arrow):
        source = self.current["source"] if self.current else None
        if source == SYSTEM_SOURCE:
            current = self.system.info()
            if current and current["position"] is not None:
                await self.system.seek_to(current["position"] + seconds)
            else:
                press_arrow("right" if seconds > 0 else "left")
        elif source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_BY_SCRIPT.format(app=source, seconds=float(seconds)))
        else:
            press_arrow("right" if seconds > 0 else "left")
        await self.refresh_soon()

    async def seek_to(self, seconds):
        source = self.current["source"] if self.current else None
        if source == SYSTEM_SOURCE:
            await self.system.seek_to(seconds)
        elif source in PLAYER_APPS:
            await run_applescript(PLAYER_SEEK_TO_SCRIPT.format(app=source, seconds=float(seconds)))
        await self.refresh_soon()

    async def refresh_soon(self):
        await asyncio.sleep(REFRESH_AFTER_SEEK_SECONDS)
        if self.refresh_requested is not None:
            self.refresh_requested.set()
