import asyncio
import logging
import re
from pathlib import Path

APP_FOLDERS = [
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path.home() / "Applications",
]
MISSION_CONTROL_PATHS = [
    Path("/System/Applications/Mission Control.app/Contents/MacOS/Mission Control"),
    Path("/Applications/Mission Control.app/Contents/MacOS/Mission Control"),
]
FIND_RESULT_LIMIT = 30
FIND_TIMEOUT_SECONDS = 4
LSAPPINFO_FIELD = re.compile(r'"(?:LSDisplayName|pid)"\s*=\s*"?([^"\n]+)"?')

log = logging.getLogger("remote")


async def run_output(*arguments):
    try:
        process = await asyncio.create_subprocess_exec(
            *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        output, _ = await asyncio.wait_for(process.communicate(), FIND_TIMEOUT_SECONDS)
    except (OSError, asyncio.TimeoutError):
        return ""
    return output.decode("utf-8", "replace").strip()


async def launch(*arguments):
    try:
        await asyncio.create_subprocess_exec(*arguments, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    except OSError as error:
        log.warning("Could not run %s: %s", arguments[0], error)


def installed_apps():
    names = set()
    for folder in APP_FOLDERS:
        if folder.is_dir():
            names.update(entry.stem for entry in folder.glob("*.app"))
    return sorted(names, key=str.lower)


def relative_folder(path):
    folder = path.parent
    try:
        return "~/" + str(folder.relative_to(Path.home())) if folder != Path.home() else "~"
    except ValueError:
        return str(folder)


class MacDeck:
    def __init__(self, press_shortcut):
        self.press_shortcut = press_shortcut

    async def list_apps(self):
        return installed_apps()

    async def open_app(self, name):
        if name in installed_apps():
            await launch("open", "-a", name)

    async def open_url(self, url):
        if url.startswith(("https://", "http://")):
            await launch("open", url)

    async def mission_control(self, show_desktop=False):
        for path in MISSION_CONTROL_PATHS:
            if path.exists():
                await launch(str(path), *(["1"] if show_desktop else []))
                return
        self.press_shortcut("show_desktop" if show_desktop else "mission_control")

    async def front_app(self):
        session = await run_output("lsappinfo", "front")
        if not session:
            return None
        name_output = await run_output("lsappinfo", "info", "-only", "name", session)
        process_output = await run_output("lsappinfo", "info", "-only", "pid", session)
        name_match = LSAPPINFO_FIELD.search(name_output)
        process_match = LSAPPINFO_FIELD.search(process_output)
        if not name_match or not process_match:
            return None
        return {"name": name_match.group(1), "pid": int(process_match.group(1))}

    async def quit_app(self, process):
        from AppKit import NSRunningApplication

        application = NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
        if application is not None:
            application.terminate()

    async def close_window(self, process):
        try:
            from HIServices import (
                AXUIElementCopyAttributeValue,
                AXUIElementCreateApplication,
                AXUIElementPerformAction,
                kAXCloseButtonAttribute,
                kAXFocusedWindowAttribute,
                kAXPressAction,
            )

            application = AXUIElementCreateApplication(process)
            error, window = AXUIElementCopyAttributeValue(application, kAXFocusedWindowAttribute, None)
            if not error and window is not None:
                error, button = AXUIElementCopyAttributeValue(window, kAXCloseButtonAttribute, None)
                if not error and button is not None and AXUIElementPerformAction(button, kAXPressAction) == 0:
                    return
        except ImportError:
            pass
        self.press_shortcut("close_window")

    async def find(self, query):
        query = query.strip()
        if not query:
            return []
        try:
            process = await asyncio.create_subprocess_exec(
                "mdfind", "-name", query, "-onlyin", str(Path.home()),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            return []
        results = []
        try:
            while len(results) < FIND_RESULT_LIMIT:
                line = await asyncio.wait_for(process.stdout.readline(), FIND_TIMEOUT_SECONDS)
                if not line:
                    break
                path = Path(line.decode("utf-8", "replace").strip())
                if any(part.startswith(".") or part == "Library" for part in path.parts):
                    continue
                results.append({"name": path.name, "folder": relative_folder(path), "path": str(path)})
        except asyncio.TimeoutError:
            pass
        finally:
            if process.returncode is None:
                process.kill()
        return results

    async def reveal(self, path):
        target = Path(path)
        if target.exists() and Path.home() in target.parents:
            await launch("open", "-R", str(target))


class DryRunDeck:
    async def list_apps(self):
        return ["App Store", "Calendar", "Dia", "Finder", "Music", "Notes", "Safari", "Spotify", "System Settings", "Terminal"]

    async def front_app(self):
        return {"name": "Dia", "pid": 4242}

    async def find(self, query):
        if not query.strip():
            return []
        return [
            {"name": f"{query} notes.txt", "folder": "~/Documents", "path": f"/Users/demo/Documents/{query} notes.txt"},
            {"name": f"{query}.pdf", "folder": "~/Downloads", "path": f"/Users/demo/Downloads/{query}.pdf"},
        ]

    def __getattr__(self, name):
        async def record(*arguments, **options):
            log.info("deck %s%s%s", name, arguments, options or "")

        return record
