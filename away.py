import asyncio
import logging
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KEEP_AWAKE_GRACE_SECONDS = 30 * 60
PREVIEW_MIN_INTERVAL_SECONDS = 0.1
PREVIEW_RETRY_SECONDS = 1.0
PREVIEW_MIN_WIDTH_PIXELS = 320
PREVIEW_MAX_WIDTH_PIXELS = 1600
PREVIEW_DEFAULT_WIDTH_PIXELS = 1000
PREVIEW_JPEG_QUALITY = 0.6
STREAM_FRAME_RATE = 60
STREAM_QUALITY_LEVELS = [(8_000_000, 60), (5_000_000, 60), (3_500_000, 45), (2_500_000, 30), (1_500_000, 30), (900_000, 24)]
STREAM_START_LEVEL = 1
STREAM_RESIZE_RATIO = 1.2
STREAM_STEP_DOWN_SECONDS = 0.6
STREAM_STEP_UP_CALM_SECONDS = 4.0
STREAM_STEP_UP_SECONDS = 2.0
STREAM_SLOW_ACK_SECONDS = 0.25
STREAM_CALM_ACK_SECONDS = 0.12
STREAM_BUSY_FRAMES = 4
STREAM_CALM_FRAMES = 2
STREAM_DROP_FRAMES = 10
STREAM_DROP_BYTES = 600_000
STREAM_MAX_WIDTH_PIXELS = 1600
STREAM_KEYFRAME_COOLDOWN_SECONDS = 0.3
PICTURE_KIND = b"\x01"
VIDEO_KIND = b"\x02"

log = logging.getLogger("remote")


class KeepAwake:
    def __init__(self):
        self.requesters = set()
        self.process = None
        self.stop_task = None

    async def set_requested(self, connection, requested):
        if requested:
            self.requesters.add(connection)
        else:
            self.requesters.discard(connection)
        await self.apply()

    async def release(self, connection):
        self.requesters.discard(connection)
        await self.apply()

    async def apply(self):
        if self.requesters:
            if self.stop_task:
                self.stop_task.cancel()
                self.stop_task = None
            await self.start()
        elif self.running() and self.stop_task is None:
            self.stop_task = asyncio.create_task(self.stop_after_grace())

    def running(self):
        return self.process is not None and self.process.returncode is None

    async def start(self):
        if self.running():
            return
        try:
            self.process = await asyncio.create_subprocess_exec(
                "caffeinate", "-i", "-w", str(os.getpid()),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            log.info("Keep Mac Awake: on")
        except OSError as error:
            log.warning("Keep Mac Awake unavailable: %s", error)

    async def stop_after_grace(self):
        await asyncio.sleep(KEEP_AWAKE_GRACE_SECONDS)
        self.stop_task = None
        self.stop()

    def stop(self):
        if self.running():
            self.process.terminate()
            log.info("Keep Mac Awake: off")
        self.process = None


class ScreenPreview:
    def __init__(self, capture=None):
        self.capture = capture or capture_screen
        self.viewers = {}
        self.capture_task = None
        self.wake = asyncio.Event()

    def subscribe(self, connection, width):
        self.viewers[connection] = PreviewViewer(width)
        self.request(connection, width)
        if self.capture_task is None or self.capture_task.done():
            self.capture_task = asyncio.create_task(self.capture_loop())

    def request(self, connection, width):
        viewer = self.viewers.get(connection)
        if viewer is None:
            return
        viewer.width = clamp_width(width)
        viewer.ready = True
        self.wake.set()

    def unsubscribe(self, connection):
        self.viewers.pop(connection, None)
        self.wake.set()

    async def capture_loop(self):
        last_capture = 0.0
        while self.viewers:
            ready_viewers = {connection: viewer for connection, viewer in self.viewers.items() if viewer.ready}
            if not ready_viewers:
                self.wake.clear()
                await self.wake.wait()
                continue
            await asyncio.sleep(max(0.0, PREVIEW_MIN_INTERVAL_SECONDS - (time.monotonic() - last_capture)))
            last_capture = time.monotonic()
            width = max(viewer.width for viewer in ready_viewers.values())
            try:
                frame, cursor = await asyncio.to_thread(self.capture, width)
            except Exception:
                log.exception("Screen preview capture failed")
                frame, cursor = None, None
            if frame is None:
                await asyncio.sleep(PREVIEW_RETRY_SECONDS)
                continue
            for connection, viewer in ready_viewers.items():
                if frame == viewer.last_frame and cursor == viewer.last_cursor:
                    continue
                payload = PICTURE_KIND + struct.pack("<ff", *(cursor or (-1.0, -1.0)))
                if frame != viewer.last_frame:
                    payload += frame
                viewer.ready = False
                viewer.last_frame, viewer.last_cursor = frame, cursor
                try:
                    await connection.send_bytes(payload)
                except Exception:
                    self.viewers.pop(connection, None)


class PreviewViewer:
    def __init__(self, width):
        self.width = clamp_width(width)
        self.ready = False
        self.last_frame = None
        self.last_cursor = None


def clamp_width(width):
    try:
        return max(PREVIEW_MIN_WIDTH_PIXELS, min(PREVIEW_MAX_WIDTH_PIXELS, int(width)))
    except (TypeError, ValueError):
        return PREVIEW_DEFAULT_WIDTH_PIXELS


def screen_image(Quartz, bounds):
    try:
        image = Quartz.CGWindowListCreateImage(bounds, Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID, Quartz.kCGWindowImageNominalResolution)
        if image is not None and Quartz.CGImageGetWidth(image) > 0:
            return image
    except (AttributeError, TypeError):
        pass
    with tempfile.TemporaryDirectory() as folder:
        capture_path = os.path.join(folder, "screen.png")
        result = subprocess.run(["screencapture", "-x", "-m", "-t", "png", capture_path], capture_output=True, timeout=10)
        if result.returncode != 0 or not os.path.exists(capture_path):
            return None
        from Foundation import NSURL

        source = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(capture_path), None)
        return Quartz.CGImageSourceCreateImageAtIndex(source, 0, None) if source else None


