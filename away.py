import asyncio
import logging
import os
import tempfile
import time
from pathlib import Path

KEEP_AWAKE_GRACE_SECONDS = 30 * 60
PREVIEW_INTERVAL_SECONDS = 1.5
PREVIEW_WIDTH_PIXELS = 480
PREVIEW_JPEG_QUALITY = "55"

log = logging.getLogger("remote")


async def run_quietly(*arguments):
    try:
        process = await asyncio.create_subprocess_exec(
            *arguments, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError:
        return False
    return await process.wait() == 0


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
    def __init__(self, broadcast):
        self.broadcast = broadcast
        self.subscribers = set()
        self.frame = None
        self.version = 0
        self.capture_task = None

    def subscribe(self, connection):
        self.subscribers.add(connection)
        if self.capture_task is None or self.capture_task.done():
            self.capture_task = asyncio.create_task(self.capture_loop())

    def unsubscribe(self, connection):
        self.subscribers.discard(connection)

    async def capture_loop(self):
        with tempfile.TemporaryDirectory() as folder:
            capture_path = Path(folder) / "screen.jpg"
            while self.subscribers:
                started = time.monotonic()
                data = await self.capture(capture_path)
                if data and data != self.frame:
                    self.frame = data
                    self.version += 1
                    await self.broadcast(self.subscribers, self.version)
                await asyncio.sleep(max(0.2, PREVIEW_INTERVAL_SECONDS - (time.monotonic() - started)))

    async def capture(self, capture_path):
        if not await run_quietly("screencapture", "-x", "-C", "-m", "-t", "jpg", str(capture_path)):
            return None
        if not await run_quietly(
            "sips", "--resampleWidth", str(PREVIEW_WIDTH_PIXELS), "-s", "formatOptions", PREVIEW_JPEG_QUALITY, str(capture_path)
        ):
            return None
        return capture_path.read_bytes()
