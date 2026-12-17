"""Comprobación de despliegue Google sin imprimir credenciales ni modificar datos."""

import argparse
from ipaddress import ip_address
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, text


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", action="store_true", help="Contar cuentas demo y administradores en la base configurada")
    parser.add_argument("--local", action="store_true", help="Comprobar la prueba OAuth en localhost en vez del despliegue HTTPS")
    args = parser.parse_args()

    environment = os.getenv("APP_ENV", "development")
    origin = os.getenv("APP_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
    try:
        parsed = urlsplit(origin)
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        try:
            ip_address(parsed.hostname or "")
            raw_ip = True
        except ValueError:
            raw_ip = False
        port = parsed.port
        public_domain = bool(parsed.hostname) and "." in parsed.hostname and not raw_ip
        valid_origin = (
            ((parsed.scheme == "http" and loopback) if args.local else (parsed.scheme == "https" and public_domain))
            and (port is None or port > 0)
            and parsed.username is None
            and parsed.password is None
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        valid_origin = False
    client_id = bool(os.getenv("GOOGLE_CLIENT_ID", "").strip())
    client_secret = bool(os.getenv("GOOGLE_CLIENT_SECRET", "").strip())
    exceptions = [entry.strip() for entry in os.getenv("GOOGLE_EXCEPTION_EMAILS", "").split(",") if entry.strip()]

    expected_environment = "development" if args.local else "production"
    print(f"APP_ENV esperado: {'sí' if environment == expected_environment else 'no'}")
    print(f"APP_ORIGIN {'local' if args.local else 'HTTPS con dominio'}: {'sí' if valid_origin else 'pendiente'}")
    print(f"GOOGLE_CLIENT_ID presente: {'sí' if client_id else 'no'}")
    print(f"GOOGLE_CLIENT_SECRET presente: {'sí' if client_secret else 'no'}")
    print(f"Excepciones configuradas: {len(exceptions)}")
    ready = environment == expected_environment and valid_origin and client_id and client_secret

    if args.database:
        database_url = os.getenv("DATABASE_URL", "")
        if not database_url.startswith("postgresql"):
            print("Base PostgreSQL configurada: no")
            ready = False
        else:
            engine = None
            try:
                engine = create_engine(
                    database_url,
                    hide_parameters=True,
                    pool_pre_ping=True,
                    connect_args={"connect_timeout": 5},
                )
                with engine.connect() as connection:
                    demo = connection.scalar(text("SELECT count(*) FROM users WHERE email LIKE '%@demo.uto.local'"))
                    admin_filter = "" if args.local else " AND email LIKE '%@utdeoriental.edu.mx'"
                    admins = connection.scalar(text("SELECT count(*) FROM users WHERE role = 'administrador' AND access_status = 'approved'" + admin_filter))
                print(f"Cuentas ficticias en esta base: {demo}")
                print(f"Administradores {'aprobados' if args.local else 'institucionales aprobados'}: {admins}")
                ready = ready and (args.local or demo == 0) and admins > 0
            except Exception as exc:
                print(f"Consulta de base: falló ({type(exc).__name__}); verifica conexión y migraciones")
                ready = False
            finally:
                if engine is not None:
                    engine.dispose()

    print(f"Configuración lista para {'prueba local' if args.local else 'prueba externa'}: {'sí' if ready else 'no'}")
    print("Pendiente de verificar fuera de este comando: cliente OAuth y acceso real en Google" + ("." if args.local else ", certificado y proxy."))
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
