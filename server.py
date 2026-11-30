import argparse
import datetime
import ipaddress
import json
import logging
import secrets
import socket
import ssl
from pathlib import Path

from aiohttp import WSMsgType, web

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "state"
CERT_FILE = STATE_DIR / "cert.pem"
KEY_FILE = STATE_DIR / "key.pem"
CERT_HOSTS_FILE = STATE_DIR / "cert_hosts.txt"
TOKEN_FILE = STATE_DIR / "token.txt"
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


def host_names():
    hostname = socket.gethostname()
    names = {hostname, "localhost"}
    if not hostname.endswith(".local"):
        names.add(f"{hostname.split('.')[0]}.local")
    return sorted(names)


def load_token():
    STATE_DIR.mkdir(exist_ok=True)
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    token = secrets.token_urlsafe(16)
    TOKEN_FILE.write_text(token)
    TOKEN_FILE.chmod(0o600)
    return token


def ensure_certificate(lan_ip, dns_names):
    signature = " ".join([lan_ip, *dns_names])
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
    }


def build_app(controller, token):
    handlers = build_dispatch(controller)

    async def index(request):
        return web.FileResponse(INDEX_FILE, headers={"Cache-Control": "no-store"})

    async def certificate(request):
        return web.Response(
            body=CERT_FILE.read_bytes(),
            content_type="application/x-x509-ca-cert",
            headers={"Content-Disposition": 'attachment; filename="mac-remote.crt"'},
        )

    async def websocket(request):
        if not secrets.compare_digest(request.query.get("token", ""), token):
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
                handlers[message["type"]](message)
            except Exception:
                log.exception("Could not handle %s", frame.data)
        log.info("Remote disconnected")
        return connection

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/remote.crt", certificate)
    app.router.add_get("/ws", websocket)
    return app


def print_qr(url):
    try:
        import qrcode
    except ImportError:
        return
    code = qrcode.QRCode(border=1)
    code.add_data(url)
    code.print_ascii(invert=True)


def main():
    parser = argparse.ArgumentParser(description="iPhone air-mouse remote for macOS")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--dry-run", action="store_true", help="log input instead of controlling the Mac")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if arguments.dry_run:
        controller = DryRunInput()
    else:
        from mac_input import MacInput, accessibility_granted

        if not accessibility_granted():
            log.warning(
                "Accessibility access is missing. Enable your terminal app in "
                "System Settings > Privacy & Security > Accessibility, then restart this script."
            )
        controller = MacInput()

    lan_ip = detect_lan_ip()
    token = load_token()
    ensure_certificate(lan_ip, host_names())
    ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_context.load_cert_chain(CERT_FILE, KEY_FILE)

    url = f"https://{lan_ip}:{arguments.port}/?token={token}"
    print(f"\nOpen on your iPhone (same Wi-Fi):\n{url}\n")
    print_qr(url)
    web.run_app(
        build_app(controller, token),
        host="0.0.0.0",
        port=arguments.port,
        ssl_context=ssl_context,
        access_log=None,
        print=None,
    )


if __name__ == "__main__":
    main()
