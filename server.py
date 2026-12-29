import argparse
import asyncio
import json
import logging
import os
import secrets
import socket
import ssl
import subprocess
import sys
from pathlib import Path

from aiohttp import WSMsgType, web

import webrtc
import widget
from laser import DryRunLaser, LaserPointer
from away import AlwaysAllowed, KeepAwake, ScreenPreview, ScreenRecordingPermission, ScreenStream
from deck import DryRunDeck, MacDeck
from now_playing import NowPlayingWatcher, image_content_type
from control import ControlChannel
from updates import Updater
from security import (
    MAX_QUERY_CHARACTERS,
    MAX_TEXT_CHARACTERS,
    MAX_URL_CHARACTERS,
    SECURITY_HEADERS,
    FailedAttempts,
    ensure_certificate,
    same_origin,
    tailscale_identity,
)

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "state"
CERT_FILE = STATE_DIR / "cert.pem"
AUTHORITY_FILE = STATE_DIR / "ca.pem"
KEY_FILE = STATE_DIR / "key.pem"
CERT_HOSTS_FILE = STATE_DIR / "cert_hosts.txt"
TOKEN_FILE = STATE_DIR / "token.txt"
LOG_FILE = Path.home() / "Library" / "Logs" / "mac-remote.log"
PID_FILE = STATE_DIR / "server.pid"
STALE_SERVER_WAIT_SECONDS = 3
ARTWORK_FILE = STATE_DIR / "artwork"
INDEX_FILE = BASE_DIR / "static" / "index.html"
APP_FILES_DIR = BASE_DIR / "static" / "app"
SCREEN_STREAM_HELPER = BASE_DIR / "bin" / "screen-stream"
LASER_HELPER = BASE_DIR / "bin" / "laser-overlay"
BROWSER_APPS = {"Safari", "Google Chrome", "Chrome", "Arc", "Dia", "Firefox", "Microsoft Edge", "Brave Browser", "Opera", "Vivaldi"}
MAX_SDP_CHARACTERS = 20000
TAILSCALE_CHECK_SECONDS = 60
MAX_ACTION_CHARACTERS = 2000
PUBLIC_IMAGES = {name: BASE_DIR / "static" / name for name in ("apple-touch-icon.png", "favicon.png", "icon-512.png")}

log = logging.getLogger("remote")


class DryRunInput:
    def screen_size(self):
        return 1920, 1080

    def __getattr__(self, name):
        return lambda *arguments: log.info("%s%s", name, arguments)


def detect_lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def listen_addresses():
    addresses = ["0.0.0.0"]
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            probe.bind(("::", 0))
        addresses.append("::")
    except OSError:
        pass
    return addresses


