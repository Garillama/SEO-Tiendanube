"""Manage only this project's private PostgreSQL development cluster."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "var" / "postgres"
DATA = STATE / "data"
SOCKET = STATE / "socket"
METADATA = STATE / "local.json"
DATABASE = "seo_tiendanube"
TEST_DATABASE = "test_seo_tiendanube"
APP_USER = "seo_tiendanube_app"
ADMIN_USER = "seo_tiendanube_admin"


def binary(name):
    # Use the same installation for initdb, server and backup tools.
    directory = os.environ.get("POSTGRES_BIN_DIR")
    if not directory:
        pg_config = shutil.which("pg_config")
        if not pg_config:
            raise SystemExit("Faltan binarios PostgreSQL. Configura POSTGRES_BIN_DIR.")
        directory = subprocess.check_output([pg_config, "--bindir"], text=True).strip()
    result = Path(directory) / name
    if not result.is_file():
        raise SystemExit(f"No se encontró el binario PostgreSQL {name}.")
    return str(result)


def private_write(path, content):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as output:
        output.write(content)


def state():
    if not METADATA.is_file():
        raise SystemExit("Primero ejecuta postgres_local.py init.")
    config = json.loads(METADATA.read_text())
    if config["project_root"] != str(ROOT):
        raise SystemExit("Los datos pertenecen a otra carpeta. No se modifican.")
    return config


def running():
    if not (DATA / "PG_VERSION").exists():
        return False
    return subprocess.run(
        [binary("pg_ctl"), "-D", str(DATA), "status"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def start():
    config = state()
    if running():
        print("PostgreSQL privado ya está activo.")
        return
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", config["port"]))
        except OSError:
            raise SystemExit("El puerto del proyecto está ocupado; no se toca esa instancia.") from None
    subprocess.run(
        [binary("pg_ctl"), "-D", str(DATA), "-l", str(STATE / "server.log"),
         "-w", "-t", "20", "start"], check=True, timeout=30,
    )


def stop():
    state()
    if not running():
        print("PostgreSQL privado ya está detenido.")
        return
    subprocess.run(
        [binary("pg_ctl"), "-D", str(DATA), "-m", "fast", "-w", "-t", "20", "stop"],
        check=True, timeout=30,
    )


def connect(config, database="postgres", admin=False):
    return psycopg.connect(
        host="127.0.0.1", port=config["port"], dbname=database,
        user=ADMIN_USER if admin else APP_USER,
        password=config["admin_password"] if admin else config["app_password"],
        connect_timeout=5, autocommit=True,
    )


def provision(config):
    with connect(config, admin=True) as connection:
        existing = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_USER,)
        ).fetchone()
        if not existing:
            connection.execute(sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(APP_USER), sql.Literal(config["app_password"])))
        for name in (DATABASE, TEST_DATABASE):
            existing = connection.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
            ).fetchone()
            if not existing:
                connection.execute(sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(
                    sql.Identifier(name), sql.Identifier(APP_USER),
                ))
                connection.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    # Verify stored credentials without rotating or overriding existing roles.
    with connect(config, DATABASE) as connection:
        role = connection.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        if any(role):
            raise SystemExit("El usuario de aplicación tiene privilegios inesperados.")


def configure_environment(config):
    path = ROOT / ".env"
    original = path.read_text()
    current = dict(line.split("=", 1) for line in original.splitlines() if "=" in line and not line.startswith("#"))
    if current.get("DB_ENGINE", "sqlite") == "postgresql":
        expected = {"POSTGRES_HOST": "127.0.0.1", "POSTGRES_PORT": str(config["port"]),
                    "POSTGRES_DB": DATABASE, "POSTGRES_USER": APP_USER}
        if any(current.get(key) != value for key, value in expected.items()):
            raise SystemExit(".env apunta a otra conexión PostgreSQL; no se reemplaza.")
    elif current.get("DB_ENGINE", "sqlite") != "sqlite":
        raise SystemExit("La configuración de base actual no se reemplaza automáticamente.")
    backup = STATE / "env.before-postgres"
    if not backup.exists():
        private_write(backup, original)
    values = {"DB_ENGINE": "postgresql", "POSTGRES_DB": DATABASE, "POSTGRES_USER": APP_USER,
              "POSTGRES_PASSWORD": config["app_password"], "POSTGRES_HOST": "127.0.0.1",
              "POSTGRES_PORT": str(config["port"]), "POSTGRES_TEST_DB": TEST_DATABASE}
    lines = [line for line in original.splitlines() if line.split("=", 1)[0] not in values]
    content = "\n".join(lines + [f"{key}={value}" for key, value in values.items()]) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, prefix=".env.", delete=False) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def initialize(port):
    if not (ROOT / ".env").is_file():
        raise SystemExit("Prepara .env con scripts/setup.sh antes de crear PostgreSQL.")
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    SOCKET.mkdir(exist_ok=True, mode=0o700)
    if METADATA.exists():
        config = state()
        if config["port"] != port:
            raise SystemExit("La instancia existente usa otro puerto; no se reconfigura.")
    else:
        if DATA.exists() and any(DATA.iterdir()):
            raise SystemExit("Ya hay datos PostgreSQL sin identificación del proyecto. No se modifican.")
        config = {"project_root": str(ROOT), "port": port,
                  "admin_password": secrets.token_urlsafe(48), "app_password": secrets.token_urlsafe(48)}
        private_write(METADATA, json.dumps(config))
    if not (DATA / "PG_VERSION").exists():
        password_file = STATE / "init-password"
        private_write(password_file, config["admin_password"] + "\n")
        try:
            with (STATE / "init.log").open("a") as output:
                subprocess.run(
                    [binary("initdb"), "-D", str(DATA), "-U", ADMIN_USER,
                     "--pwfile", str(password_file), "--auth-host=scram-sha-256",
                     "--auth-local=scram-sha-256", "--encoding=UTF8", "--locale=C.UTF-8",
                     "--data-checksums"], stdout=output, stderr=subprocess.STDOUT,
                    check=True, timeout=60,
                )
        finally:
            password_file.unlink(missing_ok=True)
        socket_path = str(SOCKET).replace("'", "''")
        with (DATA / "postgresql.conf").open("a") as output:
            output.write(
                f"\n# SEO-Tiendanube: desarrollo privado\nport = {port}\n"
                "listen_addresses = '127.0.0.1'\n"
                f"unix_socket_directories = '{socket_path}'\n"
                "shared_buffers = '32MB'\nmax_connections = 15\nwork_mem = '2MB'\n"
                "maintenance_work_mem = '16MB'\npassword_encryption = 'scram-sha-256'\n"
                "log_statement = 'none'\nlog_min_error_statement = 'panic'\n"
            )
    start()
    provision(config)
    configure_environment(config)
    print("Base, usuario y base de pruebas preparados; .env actualizado sin mostrar credenciales.")


def backup():
    config = state()
    directory = ROOT / "var" / "backups"
    directory.mkdir(exist_ok=True, mode=0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"seo-tiendanube-{stamp}.dump"
    environment = os.environ.copy()
    environment["PGPASSWORD"] = config["app_password"]
    with path.open("xb") as output:
        os.chmod(path, 0o600)
        try:
            subprocess.run([binary("pg_dump"), "--host", "127.0.0.1", "--port", str(config["port"]),
                            "--username", APP_USER, "--dbname", DATABASE, "--format=custom",
                            "--no-owner", "--no-acl", "--no-password"],
                           env=environment, stdout=output, check=True, timeout=60)
        except Exception:
            path.unlink(missing_ok=True)
            raise
    print(f"Copia privada guardada en var/backups/{path.name}")
    return path



def verify_backup():
    config = state()
    archive = backup()
    restore_name = "restore_seo_tiendanube_" + secrets.token_hex(4)
    environment = os.environ.copy()
    environment["PGPASSWORD"] = config["app_password"]
    with connect(config, admin=True) as administrator:
        administrator.execute(sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(
            sql.Identifier(restore_name), sql.Identifier(APP_USER),
        ))
        try:
            administrator.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(restore_name)))
            subprocess.run(
                [binary("pg_restore"), "--host", "127.0.0.1", "--port", str(config["port"]),
                 "--username", APP_USER, "--dbname", restore_name, "--no-password",
                 "--single-transaction", "--exit-on-error", "--no-owner", "--no-acl", str(archive)],
                env=environment, check=True, timeout=60,
            )
            with connect(config, DATABASE) as original, connect(config, restore_name) as restored:
                table_query = "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
                tables = original.execute(table_query).fetchall()
                if tables != restored.execute(table_query).fetchall():
                    raise SystemExit("La lista de tablas restauradas no coincide.")
                migrations = "SELECT app, name FROM django_migrations ORDER BY app, name"
                if original.execute(migrations).fetchall() != restored.execute(migrations).fetchall():
                    raise SystemExit("El historial de migraciones restaurado no coincide.")
                permissions = "SELECT content_type_id, codename, name FROM auth_permission ORDER BY content_type_id, codename"
                if original.execute(permissions).fetchall() != restored.execute(permissions).fetchall():
                    raise SystemExit("Los permisos nativos restaurados no coinciden.")
                migration_count = restored.execute("SELECT count(*) FROM django_migrations").fetchone()[0]
            print(f"Restauración en base temporal verificada: {len(tables)} tablas y {migration_count} migraciones.")
        finally:
            # Only the newly created random database can be dropped here.
            administrator.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(restore_name)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "start", "stop", "status", "backup", "verify-backup"])
    parser.add_argument("--port", type=int, default=5433)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1024 y 65535.")
    try:
        if args.action == "init":
            initialize(args.port)
        elif args.action == "start":
            start()
        elif args.action == "stop":
            stop()
        elif args.action == "backup":
            backup()
        elif args.action == "verify-backup":
            verify_backup()
        else:
            state()
            print("activo" if running() else "detenido")
    except psycopg.Error as error:
        raise SystemExit(f"Operación PostgreSQL rechazada (SQLSTATE {error.sqlstate or 'conexion'}). No se vuelcan consultas ni credenciales.") from None


if __name__ == "__main__":
    main()
