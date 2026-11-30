import argparse
import asyncio
import datetime
import ipaddress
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

from away import KeepAwake, ScreenPreview
from deck import DryRunDeck, MacDeck
from now_playing import NowPlayingWatcher, image_content_type

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "state"
CERT_FILE = STATE_DIR / "cert.pem"
KEY_FILE = STATE_DIR / "key.pem"
CERT_HOSTS_FILE = STATE_DIR / "cert_hosts.txt"
TOKEN_FILE = STATE_DIR / "token.txt"
ARTWORK_FILE = STATE_DIR / "artwork"
INDEX_FILE = BASE_DIR / "static" / "index.html"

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


def load_token():
    STATE_DIR.mkdir(exist_ok=True)
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    token = secrets.token_urlsafe(16)
    TOKEN_FILE.write_text(token)
    TOKEN_FILE.chmod(0o600)
    return token


def ensure_certificate(lan_ip, dns_names):
    signature = " ".join(dns_names)
    if CERT_FILE.exists() and KEY_FILE.exists() and CERT_HOSTS_FILE.exists():
        if CERT_HOSTS_FILE.read_text() == signature:
            return

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    private_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Mac Remote {lan_ip}")])
    now = datetime.datetime.now(datetime.timezone.utc)
    alternative_names = [x509.IPAddress(ipaddress.ip_address(lan_ip))] + [x509.DNSName(name) for name in dns_names]
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=800))
        .add_extension(x509.SubjectAlternativeName(alternative_names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()), critical=False)
        .sign(private_key, hashes.SHA256())
    )
    KEY_FILE.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    KEY_FILE.chmod(0o600)
    CERT_FILE.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    CERT_HOSTS_FILE.write_text(signature)
    log.info("Generated new certificate for %s", signature)


def build_dispatch(controller):
    return {
        "move": lambda message: controller.move(float(message["dx"]), float(message["dy"])),
        "scroll": lambda message: controller.scroll(float(message["dx"]), float(message["dy"])),
        "click": lambda message: controller.click(message.get("button", "left"), int(message.get("clickState", 1))),
        "button": lambda message: controller.set_button(message.get("button", "left"), bool(message["pressed"])),
        "key": lambda message: controller.press_key(message["name"]),
        "media": lambda message: controller.press_media_key(message["name"]),
        "text": lambda message: controller.type_text(str(message["value"])),
        "center": lambda message: controller.center(),
        "shortcut": lambda message: controller.press_shortcut(message["name"]),
    }


async def broadcast_now_playing(connections, info):
    for connection in list(connections):
        try:
            await connection.send_json({"type": "nowPlaying", "info": info})
        except Exception:
            connections.discard(connection)


async def broadcast_preview(connections, version):
    for connection in list(connections):
        try:
            await connection.send_json({"type": "preview", "version": version})
        except Exception:
            connections.discard(connection)


