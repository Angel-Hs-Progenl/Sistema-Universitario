"""Crear una demostración vacía y reversible. No elimina bases ni registros."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4
from dotenv import dotenv_values, set_key
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import database

PRIVATE = ROOT / "data/demo"
CHANGED_KEYS = ("DATABASE_URL", "DATA_DIR", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
                "SMTP_HOST", "SMTP_PASSWORD", "AI_ALLOW_EXTERNAL_EVALUATIONS")


def table_fingerprints(url):
    engine = create_engine(url, hide_parameters=True)
    result = {}
    try:
        with engine.connect() as connection:
            for table in sorted(inspect(connection).get_table_names(schema="public")):
                quoted = engine.dialect.identifier_preparer.quote(table)
                digest = hashlib.sha256()
                count = 0
                for value in connection.scalars(text(
                    f"SELECT md5(row_to_json(t)::text) FROM public.{quoted} t ORDER BY 1"
                )):
                    digest.update(value.encode())
                    count += 1
                result[table] = {"count": count, "sha256": digest.hexdigest()}
        return result
    finally:
        engine.dispose()


def file_fingerprint(folder):
    digest = hashlib.sha256()
    count = 0
    if folder.exists():
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(folder).as_posix().encode())
                with path.open("rb") as stream:
                    digest.update(hashlib.file_digest(stream, "sha256").digest())
                count += 1
    return {"files": count, "sha256": digest.hexdigest()}


def restore_copy(url, dump):
    binary = shutil.which("pg_restore")
    if not binary:
        candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "PostgreSQL/16/bin/pg_restore.exe"
        binary = str(candidate) if candidate.is_file() else None
    if binary:
        result = subprocess.run([
            binary, "-h", url.host, "-p", str(url.port or 5432), "-U", url.username or "uto",
            "-d", url.database, "--exit-on-error", str(dump),
        ], env=dict(os.environ, PGPASSWORD=url.password or ""), capture_output=True)
    elif shutil.which("docker") and (url.port or 5432) == int(os.getenv("POSTGRES_PORT", "5433")):
        with dump.open("rb") as stream:
            result = subprocess.run([
                "docker", "compose", "exec", "-T", "db", "pg_restore", "-U", url.username or "uto",
                "-d", url.database, "--exit-on-error",
            ], stdin=stream, capture_output=True, cwd=ROOT)
    else:
        raise RuntimeError("Instala pg_dump/pg_restore de PostgreSQL o utiliza el servicio db de Docker Compose.")
    if result.returncode:
        raise RuntimeError("La restauración de prueba falló. Se conservó la configuración anterior.")


def apply_profile(profile):
    values = dotenv_values(profile)
    temp = ROOT / ".env.demo-switch.tmp"
    shutil.copy2(ROOT / ".env", temp)
    try:
        for key in CHANGED_KEYS:
            # Eliminar una clave ausente equivale a su valor vacío, salvo DATA_DIR.
            set_key(str(temp), key, values.get(key) or ("./data" if key == "DATA_DIR" else ""))
        os.replace(temp, ROOT / ".env")
    finally:
        temp.unlink(missing_ok=True)


def worker(args, env):
    result = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True)
    if result.returncode:
        raise RuntimeError("Falló la preparación de la base nueva. No se cambió la configuración anterior.")


def create(cfg, source):
    PRIVATE.mkdir(parents=True, exist_ok=True)
    # El respaldo incluye adjuntos; el origen no recibe migraciones ni se vacía.
    before = table_fingerprints(source)
    data = Path(cfg.get("DATA_DIR") or "./data").resolve()
    files_before = file_fingerprint(data / "uploads")
    backup = database.backup()
    if files_before != file_fingerprint(backup / "uploads"):
        raise RuntimeError("Los adjuntos cambiaron durante el respaldo. Detén las operaciones y repite.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]
    folder = PRIVATE / stamp
    folder.mkdir(exist_ok=False)
    shutil.copy2(ROOT / ".env", folder / "previous.env")
    copied = source.set(database="siaca_copy_" + stamp)
    fresh = source.set(database="siaca_demo_" + stamp)
    maintenance = create_engine(source.set(database="postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True)
    try:
        with maintenance.connect() as connection:
            for url in (copied, fresh):
                name = maintenance.dialect.identifier_preparer.quote(url.database)
                connection.execute(text(f"CREATE DATABASE {name}"))
    finally:
        maintenance.dispose()
    restore_copy(copied, backup / "database.dump")
    if table_fingerprints(copied) != before:
        raise RuntimeError("El respaldo restaurado no coincide con el origen. No se activó la base nueva.")
    new_data = folder / "files"
    new_data.mkdir()
    env = dict(os.environ, DATABASE_URL=fresh.render_as_string(hide_password=False), DATA_DIR=str(new_data),
               GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", SMTP_HOST="", SMTP_PASSWORD="",
               AI_ALLOW_EXTERNAL_EVALUATIONS="false")
    worker(["-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], env)
    worker(["backend/manage.py", "seed-demo-accounts"], env)
    counts = {key: value["count"] for key, value in table_fingerprints(fresh).items()}
    if {key: value for key, value in counts.items() if value} != {"users": 9, "alembic_version": 1}:
        raise RuntimeError("La base nueva contiene registros inesperados. No se activó.")
    if table_fingerprints(source) != before or file_fingerprint(data / "uploads") != files_before:
        raise RuntimeError("La base anterior cambió durante la preparación. No se activó la nueva.")
    profile = folder / "presentation.env"
    shutil.copy2(ROOT / ".env", profile)
    for key in CHANGED_KEYS:
        set_key(str(profile), key, env[key])
    manifest = {"previous": str(folder / "previous.env"), "presentation": str(profile),
                "backup": str(backup), "restored_copy": copied.database, "database": fresh.database,
                "counts": counts, "original_unchanged": True, "restore_verified": True}
    # Cada preparación conserva su perfil anterior; latest solo selecciona el par más reciente.
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    apply_profile(profile)
    (PRIVATE / "latest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Base nueva activada: nueve cuentas ficticias, sin registros de negocio.")
    print("Respaldo restaurado y verificado. La base anterior y sus archivos se conservan.")
    print("Contraseña ficticia común: Demo-UTO-2026!")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="create", choices=("create", "previous", "presentation"))
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (ROOT / ".env").is_file():
        raise RuntimeError("Configura primero .env desde .env.example.")
    if any(key in os.environ for key in ("DATABASE_URL", "DATA_DIR")):
        raise RuntimeError("Retira DATABASE_URL y DATA_DIR del entorno de la terminal; este comando administra .env.")
    cfg = dotenv_values(ROOT / ".env")
    if os.getenv("APP_ENV", cfg.get("APP_ENV")) != "development":
        raise RuntimeError("Este comando solo admite APP_ENV=development. No se modificó nada.")
    source = make_url(cfg.get("DATABASE_URL") or "")
    if source.drivername != "postgresql+psycopg" or source.host not in ("127.0.0.1", "localhost"):
        raise RuntimeError("Solo se admite PostgreSQL local del proyecto.")
    with socket.socket() as probe:
        probe.settimeout(.5)
        if probe.connect_ex(("127.0.0.1", 8000)) == 0:
            raise RuntimeError("Detén la API antes de cambiar de base: scripts/start-local.ps1 -Stop.")
    # Misma configuración para el respaldo y sus herramientas Docker.
    for key, value in cfg.items():
        if value is not None:
            os.environ.setdefault(key, value)
    if args.action == "create":
        create(cfg, source)
    else:
        state = json.loads((PRIVATE / "latest.json").read_text(encoding="utf-8"))
        profile = Path(state[args.action]).resolve()
        if not profile.is_relative_to(PRIVATE.resolve()):
            raise RuntimeError("El perfil no pertenece al directorio privado de demostración.")
        apply_profile(profile)
        print("Configuración activada: " + args.action + ". No se borraron datos.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print("No se completó la operación. Revisa PostgreSQL, pg_dump/pg_restore, permisos y migraciones. No se borraron bases.", file=sys.stderr)
        raise SystemExit(1)