def capture_screen(width):
    import Quartz
    from Foundation import NSMutableData

    bounds = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
    image = screen_image(Quartz, bounds)
    if image is None:
        return None, None
    source_width, source_height = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
    scale = min(1.0, width / source_width)
    target_width, target_height = max(1, round(source_width * scale)), max(1, round(source_height * scale))
    context = Quartz.CGBitmapContextCreate(
        None, target_width, target_height, 8, 0, Quartz.CGColorSpaceCreateDeviceRGB(),
        Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little,
    )
    Quartz.CGContextSetInterpolationQuality(context, Quartz.kCGInterpolationHigh)
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, target_width, target_height), image)
    scaled = Quartz.CGBitmapContextCreateImage(context)
    data = NSMutableData.data()
    destination = Quartz.CGImageDestinationCreateWithData(data, "public.jpeg", 1, None)
    Quartz.CGImageDestinationAddImage(destination, scaled, {Quartz.kCGImageDestinationLossyCompressionQuality: PREVIEW_JPEG_QUALITY})
    if not Quartz.CGImageDestinationFinalize(destination):
        return None, None
    location = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    origin_x, origin_y = bounds.origin.x, bounds.origin.y
    cursor = (
        round((location.x - origin_x) / bounds.size.width, 4),
        round((location.y - origin_y) / bounds.size.height, 4),
    )
    return bytes(data), cursor


