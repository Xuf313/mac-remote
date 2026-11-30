import asyncio
import logging
import os
import struct
import subprocess
import tempfile
import time

KEEP_AWAKE_GRACE_SECONDS = 30 * 60
PREVIEW_MIN_INTERVAL_SECONDS = 0.1
PREVIEW_RETRY_SECONDS = 1.0
PREVIEW_MIN_WIDTH_PIXELS = 320
PREVIEW_MAX_WIDTH_PIXELS = 1600
PREVIEW_DEFAULT_WIDTH_PIXELS = 1000
PREVIEW_JPEG_QUALITY = 0.6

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
                payload = struct.pack("<ff", *(cursor or (-1.0, -1.0)))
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
