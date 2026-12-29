import asyncio
import time
import logging
import os
import plistlib
import re
import sys
from pathlib import Path

REPOSITORY = "Xuf313/mac-remote"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
INSTALLER_URL = f"https://github.com/{REPOSITORY}/releases/download/{{version}}/install.sh"
FIRST_CHECK_DELAY_SECONDS = 10
CHECK_INTERVAL_SECONDS = 30 * 60
CHECK_ON_CONNECT_SECONDS = 5 * 60
UPDATE_TIMEOUT_SECONDS = 4 * 60
VERSION_PATTERN = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
UPDATE_LABEL = "com.mac-remote.update"
INSTALLED_APP_DIR = Path.home() / "Library" / "Application Support" / "Mac Remote" / "app"

log = logging.getLogger("remote")


async def run_quietly(*arguments):
    try:
        process = await asyncio.create_subprocess_exec(*arguments, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    except OSError:
        return False
    return await process.wait() == 0


def version_numbers(version):
    match = VERSION_PATTERN.match(version or "")
    return tuple(int(part) for part in match.groups()) if match else None


class Updater:
    def __init__(self, base_dir, log_file, on_update_found):
        self.base_dir = Path(base_dir)
        self.log_file = log_file
        self.on_update_found = on_update_found
        self.current = self.read_version()
        self.latest = None
        self.updating = False
        self.failed = None
        self.check_task = None
        self.watch_task = None
        self.last_check = 0.0

    def read_version(self):
        try:
            version = (self.base_dir / "VERSION").read_text().strip()
        except OSError:
            return "dev"
        return version if version_numbers(version) else "dev"

    def can_update(self):
        return self.base_dir.resolve() == INSTALLED_APP_DIR.resolve() and version_numbers(self.current) is not None

    def update_available(self):
        current, latest = version_numbers(self.current), version_numbers(self.latest)
        return current is not None and latest is not None and latest > current

    def summary(self):
        return {
            "version": self.current,
            "latest": self.latest if self.update_available() else None,
            "canUpdate": self.can_update(),
            "updating": self.updating,
            "failed": self.failed,
        }

    def start(self):
        if self.check_task is None and version_numbers(self.current) is not None:
            self.check_task = asyncio.create_task(self.check_regularly())

    async def check_regularly(self):
        await asyncio.sleep(FIRST_CHECK_DELAY_SECONDS)
        while True:
            await self.check()
            await asyncio.sleep(CHECK_INTERVAL_SECONDS)

    def check_if_stale(self):
        if version_numbers(self.current) is not None and time.monotonic() - self.last_check > CHECK_ON_CONNECT_SECONDS:
            asyncio.create_task(self.check())

    async def check(self):
        from aiohttp import ClientError, ClientSession, ClientTimeout

        self.last_check = time.monotonic()

        try:
            async with ClientSession(timeout=ClientTimeout(total=20), headers={"User-Agent": "mac-remote-update-check"}) as session:
                async with session.get(LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"}) as response:
                    if response.status != 200:
                        return
                    release = await response.json()
        except (ClientError, asyncio.TimeoutError, ValueError) as error:
            log.info("Update check failed: %s", error)
            return
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not version_numbers(tag) or tag == self.latest:
            return
        self.latest = tag
        if self.update_available():
            log.info("Update available: %s (running %s)", tag, self.current)
            await self.on_update_found(self.summary())

    async def install(self):
        if self.updating or not self.can_update() or not self.update_available():
            return False
        self.updating = True
        self.failed = None
        version = self.latest
        log.info("Updating to %s", version)
        script = 'set -o pipefail; curl -fsSL "$MAC_REMOTE_INSTALLER_URL" | bash'
        job = {
            "Label": UPDATE_LABEL,
            "ProgramArguments": ["/bin/bash", "-c", script],
            "EnvironmentVariables": {
                "MAC_REMOTE_VERSION": version,
                "MAC_REMOTE_INSTALLER_URL": INSTALLER_URL.format(version=version),
                "MAC_REMOTE_UPDATE": "1",
                "MAC_REMOTE_PYTHON": os.path.realpath(sys.executable),
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            },
            "RunAtLoad": True,
            "StandardOutPath": str(self.log_file),
            "StandardErrorPath": str(self.log_file),
        }
        job_file = self.base_dir.parent / "update.plist"
        job_file.write_bytes(plistlib.dumps(job))
        domain = f"gui/{os.getuid()}"
        await run_quietly("launchctl", "bootout", f"{domain}/{UPDATE_LABEL}")
        if not await run_quietly("launchctl", "bootstrap", domain, str(job_file)):
            log.warning("Could not start the update")
            self.updating = False
            return False
        self.watch_task = asyncio.create_task(self.give_up_later(version))
        return True

    async def give_up_later(self, version):
        await asyncio.sleep(UPDATE_TIMEOUT_SECONDS)
        if not self.updating:
            return
        self.updating = False
        self.failed = version
        log.warning("Update to %s didn't finish; the lines above in this log say why", version)
        await self.on_update_found(self.summary())