class ScreenStream:
    def __init__(self, helper_path, fallback):
        self.helper_path = helper_path
        self.fallback = fallback
        self.viewers = {}
        self.process = None
        self.failed = False
        self.last_keyframe_request = 0.0
        self.sequence = 0
        self.level = STREAM_START_LEVEL
        self.last_level_change = 0.0
        self.last_congestion = 0.0
        self.width = 0
        self.rtc_sessions = {}

    def available(self):
        return not self.failed and self.helper_path is not None and Path(self.helper_path).exists()

    async def subscribe(self, connection, width):
        if connection in self.viewers:
            self.viewers[connection].width = clamp_width(width)
        else:
            self.viewers[connection] = StreamViewer(width)
        wanted = min(max(viewer.width for viewer in self.viewers.values()), STREAM_MAX_WIDTH_PIXELS)
        running = self.process is not None and self.process.returncode is None
        if running and wanted > self.width * STREAM_RESIZE_RATIO:
            self.stop()
            running = False
        if not running:
            await self.start(wanted)
        else:
            self.request_keyframe(force=True)

    def unsubscribe(self, connection):
        self.detach_rtc(connection)
        if self.viewers.pop(connection, None) is not None and not self.viewers:
            self.stop()

    def attach_rtc(self, connection, session):
        self.detach_rtc(connection)
        self.rtc_sessions[connection] = session

    def detach_rtc(self, connection):
        session = self.rtc_sessions.pop(connection, None)
        if session is not None:
            asyncio.create_task(session.close())
            self.rtc_lost(connection)

    def rtc_connected(self, connection):
        self.request_keyframe(force=True)

    def rtc_lost(self, connection):
        viewer = self.viewers.get(connection)
        if viewer is not None:
            viewer.needs_keyframe, viewer.blocked = True, False
            viewer.in_flight.clear()
            self.request_keyframe(force=True)

    def command(self, text):
        if self.process is None or self.process.stdin is None:
            return
        try:
            self.process.stdin.write(text.encode() + b"\n")
        except (OSError, RuntimeError):
            pass

    def request_keyframe(self, connection=None, force=False):
        viewer = self.viewers.get(connection) if connection is not None else None
        if viewer is not None:
            viewer.needs_keyframe = True
            viewer.blocked = False
            viewer.in_flight.clear()
        if not force and time.monotonic() - self.last_keyframe_request < STREAM_KEYFRAME_COOLDOWN_SECONDS:
            return
        self.last_keyframe_request = time.monotonic()
        self.command("k")

    def acknowledge(self, connection, sequence):
        viewer = self.viewers.get(connection)
        if viewer is None or not isinstance(sequence, int):
            return
        sent_time = viewer.in_flight.get(sequence, (None, 0))[0]
        for pending in [pending for pending in viewer.in_flight if pending <= sequence]:
            del viewer.in_flight[pending]
        now = time.monotonic()
        delay = now - sent_time if sent_time is not None else 0.0
        if delay > STREAM_SLOW_ACK_SECONDS or len(viewer.in_flight) > STREAM_BUSY_FRAMES:
            self.congested()
        elif delay < STREAM_CALM_ACK_SECONDS and len(viewer.in_flight) <= STREAM_CALM_FRAMES:
            self.maybe_raise_quality()
        if viewer.blocked and not viewer.in_flight:
            viewer.blocked = False
            self.request_keyframe(force=True)

    def congested(self):
        now = time.monotonic()
        self.last_congestion = now
        if self.level < len(STREAM_QUALITY_LEVELS) - 1 and now - self.last_level_change > STREAM_STEP_DOWN_SECONDS:
            self.set_level(self.level + 1)

    def maybe_raise_quality(self):
        now = time.monotonic()
        if self.level > 0 and now - self.last_congestion > STREAM_STEP_UP_CALM_SECONDS and now - self.last_level_change > STREAM_STEP_UP_SECONDS:
            self.set_level(self.level - 1)

    def set_level(self, level):
        self.level = level
        self.last_level_change = time.monotonic()
        bit_rate, frame_rate = STREAM_QUALITY_LEVELS[level]
        self.command(f"b{bit_rate}")
        self.command(f"r{frame_rate}")
        log.info("Screen streaming quality: %.1f Mbit/s, %d fps", bit_rate / 1e6, frame_rate)

    async def start(self, width):
        self.width = min(width, STREAM_MAX_WIDTH_PIXELS)
        for session in self.rtc_sessions.values():
            session.needs_keyframe = True
        bit_rate, frame_rate = STREAM_QUALITY_LEVELS[self.level]
        try:
            self.process = await asyncio.create_subprocess_exec(
                str(self.helper_path), str(min(width, STREAM_MAX_WIDTH_PIXELS)), str(STREAM_FRAME_RATE), str(bit_rate),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            log.warning("Screen streaming unavailable: %s", error)
            await self.give_up()
            return
        self.command(f"r{frame_rate}")
        asyncio.create_task(self.read_chunks(self.process))
        asyncio.create_task(self.read_messages(self.process))

    async def read_messages(self, process):
        while True:
            line = await process.stderr.readline()
            if not line:
                return
            log.info("%s", line.decode("utf-8", "replace").strip())

    async def read_chunks(self, process):
        chunks_sent = 0
        try:
            while True:
                header = await process.stdout.readexactly(4)
                body = await process.stdout.readexactly(struct.unpack(">I", header)[0])
                chunks_sent += 1
                self.deliver(body[:1] == b"\x01", body)
        except asyncio.IncompleteReadError:
            pass
        await process.wait()
        if process is not self.process:
            return
        self.process = None
        if self.viewers:
            log.warning("Screen streaming stopped (code %s); using pictures instead", process.returncode)
            if chunks_sent == 0:
                await self.give_up()
            else:
                for viewer in self.viewers.values():
                    viewer.needs_keyframe, viewer.blocked = True, False
                    viewer.in_flight.clear()
                await self.start(max(viewer.width for viewer in self.viewers.values()))

    def deliver(self, key_frame, body):
        self.sequence += 1
        payload = VIDEO_KIND + struct.pack(">I", self.sequence) + body
        now = time.monotonic()
        for connection, viewer in list(self.viewers.items()):
            session = self.rtc_sessions.get(connection)
            if session is not None and session.connected:
                session.push(key_frame, body[1:])
                continue
            if viewer.blocked or (viewer.needs_keyframe and not key_frame):
                continue
            if len(viewer.in_flight) >= STREAM_DROP_FRAMES or sum(size for _, size in viewer.in_flight.values()) >= STREAM_DROP_BYTES:
                viewer.blocked = True
                viewer.needs_keyframe = True
                self.congested()
                continue
            viewer.needs_keyframe = False
            viewer.in_flight[self.sequence] = (now, len(payload))
            viewer.sending = asyncio.create_task(self.send(connection, payload, viewer.sending))

    async def send(self, connection, payload, previous):
        if previous is not None:
            await asyncio.gather(previous, return_exceptions=True)
        try:
            await connection.send_bytes(payload)
        except Exception:
            self.viewers.pop(connection, None)

    async def give_up(self):
        self.failed = True
        for connection, viewer in list(self.viewers.items()):
            self.viewers.pop(connection, None)
            try:
                await connection.send_json({"type": "previewMode", "mode": "pictures"})
            except Exception:
                continue
            self.fallback.subscribe(connection, viewer.width)

    def stop(self):
        if self.process is not None and self.process.returncode is None:
            try:
                self.process.stdin.close()
                self.process.terminate()
            except (OSError, ProcessLookupError):
                pass
        self.process = None


class StreamViewer:
    def __init__(self, width):
        self.width = clamp_width(width)
        self.needs_keyframe = True
        self.blocked = False
        self.in_flight = {}
        self.sending = None

SCREEN_RECORDING_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


class ScreenRecordingPermission:
    def __init__(self):
        self.requested = False

    async def allowed(self):
        try:
            import Quartz

            if Quartz.CGPreflightScreenCaptureAccess():
                return True
        except (ImportError, AttributeError):
            return True
        if not self.requested:
            return False
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", "import Quartz, sys; sys.exit(0 if Quartz.CGPreflightScreenCaptureAccess() else 1)",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            granted = await asyncio.wait_for(process.wait(), 10) == 0
        except (OSError, asyncio.TimeoutError):
            return False
        if granted and os.environ.get("MAC_REMOTE_SERVICE"):
            log.info("Screen Recording turned on; restarting so it takes effect")
            asyncio.get_running_loop().call_later(0.5, os._exit, 0)
        return False

    def request(self):
        if self.requested:
            return
        self.requested = True
        log.warning("Screen Recording is off for Mac Remote; asking for it and opening System Settings")
        try:
            import Quartz

            Quartz.CGRequestScreenCaptureAccess()
        except (ImportError, AttributeError):
            pass
        subprocess.Popen(["open", SCREEN_RECORDING_SETTINGS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class AlwaysAllowed:
    async def allowed(self):
        return True

    def request(self):
        pass
