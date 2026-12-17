"""Certbot DNS-01 hook for the SIACA DuckDNS hostname.

Install a root-owned copy outside this writable checkout before using it as a
Certbot hook. No token or challenge value is printed.
"""

import getpass
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen


DOMAIN = "siacautoriental.duckdns.org"
SUBDOMAIN = "siacautoriental"
TOKEN_DIR = Path("/etc/siaca")
TOKEN_FILE = TOKEN_DIR / "duckdns-token"
CHALLENGE_HOST = f"_acme-challenge.{DOMAIN}"
DNS_SERVERS = ("ns1.duckdns.org", "ns6.duckdns.org")


def fail(message):
    print(message, file=sys.stderr)
    return 1


def require_root():
    if os.geteuid() != 0:
        raise RuntimeError("Ejecuta el hook como root mediante Certbot.")


def setup():
    require_root()
    token = getpass.getpass("Token de DuckDNS (se oculta): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{20,128}", token):
        raise RuntimeError("El token de DuckDNS no tiene el formato esperado.")
    TOKEN_DIR.mkdir(mode=0o700, exist_ok=True)
    if TOKEN_DIR.is_symlink():
        raise RuntimeError("El directorio de credenciales no puede ser un enlace.")
    if TOKEN_DIR.stat().st_uid != 0:
        raise RuntimeError("El directorio de credenciales debe pertenecer a root.")
    TOKEN_DIR.chmod(0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
    fd = os.open(TOKEN_FILE, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(token + "\n")
    finally:
        token = ""
    print("Token guardado con permisos 600.")


def read_token():
    require_root()
    if TOKEN_FILE.is_symlink():
        raise RuntimeError("El archivo de credenciales no puede ser un enlace.")
    info = TOKEN_FILE.stat()
    if info.st_uid != 0 or info.st_mode & 0o077:
        raise RuntimeError("El token debe pertenecer a root y tener permisos 600.")
    token = TOKEN_FILE.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{20,128}", token):
        raise RuntimeError("El token guardado no tiene el formato esperado.")
    return token


def update_duckdns(token, value=None):
    params = {"domains": SUBDOMAIN, "token": token}
    if value is not None:
        params["txt"] = value
    url = "https://www.duckdns.org/update?" + urlencode(params)
    try:
        with urlopen(url, timeout=15) as response:
            result = response.read(64).decode("ascii", errors="replace").strip()
    except Exception:
        raise RuntimeError("No se pudo contactar a DuckDNS.") from None
    if result != "OK":
        raise RuntimeError("DuckDNS rechazó la actualización.")


def challenge_value():
    identifier = os.environ.get("CERTBOT_IDENTIFIER") or os.environ.get("CERTBOT_DOMAIN")
    if identifier != DOMAIN:
        raise RuntimeError("Certbot solicitó un dominio diferente al de SIACA.")
    value = os.environ.get("CERTBOT_VALIDATION", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,256}", value):
        raise RuntimeError("Certbot no proporcionó una validación DNS válida.")
    return value


def dns_has_value(server, expected):
    try:
        query = subprocess.run(
            ["dig", "+short", "+time=2", "+tries=1", "TXT", CHALLENGE_HOST, f"@{server}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return query.returncode == 0 and any(
        line.strip().strip('"') == expected for line in query.stdout.splitlines()
    )


def auth():
    value = challenge_value()
    update_duckdns(read_token(), value)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if all(dns_has_value(server, value) for server in DNS_SERVERS):
            print("Validación DNS publicada.")
            return
        time.sleep(5)
    raise RuntimeError("La validación TXT no apareció en DNS a tiempo.")


def cleanup():
    challenge_value()
    # After clear=true, some resolvers temporarily returned no A record.
    # Refresh IPv4 from this server's egress address instead.
    update_duckdns(read_token())
    print("IP pública actualizada en DuckDNS.")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"setup", "auth", "cleanup"}:
        return fail("Uso: certbot_duckdns.py setup|auth|cleanup")
    try:
        {"setup": setup, "auth": auth, "cleanup": cleanup}[sys.argv[1]]()
    except (OSError, RuntimeError, UnicodeError) as error:
        return fail(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