def build_app(controller, token, deck):
    handlers = build_dispatch(controller)
    watcher = NowPlayingWatcher(ARTWORK_FILE, broadcast_now_playing)
    keep_awake = KeepAwake()
    preview = ScreenPreview(broadcast_preview)
    background_tasks = set()

    def authorized(request):
        return secrets.compare_digest(request.query.get("token", ""), token)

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

    async def app_icon(request):
        if not authorized(request):
            raise web.HTTPNotFound()
        icon = await deck.app_icon(request.query.get("name", ""))
        if icon is None:
            raise web.HTTPNotFound()
        return web.Response(body=icon, content_type="image/png", headers={"Cache-Control": "max-age=86400"})

    async def preview_image(request):
        if not authorized(request) or preview.frame is None:
            raise web.HTTPNotFound()
        return web.Response(body=preview.frame, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def handle_away_message(connection, message):
        kind = message["type"]
        if kind == "ping":
            await connection.send_json({"type": "pong", "sent": message.get("sent")})
        elif kind == "keepAwake":
            await keep_awake.set_requested(connection, bool(message.get("enabled")))
        elif kind == "preview":
            if message.get("enabled"):
                preview.subscribe(connection)
                if preview.frame is not None:
                    await connection.send_json({"type": "preview", "version": preview.version})
            else:
                preview.unsubscribe(connection)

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
            await deck.open_url(str(message.get("url", "")))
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
            results = await deck.find(str(message.get("query", "")))
            await connection.send_json({"type": "findResults", "id": message.get("id"), "results": results})
        elif action == "reveal":
            await deck.reveal(str(message.get("path", "")))

    async def index(request):
        return web.FileResponse(INDEX_FILE, headers={"Cache-Control": "no-store"})

    async def certificate(request):
        return web.Response(
            body=CERT_FILE.read_bytes(),
            content_type="application/x-x509-ca-cert",
            headers={"Content-Disposition": 'attachment; filename="mac-remote.crt"'},
        )

    async def websocket(request):
        if not authorized(request):
            raise web.HTTPForbidden()
        connection = web.WebSocketResponse(heartbeat=10)
        await connection.prepare(request)
        log.info("Remote connected from %s", request.remote)
        screen_width, screen_height = controller.screen_size()
        await connection.send_json({"type": "screen", "width": screen_width, "height": screen_height})
        async for frame in connection:
            if frame.type != WSMsgType.TEXT:
                continue
            try:
                message = json.loads(frame.data)
                if message["type"] == "deck":
                    background_tasks.add(asyncio.create_task(handle_deck(connection, message)))
                    background_tasks.difference_update({task for task in background_tasks if task.done()})
                elif message["type"] in ("seek", "seekTo"):
                    background_tasks.add(asyncio.create_task(handle_now_playing_message(connection, message)))
                    background_tasks.difference_update({task for task in background_tasks if task.done()})
                elif message["type"] == "nowPlaying":
                    await handle_now_playing_message(connection, message)
                elif message["type"] in ("ping", "keepAwake", "preview"):
                    await handle_away_message(connection, message)
                else:
                    handlers[message["type"]](message)
            except Exception:
                log.exception("Could not handle %s", frame.data)
        watcher.unsubscribe(connection)
        preview.unsubscribe(connection)
        await keep_awake.release(connection)
        log.info("Remote disconnected")
        return connection

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/remote.crt", certificate)
    app.router.add_get("/ws", websocket)
    app.router.add_get("/artwork/{name}", artwork)
    app.router.add_get("/preview.jpg", preview_image)
    app.router.add_get("/app-icon", app_icon)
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


def restart_when_accessibility_granted(accessibility_granted):
    async def start_watching(app):
        async def watch():
            while not accessibility_granted(prompt=False):
                await asyncio.sleep(3)
            log.info("Accessibility access granted, restarting to apply it")
            os._exit(0)

        app["accessibility_watch"] = asyncio.create_task(watch())

    return start_watching


def main():
    parser = argparse.ArgumentParser(description="iPhone air-mouse remote for macOS")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--dry-run", action="store_true", help="log input instead of controlling the Mac")
    parser.add_argument("--print-url", action="store_true", help="print the iPhone link and QR code, then exit")
    parser.add_argument("--check-now-playing", action="store_true", help="print what is detected as playing, then exit")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if arguments.check_now_playing:
        watcher = NowPlayingWatcher(ARTWORK_FILE, None)
        print(json.dumps(asyncio.run(watcher.snapshot()), indent=2, ensure_ascii=False))
        return

    lan_ip = detect_lan_ip()
    token = load_token()
    ensure_certificate(lan_ip, host_names())
    url = f"https://{bonjour_name()}:{arguments.port}/?token={token}"
    print(f"\nOpen on your iPhone (same Wi-Fi):\n{url}\n")
    print(f"If that name does not load, use: https://{lan_ip}:{arguments.port}/?token={token}\n")
    print_qr(url)
    if arguments.print_url:
        return

    app_startup_tasks = []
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
                "turn on Terminal (when run by hand) or python3 (when run as a login service)."
            )
        controller = MacInput()
        deck = MacDeck(controller.press_shortcut)

    ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_context.load_cert_chain(CERT_FILE, KEY_FILE)
    app = build_app(controller, token, deck)
    app.on_startup.extend(app_startup_tasks)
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