def bonjour_name():
    try:
        local_host_name = subprocess.run(
            ["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=2
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        local_host_name = ""
    return f"{local_host_name or socket.gethostname().split('.')[0]}.local"


def host_names():
    return sorted({bonjour_name(), socket.gethostname(), "localhost"})


def prepare_state_dir():
    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    STATE_DIR.chmod(0o700)


def load_token(reset=False):
    prepare_state_dir()
    if TOKEN_FILE.exists() and not reset:
        return TOKEN_FILE.read_text().strip()
    token = secrets.token_urlsafe(16)
    TOKEN_FILE.write_text(token)
    TOKEN_FILE.chmod(0o600)
    return token


def unit_interval(value):
    number = float(value)
    return min(max(number, 0.0), 1.0) if number == number else 0.5


def build_dispatch(controller):
    return {
        "move": lambda message: controller.move(float(message["dx"]), float(message["dy"])),
        "scroll": lambda message: controller.scroll(float(message["dx"]), float(message["dy"])),
        "click": lambda message: controller.click(message.get("button", "left"), int(message.get("clickState", 1))),
        "button": lambda message: controller.set_button(message.get("button", "left"), bool(message["pressed"])),
        "key": lambda message: controller.press_key(message["name"]),
        "media": lambda message: controller.press_media_key(message["name"]),
        "text": lambda message: controller.type_text(str(message["value"])[:MAX_TEXT_CHARACTERS]),
        "center": lambda message: controller.center(),
        "pointAt": lambda message: controller.point_at(unit_interval(message["x"]), unit_interval(message["y"])),
        "shortcut": lambda message: controller.press_shortcut(message["name"]),
        "combo": lambda message: controller.press_combo(str(message["key"]), [str(modifier) for modifier in message.get("modifiers", [])][:4]),
    }


async def broadcast_now_playing(connections, info):
    for connection in list(connections):
        try:
            await connection.send_json({"type": "nowPlaying", "info": info})
        except Exception:
            connections.discard(connection)


def presentation_start_keys(app_name):
    if app_name == "Keynote":
        return "p", ["option", "command"]
    if app_name in ("Microsoft PowerPoint", "PowerPoint"):
        return "return", ["command", "shift"]
    if app_name in BROWSER_APPS:
        return "return", ["command"]
    if app_name == "Preview":
        return "f", ["command", "shift"]
    return "f", ["control", "command"]


def build_app(controller, token, deck, preview_capture=None, stream_helper=SCREEN_STREAM_HELPER, screen_permission=None, control=None, laser=None):
    handlers = build_dispatch(controller)
    watcher = NowPlayingWatcher(ARTWORK_FILE, broadcast_now_playing)
    keep_awake = KeepAwake()
    preview = ScreenPreview(preview_capture)
    stream = ScreenStream(stream_helper, preview)
    screen_permission = screen_permission or ScreenRecordingPermission()
    background_tasks = set()
    failed_attempts = FailedAttempts()
    connections = set()

    control = control or ControlChannel()
    laser = laser or LaserPointer(LASER_HELPER)

    async def announce_update(summary):
        control.publish(about=summary)
        for connection in list(connections):
            try:
                await connection.send_json({"type": "about", "about": summary})
            except Exception:
                connections.discard(connection)

    updater = Updater(BASE_DIR, LOG_FILE, announce_update)

    async def update_from_menu():
        await updater.install()
        await announce_update(updater.summary())

    control.handlers["update"] = update_from_menu
    control.publish(about=updater.summary(), connections=0)

    def authorized(request):
        address = request.remote or "unknown"
        if failed_attempts.blocked(address):
            raise web.HTTPTooManyRequests()
        if secrets.compare_digest(request.query.get("token", ""), token):
            return True
        failed_attempts.record(address)
        return False

    async def add_security_headers(request, response):
        response.headers.update(SECURITY_HEADERS)
        if request.path.startswith("/app/"):
            response.headers["Cache-Control"] = "no-cache"

    async def artwork(request):
        if not authorized(request) or not ARTWORK_FILE.exists():
            raise web.HTTPNotFound()
        data = ARTWORK_FILE.read_bytes()
        return web.Response(body=data, content_type=image_content_type(data), headers={"Cache-Control": "max-age=86400"})

    async def handle_now_playing_message(connection, message):
        kind = message["type"]
        if kind == "nowPlaying":
            if message.get("enabled"):
                watcher.subscribe(connection)
                await connection.send_json({"type": "nowPlaying", "info": watcher.current})
            else:
                watcher.unsubscribe(connection)
        elif kind == "seek":
            await watcher.seek_by(float(message["seconds"]), controller.press_key)
        elif kind == "seekTo":
            await watcher.seek_to(max(0.0, float(message["position"])))

    widget_builtins = {
        "missionControl": lambda: deck.mission_control(),
        "showDesktop": lambda: deck.mission_control(show_desktop=True),
        "screenshot": lambda: controller.press_shortcut("screenshot"),
        "record": lambda: controller.press_shortcut("record_screen"),
        "stopRecording": lambda: controller.press_shortcut("stop_recording"),
        "lock": lambda: controller.press_combo("q", ["control", "command"]),
        "escape": lambda: controller.press_key("escape"),
        "return": lambda: controller.press_key("enter"),
        "fullscreen": lambda: controller.press_shortcut("fullscreen"),
        "browserBack": lambda: controller.press_shortcut("browser_back"),
        "browserForward": lambda: controller.press_shortcut("browser_forward"),
        "previousTab": lambda: controller.press_shortcut("previous_tab"),
        "nextTab": lambda: controller.press_shortcut("next_tab"),
        "previousDesktop": lambda: controller.press_shortcut("previous_space"),
        "nextDesktop": lambda: controller.press_shortcut("next_space"),
        "closeWindow": lambda: controller.press_shortcut("close_window"),
        "center": lambda: controller.center(),
        "rightClick": lambda: controller.click("right", 1),
    }

    async def run_button_action(action):
        kind = action.get("kind")
        name = str(action.get("name", ""))
        if kind == "media":
            controller.press_media_key(name)
        elif kind == "combo":
            controller.press_combo(str(action.get("key", "")), [str(modifier) for modifier in action.get("modifiers", [])][:4])
        elif kind == "app":
            await deck.open_app(name)
        elif kind == "website":
            await deck.open_url(str(action.get("url", ""))[:MAX_URL_CHARACTERS])
        elif kind == "text":
            controller.type_text(str(action.get("value", ""))[:MAX_TEXT_CHARACTERS])
            if action.get("pressReturn"):
                controller.press_key("enter")
        elif kind == "shortcut":
            await deck.run_shortcut(name[:MAX_QUERY_CHARACTERS])
        elif kind == "builtin" and name in widget_builtins:
            result = widget_builtins[name]()
            if asyncio.iscoroutine(result):
                await result
        else:
            raise ValueError(f"unsupported button {kind}")

    def action_from_query(request):
        raw = request.query.get("action", "")
        if len(raw) > MAX_ACTION_CHARACTERS:
            raise web.HTTPBadRequest(text="action too long")
        try:
            action = json.loads(raw)
        except ValueError:
            raise web.HTTPBadRequest(text="action is not valid JSON")
        if not isinstance(action, dict):
            raise web.HTTPBadRequest(text="action must be an object")
        return action

    async def run_from_widget(request):
        if not authorized(request):
            raise web.HTTPForbidden()
        action = action_from_query(request)
        try:
            await run_button_action(action)
        except (KeyError, ValueError, TypeError) as error:
            raise web.HTTPBadRequest(text=str(error))
        return web.json_response({"ok": True}, headers={"Cache-Control": "no-store"})

    async def widget_shortcut(request):
        if not authorized(request):
            raise web.HTTPForbidden()
        action = action_from_query(request)
        name = request.query.get("name", "Mac Remote")[:widget.MAX_NAME_CHARACTERS]
        data = await widget.signed_shortcut(widget.run_link(request.host, token, action))
        if data is None:
            raise web.HTTPServiceUnavailable(text="The Mac could not make this shortcut. Check that you are signed in to iCloud on the Mac, then try again.")
        log.info("Made a widget shortcut: %s", name)
        return web.Response(
            body=data,
            content_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{widget.shortcut_file_name(name)}"', "Cache-Control": "no-store"},
        )

    async def app_icon(request):
        if not authorized(request):
            raise web.HTTPNotFound()
        icon = await deck.app_icon(request.query.get("name", ""))
        if icon is None:
            raise web.HTTPNotFound()
        return web.Response(body=icon, content_type="image/png", headers={"Cache-Control": "max-age=86400"})

    async def handle_away_message(connection, message):
        kind = message["type"]
        if kind == "ping":
            await connection.send_json({"type": "pong", "sent": message.get("sent")})
        elif kind == "keepAwake":
            await keep_awake.set_requested(connection, bool(message.get("enabled")))
        elif kind == "preview":
            if not message.get("enabled"):
                preview.unsubscribe(connection)
                stream.unsubscribe(connection)
                return
            if not await screen_permission.allowed():
                preview.unsubscribe(connection)
                stream.unsubscribe(connection)
                screen_permission.request()
                await connection.send_json({"type": "previewMode", "mode": "denied"})
                return
            if message.get("video") and stream.available():
                preview.unsubscribe(connection)
                await connection.send_json({"type": "previewMode", "mode": "video", "webrtc": webrtc.available()})
                await stream.subscribe(connection, message.get("width"))
            else:
                stream.unsubscribe(connection)
                await connection.send_json({"type": "previewMode", "mode": "pictures"})
                preview.subscribe(connection, message.get("width"))
        elif kind == "rtcOffer":
            if connection not in stream.viewers or not webrtc.available():
                await connection.send_json({"type": "rtcUnavailable"})
                return
            session = webrtc.RtcSession(stream, connection)
            stream.attach_rtc(connection, session)
            try:
                answer = await session.answer(str(message.get("sdp", ""))[:MAX_SDP_CHARACTERS])
            except Exception:
                log.exception("WebRTC setup failed")
                stream.detach_rtc(connection)
                await connection.send_json({"type": "rtcUnavailable"})
                return
            await connection.send_json({"type": "rtcAnswer", "sdp": answer})
        elif kind == "rtcClose":
            stream.detach_rtc(connection)
        elif kind == "previewReady":
            preview.request(connection, message.get("width"))
        elif kind == "previewKeyframe":
            stream.request_keyframe(connection)
        elif kind == "videoAck":
            stream.acknowledge(connection, message.get("sequence"))

    async def handle_deck(connection, message):
        try:
            await run_deck_action(connection, message)
        except Exception:
            log.exception("Deck action failed: %s", message.get("action"))

    async def run_deck_action(connection, message):
        action = message.get("action")
        if action == "listApps":
            await connection.send_json({"type": "apps", "names": await deck.list_apps()})
        elif action == "openApp":
            await deck.open_app(str(message.get("name", "")))
        elif action == "openUrl":
            await deck.open_url(str(message.get("url", ""))[:MAX_URL_CHARACTERS])
        elif action == "missionControl":
            await deck.mission_control()
        elif action == "showDesktop":
            await deck.mission_control(show_desktop=True)
        elif action == "frontApp":
            await connection.send_json({"type": "frontApp", "app": await deck.front_app()})
        elif action == "quitApp":
            await deck.quit_app(int(message["pid"]))
        elif action == "closeWindow":
            await deck.close_window(int(message["pid"]))
        elif action == "find":
            results = await deck.find(str(message.get("query", ""))[:MAX_QUERY_CHARACTERS])
            await connection.send_json({"type": "findResults", "id": message.get("id"), "results": results})
        elif action == "startPresentation":
            front = await deck.front_app()
            app_name = (front or {}).get("name", "")
            key, modifiers = presentation_start_keys(app_name)
            controller.press_combo(key, modifiers)
            await connection.send_json({"type": "presentationStarted", "app": app_name})
        elif action == "listShortcuts":
            await connection.send_json({"type": "shortcuts", "names": await deck.list_shortcuts()})
        elif action == "runShortcut":
            await deck.run_shortcut(str(message.get("name", ""))[:MAX_QUERY_CHARACTERS])
        elif action == "reveal":
            await deck.reveal(str(message.get("path", "")))

    async def index(request):
        return web.FileResponse(INDEX_FILE, headers={"Cache-Control": "no-store"})

    async def public_image(request):
        return web.FileResponse(PUBLIC_IMAGES[request.match_info["name"]], headers={"Cache-Control": "max-age=86400"})

    async def certificate(request):
        return web.Response(
            body=AUTHORITY_FILE.read_bytes(),
            content_type="application/x-x509-ca-cert",
            headers={"Content-Disposition": 'attachment; filename="mac-remote.crt"'},
        )

    async def websocket(request):
        if not same_origin(request) or not authorized(request):
            raise web.HTTPForbidden()
        connection = web.WebSocketResponse(heartbeat=10, max_msg_size=64 * 1024)
        await connection.prepare(request)
        log.info("Remote connected from %s", request.remote)
        screen_width, screen_height = controller.screen_size()
        await connection.send_json({"type": "screen", "width": screen_width, "height": screen_height})
        await connection.send_json({"type": "about", "about": updater.summary()})
        updater.check_if_stale()
        connections.add(connection)
        control.publish(connections=len(connections))
        async for frame in connection:
            if frame.type != WSMsgType.TEXT:
                continue
            message = None
            try:
                message = json.loads(frame.data)
                if message["type"] == "deck":
                    background_tasks.add(asyncio.create_task(handle_deck(connection, message)))
                    background_tasks.difference_update({task for task in background_tasks if task.done()})
                elif message["type"] in ("seek", "seekTo"):
                    background_tasks.add(asyncio.create_task(handle_now_playing_message(connection, message)))
                    background_tasks.difference_update({task for task in background_tasks if task.done()})
                elif message["type"] == "update":
                    await updater.install()
                    await announce_update(updater.summary())
                elif message["type"] == "nowPlaying":
                    await handle_now_playing_message(connection, message)
                elif message["type"] == "rtcOffer":
                    background_tasks.add(asyncio.create_task(handle_away_message(connection, message)))
                    background_tasks.difference_update({task for task in background_tasks if task.done()})
                elif message["type"] == "laser":
                    if not await laser.show(unit_interval(message["x"]), unit_interval(message["y"]), str(message.get("style", "dot"))):
                        await connection.send_json({"type": "laserUnavailable"})
                elif message["type"] == "laserOff":
                    laser.hide()
                elif message["type"] in ("ping", "keepAwake", "preview", "previewReady", "previewKeyframe", "videoAck", "rtcClose"):
                    await handle_away_message(connection, message)
                else:
                    handlers[message["type"]](message)
            except Exception:
                log.exception("Could not handle a %s message", message.get("type") if isinstance(message, dict) else "malformed")
        connections.discard(connection)
        control.publish(connections=len(connections))
        if not connections:
            laser.hide()
        watcher.unsubscribe(connection)
        preview.unsubscribe(connection)
        stream.unsubscribe(connection)
        await keep_awake.release(connection)
        log.info("Remote disconnected")
        return connection

    async def start_update_checks(app):
        updater.start()

    app = web.Application()
    app.on_startup.append(start_update_checks)
    app.on_response_prepare.append(add_security_headers)
    app.router.add_get("/", index)
    for image_name in PUBLIC_IMAGES:
        app.router.add_get(f"/{{name:{image_name.replace('.', '[.]')}}}", public_image)
    app.router.add_get("/remote.crt", certificate)
    app.router.add_static("/app/", APP_FILES_DIR)
    app.router.add_get("/ws", websocket)
    app.router.add_get("/artwork/{name}", artwork)
    app.router.add_get("/app-icon", app_icon)
    app.router.add_get("/api/run", run_from_widget)
    app.router.add_get("/api/widget-shortcut", widget_shortcut)
    return app


def print_qr(url):
    if not sys.stdout.isatty():
        return
    try:
        import qrcode
    except ImportError:
        return
    code = qrcode.QRCode(border=1)
    code.add_data(url)
    code.print_ascii(invert=True)


def restart_when_tailscale_changes(known_addresses):
    async def start_watching(app):
        async def watch():
            while True:
                await asyncio.sleep(TAILSCALE_CHECK_SECONDS)
                _, addresses = await asyncio.to_thread(tailscale_identity)
                if sorted(addresses) != sorted(known_addresses):
                    log.info("Tailscale address changed (%s), restarting to add its link", ", ".join(addresses) or "none")
                    os._exit(0)

        app["tailscale_watch"] = asyncio.create_task(watch())

    return start_watching


def restart_when_accessibility_granted(accessibility_granted):
    async def start_watching(app):
        async def watch():
            while not accessibility_granted(prompt=False):
                await asyncio.sleep(3)
            log.info("Accessibility access granted, restarting to apply it")
            os._exit(0)

        app["accessibility_watch"] = asyncio.create_task(watch())

    return start_watching


def stop_stale_server():
    try:
        stale_pid = int(PID_FILE.read_text())
    except (OSError, ValueError):
        stale_pid = None
    if stale_pid and stale_pid != os.getpid():
        command = subprocess.run(["ps", "-o", "command=", "-p", str(stale_pid)], capture_output=True, text=True).stdout
        if "server.py" in command:
            log.info("Stopping an earlier server still running (pid %s)", stale_pid)
            try:
                os.kill(stale_pid, 15)
            except ProcessLookupError:
                pass
            for _ in range(STALE_SERVER_WAIT_SECONDS * 10):
                if subprocess.run(["ps", "-p", str(stale_pid)], capture_output=True).returncode != 0:
                    break
                subprocess.run(["sleep", "0.1"])
    PID_FILE.write_text(str(os.getpid()))


def main():
    parser = argparse.ArgumentParser(description="iPhone air-mouse remote for macOS")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--dry-run", action="store_true", help="log input instead of controlling the Mac")
    parser.add_argument("--print-url", action="store_true", help="print the iPhone link and QR code, then exit")
    parser.add_argument("--check-now-playing", action="store_true", help="print what is detected as playing, then exit")
    parser.add_argument("--reset-token", action="store_true", help="make a new access code (old links stop working), then exit")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if arguments.check_now_playing:
        watcher = NowPlayingWatcher(ARTWORK_FILE, None)
        print(json.dumps(asyncio.run(watcher.snapshot()), indent=2, ensure_ascii=False))
        return

    lan_ip = detect_lan_ip()
    token = load_token(reset=arguments.reset_token)
    tailscale_names, tailscale_ips = tailscale_identity()
    ensure_certificate(STATE_DIR, lan_ip, host_names() + tailscale_names, tailscale_ips)
    running_as_service = bool(os.environ.get("MAC_REMOTE_SERVICE"))
    links = [{"label": f"This Wi-Fi ({bonjour_name()})", "url": f"https://{bonjour_name()}:{arguments.port}/?token={token}"}]
    links.append({"label": f"This Wi-Fi ({lan_ip})", "url": f"https://{lan_ip}:{arguments.port}/?token={token}"})
    if tailscale_ips:
        links.append({"label": f"Tailscale ({tailscale_ips[0]})", "url": f"https://{tailscale_ips[0]}:{arguments.port}/?token={token}"})
    if not running_as_service or arguments.print_url:
        url = links[0]["url"]
        print(f"\nOpen on your iPhone (same Wi-Fi):\n{url}\n")
        print(f"If that name does not load, use: {links[1]['url']}")
        if tailscale_ips:
            print(f"From anywhere with Tailscale: {links[2]['url']}")
        print()
        print_qr(url)
    if arguments.reset_token:
        print("New access code made. Old links stop working once the service restarts.")
        return
    if arguments.print_url:
        return

    app_startup_tasks = []
    if running_as_service:
        app_startup_tasks.append(restart_when_tailscale_changes(tailscale_ips))
    if arguments.dry_run:
        controller = DryRunInput()
        deck = DryRunDeck()
    else:
        from mac_input import MacInput, accessibility_granted

        if not accessibility_granted() and os.environ.get("MAC_REMOTE_SERVICE"):
            app_startup_tasks.append(restart_when_accessibility_granted(accessibility_granted))
        if not accessibility_granted(prompt=False):
            log.warning(
                "Accessibility access is missing. In System Settings > Privacy & Security > Accessibility, "
                "turn on Mac Remote (or Terminal when you run server.py by hand)."
            )
        controller = MacInput()
        deck = MacDeck(controller.press_shortcut)

    ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_context.load_cert_chain(CERT_FILE, KEY_FILE)
    control = ControlChannel.from_environment()
    control.publish(links=links)
    app = build_app(
        controller, token, deck,
        (lambda width: (None, None)) if arguments.dry_run else None,
        None if arguments.dry_run else SCREEN_STREAM_HELPER,
        AlwaysAllowed() if arguments.dry_run else None,
        control,
        DryRunLaser() if arguments.dry_run else None,
    )
    app.on_startup.append(control.start)
    app.on_startup.extend(app_startup_tasks)
    if not arguments.dry_run:
        stop_stale_server()
    web.run_app(
        app,
        host=listen_addresses(),
        port=arguments.port,
        ssl_context=ssl_context,
        access_log=None,
        print=None,
    )


if __name__ == "__main__":
    main()
