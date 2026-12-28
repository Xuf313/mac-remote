import asyncio
import logging
from pathlib import Path

IDLE_STOP_SECONDS = 300
STYLES = {"dot", "spotlight"}

log = logging.getLogger("remote")


class LaserPointer:
    def __init__(self, helper_path):
        self.helper_path = helper_path
        self.process = None
        self.style = None
        self.shown = False
        self.idle_task = None

    def available(self):
        return self.helper_path is not None and Path(self.helper_path).exists()

    async def ensure_running(self):
        if self.process is not None and self.process.returncode is None:
            return True
        if not self.available():
            return False
        try:
            self.process = await asyncio.create_subprocess_exec(
                str(self.helper_path), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as error:
            log.warning("Laser pointer unavailable: %s", error)
            return False
        self.style = None
        log.info("Laser pointer ready")
        return True

    def send(self, line):
        try:
            self.process.stdin.write(line.encode() + b"\n")
        except (AttributeError, OSError, RuntimeError):
            self.process = None

    async def show(self, x, y, style):
        if self.idle_task is not None:
            self.idle_task.cancel()
            self.idle_task = None
        if not await self.ensure_running():
            return False
        style = style if style in STYLES else "dot"
        if style != self.style:
            self.send(style)
            self.style = style
        self.send(f"show {min(max(x, 0.0), 1.0):.4f} {min(max(y, 0.0), 1.0):.4f}")
        self.shown = True
        return True

    def hide(self):
        if self.process is not None and self.process.returncode is None:
            self.send("hide")
        self.shown = False
        if self.idle_task is None:
            self.idle_task = asyncio.create_task(self.stop_when_idle())

    async def stop_when_idle(self):
        await asyncio.sleep(IDLE_STOP_SECONDS)
        self.idle_task = None
        self.stop()

    def stop(self):
        if self.process is not None and self.process.returncode is None:
            try:
                self.process.stdin.close()
                self.process.terminate()
            except (OSError, ProcessLookupError):
                pass
        self.process = None


class DryRunLaser:
    def __init__(self):
        self.shown = False

    def available(self):
        return True

    async def show(self, x, y, style):
        if not self.shown:
            log.info("laser on (%s) at %.2f, %.2f", style, x, y)
        self.shown = True
        return True

    def hide(self):
        if self.shown:
            log.info("laser off")
        self.shown = False

    def stop(self):
        pass
