import datetime
import ipaddress
import json
import logging
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

CERTIFICATE_SCHEME = "local-ca-v2"
LEAF_VALID_DAYS = 800
RENEW_BEFORE_DAYS = 30
PRIVATE_NETWORKS = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "fc00::/7", "fe80::/10", "::1/128"]
PERMITTED_DOMAINS = ["local", "localhost", "ts.net"]
TAILSCALE_COMMANDS = [
    "tailscale",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
    "/opt/homebrew/bin/tailscale",
    "/usr/local/bin/tailscale",
]
TAILSCALE_NETWORK = ipaddress.ip_network("100.64.0.0/10")
INTERFACE_ADDRESS = re.compile(r"^\s*inet (\d+\.\d+\.\d+\.\d+)", re.MULTILINE)
FAILED_ATTEMPT_LIMIT = 20
FAILED_ATTEMPT_WINDOW_SECONDS = 600
MAX_TEXT_CHARACTERS = 1000
MAX_QUERY_CHARACTERS = 200
MAX_URL_CHARACTERS = 2048

log = logging.getLogger("remote")


def tailscale_identity():
    for command in TAILSCALE_COMMANDS:
        executable = shutil.which(command) or (command if Path(command).exists() else None)
        if not executable:
            continue
        try:
            output = subprocess.run([executable, "status", "--json"], capture_output=True, text=True, timeout=3).stdout
            own_device = json.loads(output).get("Self") or {}
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
        dns_name = (own_device.get("DNSName") or "").rstrip(".")
        names = [dns_name, dns_name.split(".")[0]] if dns_name else []
        addresses = [address for address in own_device.get("TailscaleIPs") or [] if ":" not in address]
        if addresses:
            return [name for name in names if name], addresses
    return [], tailscale_interface_addresses()


def tailscale_interface_addresses():
    try:
        output = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = [address for address in INTERFACE_ADDRESS.findall(output) if ipaddress.ip_address(address) in TAILSCALE_NETWORK]
    return sorted(set(found))


def write_private(path, data):
    path.write_bytes(data)
    path.chmod(0o600)


def certificate_needs_renewal(certificate_file):
    from cryptography import x509

    try:
        certificate = x509.load_pem_x509_certificate(certificate_file.read_bytes())
    except (OSError, ValueError):
        return True
    expires = certificate.not_valid_after_utc if hasattr(certificate, "not_valid_after_utc") else certificate.not_valid_after.replace(tzinfo=datetime.timezone.utc)
    return expires - datetime.datetime.now(datetime.timezone.utc) < datetime.timedelta(days=RENEW_BEFORE_DAYS)


def is_ip_address(host):
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def ensure_certificate(state_dir, lan_ip, dns_names, extra_ips=()):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    authority_file = state_dir / "ca.pem"
    certificate_file = state_dir / "cert.pem"
    key_file = state_dir / "key.pem"
    signature_file = state_dir / "cert_hosts.txt"
    if all(path.exists() for path in (authority_file, certificate_file, key_file, signature_file)):
        stored_scheme, _, stored_hosts = signature_file.read_text().partition(" ")
        covered_hosts = set(stored_hosts.split())
        if stored_scheme == CERTIFICATE_SCHEME and not certificate_needs_renewal(certificate_file):
            if set(dns_names) | set(extra_ips) <= covered_hosts:
                return False
            dns_names = sorted(set(dns_names) | {host for host in covered_hosts if not is_ip_address(host)})
            extra_ips = sorted(set(extra_ips) | {host for host in covered_hosts if is_ip_address(host)})
    signature = " ".join([CERTIFICATE_SCHEME, *sorted(set(dns_names)), *sorted(set(extra_ips))])

    now = datetime.datetime.now(datetime.timezone.utc)
    valid_until = now + datetime.timedelta(days=LEAF_VALID_DAYS)
    short_names = sorted({name for name in dns_names if "." not in name and name != "localhost"})
    permitted = [x509.DNSName(domain) for domain in PERMITTED_DOMAINS + short_names]
    networks = [ipaddress.ip_network(network) for network in PRIVATE_NETWORKS]
    addresses = sorted({ipaddress.ip_address(address) for address in [lan_ip, *extra_ips]}, key=str)
    networks += [ipaddress.ip_network(address) for address in addresses if not any(address in network for network in networks)]
    permitted += [x509.IPAddress(network) for network in networks]

    authority_key = ec.generate_private_key(ec.SECP256R1())
    authority_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Mac Remote local authority {secrets.token_hex(4)}")])
    authority = (
        x509.CertificateBuilder()
        .subject_name(authority_name)
        .issuer_name(authority_name)
        .public_key(authority_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(valid_until + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(authority_key.public_key()), critical=False)
        .sign(authority_key, hashes.SHA256())
    )

    leaf_key = ec.generate_private_key(ec.SECP256R1())
    alternative_names = [x509.DNSName(name) for name in sorted(set(dns_names))]
    alternative_names += [x509.IPAddress(address) for address in addresses]
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Mac Remote")]))
        .issuer_name(authority_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(valid_until)
        .add_extension(x509.SubjectAlternativeName(alternative_names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(authority_key.public_key()), critical=False)
        .sign(authority_key, hashes.SHA256())
    )
    del authority_key

    authority_pem = authority.public_bytes(serialization.Encoding.PEM)
    write_private(key_file, leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    certificate_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM) + authority_pem)
    authority_file.write_bytes(authority_pem)
    signature_file.write_text(signature)
    log.info("Generated new certificate (authority key discarded) for %s", ", ".join(list(dns_names) + [str(address) for address in addresses]))
    return True


class FailedAttempts:
    def __init__(self):
        self.attempts = {}

    def blocked(self, address):
        recent = [moment for moment in self.attempts.get(address, []) if time.monotonic() - moment < FAILED_ATTEMPT_WINDOW_SECONDS]
        if recent:
            self.attempts[address] = recent
        else:
            self.attempts.pop(address, None)
        return len(recent) >= FAILED_ATTEMPT_LIMIT

    def record(self, address):
        self.attempts.setdefault(address, []).append(time.monotonic())
        if len(self.attempts[address]) in (1, FAILED_ATTEMPT_LIMIT):
            log.warning("Wrong access code from %s (%d in the last 10 minutes)", address, len(self.attempts[address]))


def same_origin(request):
    origin = request.headers.get("Origin")
    if not origin:
        return True
    return origin == f"https://{request.host}"


SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' https: data: blob:; media-src 'self' blob:; connect-src 'self' wss:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
