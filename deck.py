import asyncio
import logging
import os
import re
from pathlib import Path

APP_FOLDERS = [
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path.home() / "Applications",
]
DOCK_FUNCTION_BUNDLES = [
    "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework",
    "/System/Library/Frameworks/ApplicationServices.framework",
]
DOCK_NOTIFICATIONS = {"mission_control": "com.apple.expose.awake", "show_desktop": "com.apple.showdesktop.awake"}
APP_ICON_PIXELS = 128
FIND_RESULT_LIMIT = 30
FIND_TIMEOUT_SECONDS = 4
QUIT_CHECKS = 6
QUIT_CHECK_SECONDS = 0.25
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


def installed_app_paths():
    paths = {}
    for folder in APP_FOLDERS:
        if folder.is_dir():
            for entry in folder.glob("*.app"):
                paths.setdefault(entry.stem, entry)
    return paths


def installed_apps():
    return sorted(installed_app_paths(), key=str.lower)


def render_app_icon(app_path, size):
    from AppKit import (
        NSBitmapImageRep,
        NSCompositingOperationSourceOver,
        NSDeviceRGBColorSpace,
        NSGraphicsContext,
        NSWorkspace,
        NSZeroRect,
    )

    icon = NSWorkspace.sharedWorkspace().iconForFile_(str(app_path))
    bitmap = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, NSDeviceRGBColorSpace, 0, 0
    )
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap))
    icon.drawInRect_fromRect_operation_fraction_(((0, 0), (size, size)), NSZeroRect, NSCompositingOperationSourceOver, 1.0)
    NSGraphicsContext.restoreGraphicsState()
    return bytes(bitmap.representationUsingType_properties_(4, {}))


def send_dock_notification(notification):
    try:
        import objc
        from Foundation import NSBundle
    except ImportError:
        return False
    functions = {}
    for bundle_path in DOCK_FUNCTION_BUNDLES:
        bundle = NSBundle.bundleWithPath_(bundle_path)
        if bundle is not None:
            objc.loadBundleFunctions(bundle, functions, [("CoreDockSendNotification", b"v@^v")])
        if "CoreDockSendNotification" in functions:
            functions["CoreDockSendNotification"](notification, None)
            return True
    return False


def relative_folder(path):
    folder = path.parent
    try:
        return "~/" + str(folder.relative_to(Path.home())) if folder != Path.home() else "~"
    except ValueError:
        return str(folder)


class MacDeck:
    def __init__(self, press_shortcut):
        self.press_shortcut = press_shortcut
        self.icon_cache = {}

    async def app_icon(self, name):
        if name in self.icon_cache:
            return self.icon_cache[name]
        app_path = installed_app_paths().get(name)
        if app_path is None:
            return None
        try:
            icon = render_app_icon(app_path, APP_ICON_PIXELS)
        except Exception as error:
            log.warning("Could not draw the icon for %s: %s", name, error)
            icon = None
        self.icon_cache[name] = icon
        return icon

    async def list_apps(self):
        return installed_apps()

    async def open_app(self, name):
        if name in installed_apps():
            await launch("open", "-a", name)

    async def open_url(self, url):
        if url.startswith(("https://", "http://")):
            await launch("open", url)

    async def mission_control(self, show_desktop=False):
        action = "show_desktop" if show_desktop else "mission_control"
        try:
            if send_dock_notification(DOCK_NOTIFICATIONS[action]):
                return
        except Exception as error:
            log.warning("Dock notification failed for %s: %s", action, error)
        log.info("Using keyboard shortcut for %s", action)
        if show_desktop:
            self.press_shortcut("show_desktop")
        else:
            await launch("open", "-b", "com.apple.exposelauncher")

    async def front_app(self):
        session = await run_output("lsappinfo", "front")
        if session:
            name_output = await run_output("lsappinfo", "info", "-only", "name", session)
            process_output = await run_output("lsappinfo", "info", "-only", "pid", session)
            name_match = LSAPPINFO_FIELD.search(name_output)
            process_match = LSAPPINFO_FIELD.search(process_output)
            if name_match and process_match:
                return {"name": name_match.group(1), "pid": int(process_match.group(1))}
        log.info("lsappinfo gave no front app (%r); using the frontmost window instead", session)
        return front_window_app()

    async def quit_app(self, process):
        from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication

        application = NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
        if application is None:
            log.info("Quit: no app with process %s", process)
            return
        name = application.localizedName()
        if application.terminate():
            log.info("Quit %s: asked it to quit", name)
            return
        if not process_running(process):
            return
        application.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
        for _ in range(QUIT_CHECKS):
            await asyncio.sleep(QUIT_CHECK_SECONDS)
            front = await self.front_app()
            if front and front["pid"] == process:
                log.info("Quit %s: it refused, pressing Command-Q", name)
                self.press_shortcut("quit_app")
                return
        log.info("Quit %s: it refused and didn't come to the front, so nothing else was pressed", name)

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

    async def list_shortcuts(self):
        output = await run_output("shortcuts", "list")
        return sorted({line.strip() for line in output.splitlines() if line.strip()}, key=str.lower)

    async def run_shortcut(self, name):
        if name and name in await self.list_shortcuts():
            log.info("Running shortcut %s", name)
            await launch("shortcuts", "run", name)

    async def reveal(self, path):
        target = Path(path).resolve()
        if target.exists() and Path.home().resolve() in target.parents:
            await launch("open", "-R", str(target))


class DryRunDeck:
    async def app_icon(self, name):
        return None

    async def list_apps(self):
        return ["App Store", "Calendar", "Dia", "Finder", "Music", "Notes", "Safari", "Spotify", "System Settings", "Terminal"]

    async def front_app(self):
        return {"name": "Dia", "pid": 4242}

    async def list_shortcuts(self):
        return ["Focus Mode", "Lock Screen", "Morning Routine", "Start Meeting"]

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


def front_window_app():
    try:
        import Quartz
        from AppKit import NSRunningApplication
    except ImportError:
        return None
    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID
    ) or []
    for window in windows:
        if window.get("kCGWindowLayer") != 0:
            continue
        process = int(window.get("kCGWindowOwnerPID", 0))
        application = NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
        if application is None or application.activationPolicy() != 0:
            continue
        return {"name": str(application.localizedName() or window.get("kCGWindowOwnerName", "")), "pid": process}
    return None


def process_running(process):
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
