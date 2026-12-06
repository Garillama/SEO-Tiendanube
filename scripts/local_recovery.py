"""Private local recovery bundles. Restore verification never overwrites a database."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import subprocess
import time

from cryptography.fernet import Fernet, InvalidToken
import psycopg
from psycopg import sql

try:
    from scripts import postgres_local as pg
except ModuleNotFoundError:
    import postgres_local as pg


class RecoveryError(Exception):
    pass


def file_hash(path):
    checksum = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(65536), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def private_file(path, data):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as output:
        output.write(data)


def environment_values(path):
    result = {}
    for line in path.read_text().splitlines():
        key, separator, value = line.partition('=')
        if separator and not key.strip().startswith('#'):
            parts = shlex.split(value, comments=True)
            if len(parts) > 1:
                raise RecoveryError('Configuración privada no reconocida; no se modifica.')
            result[key.strip()] = parts[0] if parts else ''
    return result


def snapshot_inventory(connection):
    """Hash full rows with bounded client memory; sorting is done by PostgreSQL."""
    connection.execute("SET LOCAL TIME ZONE 'UTC'")
    tables = [row[0] for row in connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()]
    result = {}
    for name in tables:
        checksum, count = hashlib.sha256(), 0
        # A named cursor streams even large HTML/PDF records instead of fetching the table.
        with connection.cursor(name='recovery_' + secrets.token_hex(6)) as cursor:
            cursor.execute(sql.SQL('SELECT row_to_json(t)::text FROM {} t ORDER BY row_to_json(t)::text COLLATE "C"').format(
                sql.Identifier('public', name)))
            for row in cursor:
                encoded = row[0].encode()
                checksum.update(len(encoded).to_bytes(8, 'big'))
                checksum.update(encoded)
                count += 1
        result[name] = {'rows': count, 'sha256': checksum.hexdigest()}
    # pg_restore reparses predicates: equivalent array casts can deparse differently.
    # Compare index shape, not textual predicate SQL; row hashes and constraints are separate.
    indexes = connection.execute(
        "SELECT t.relname,c.relname,a.amname,i.indisunique,i.indisprimary,i.indisvalid,"
        "i.indnkeyatts,i.indnatts,i.indpred IS NOT NULL,"
        "ARRAY(SELECT pg_get_indexdef(i.indexrelid,k,false) FROM generate_series(1,i.indnatts) k) "
        "FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid "
        "JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace "
        "JOIN pg_am a ON a.oid=c.relam WHERE n.nspname='public' ORDER BY t.relname,c.relname").fetchall()
    constraints = connection.execute(
        "SELECT c.relname,k.conname,pg_get_constraintdef(k.oid) FROM pg_constraint k "
        "JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' ORDER BY c.relname,k.conname").fetchall()
    columns = connection.execute(
        "SELECT table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns "
        "WHERE table_schema='public' ORDER BY table_name,ordinal_position").fetchall()
    structure = json.dumps([indexes, constraints, columns], ensure_ascii=False, separators=(',', ':')).encode()
    return {'tables': result, 'structure_sha256': hashlib.sha256(structure).hexdigest()}


def validate_keys(connection, config_path):
    values = environment_values(config_path)
    key_fields = {
        'TIENDANUBE_ENCRYPTION_KEY': ('tiendanube_storeconnection', 'sealed_token'),
        'GOOGLE_SEARCH_ENCRYPTION_KEY': ('searchconsole_searchconnection', 'sealed_credentials'),
        'GOOGLE_ANALYTICS_ENCRYPTION_KEY': ('analytics_analyticsconnection', 'sealed_credentials'),
    }
    if len(values.get('DJANGO_SECRET_KEY', '')) < 50:
        raise RecoveryError('Falta la clave privada de Django en la copia.')
    checked = 0
    for key, (table, column) in key_fields.items():
        try:
            cipher = Fernet(values.get(key, '').encode())
        except (ValueError, TypeError):
            raise RecoveryError('Falta una clave de cifrado válida en la copia.') from None
        # Table/column identifiers come only from this fixed allowlist.
        exists = connection.execute('SELECT to_regclass(%s)', ('public.' + table,)).fetchone()[0]
        if exists is None:
            continue
        query = sql.SQL('SELECT {} FROM {}').format(sql.Identifier(column), sql.Identifier('public', table))
        with connection.cursor(name='tokens_' + secrets.token_hex(6)) as cursor:
            cursor.execute(query)
            for (sealed,) in cursor:
                try:
                    cipher.decrypt(sealed.encode())
                except (InvalidToken, AttributeError, ValueError):
                    raise RecoveryError('La copia no permite descifrar una conexión guardada.') from None
                checked += 1
    return checked


def create_bundle():
    config = pg.state()
    original = pg.ROOT / '.env'
    values = environment_values(original)
    expected = {'DB_ENGINE': 'postgresql', 'POSTGRES_DB': pg.DATABASE,
                'POSTGRES_USER': pg.APP_USER, 'POSTGRES_HOST': '127.0.0.1', 'POSTGRES_PORT': str(config['port'])}
    if any(values.get(key) != value for key, value in expected.items()):
        raise RecoveryError('El entorno no coincide con la instancia privada; no se respalda otra base.')
    directory = pg.ROOT / 'var' / 'backups'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    bundle = directory / ('recovery-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    bundle.mkdir(mode=0o700)
    started = time.monotonic()
    try:
        private_file(bundle / 'environment.private', original.read_bytes())
        with pg.connect(config, pg.DATABASE) as source:
            source.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
            snapshot = source.execute('SELECT pg_export_snapshot()').fetchone()[0]
            inventory = snapshot_inventory(source)
            connections_checked = validate_keys(source, bundle / 'environment.private')
            env = os.environ.copy()
            env['PGPASSWORD'] = config['app_password']
            archive = bundle / 'database.dump'
            fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as output:
                subprocess.run([pg.binary('pg_dump'), '--host', '127.0.0.1', '--port', str(config['port']),
                                '--username', pg.APP_USER, '--dbname', pg.DATABASE, '--format=custom',
                                '--no-owner', '--no-acl', '--no-password', '--snapshot', snapshot],
                               env=env, stdout=output, stderr=subprocess.DEVNULL, check=True, timeout=120)
            source.execute('ROLLBACK')
        manifest = {'version': 1, 'created_at': datetime.now(timezone.utc).isoformat(),
                    'inventory': inventory, 'connections_decrypted': connections_checked,
                    'files': {name: file_hash(bundle / name) for name in ('database.dump', 'environment.private')},
                    'lock_sha256': file_hash(pg.ROOT / 'uv.lock'),
                    'seconds': round(time.monotonic() - started, 3)}
        private_file(bundle / 'manifest.json', json.dumps(manifest, indent=2).encode())
    except BaseException:
        shutil.rmtree(bundle)
        raise
    return bundle


def validate_bundle(bundle):
    directory = (pg.ROOT / 'var' / 'backups').resolve()
    supplied = Path(bundle)
    if supplied.is_symlink() or supplied.resolve().parent != directory or not supplied.is_dir():
        raise RecoveryError('Solo se verifican copias dentro de var/backups; no se sigue un enlace simbólico.')
    for name in ('manifest.json', 'database.dump', 'environment.private'):
        path = supplied / name
        if path.is_symlink() or not path.is_file():
            raise RecoveryError('La copia está incompleta o contiene un enlace simbólico.')
    try:
        manifest = json.loads((supplied / 'manifest.json').read_text())
        if manifest['version'] != 1 or set(manifest['files']) != {'database.dump', 'environment.private'}:
            raise RecoveryError('Formato de copia no reconocido.')
        for name, expected in manifest['files'].items():
            if file_hash(supplied / name) != expected:
                raise RecoveryError('La huella de la copia cambió; no se restaura.')
    except (ValueError, KeyError, TypeError):
        raise RecoveryError('Manifiesto no válido; no se restaura.') from None
    return manifest


def verify_bundle(bundle):
    manifest = validate_bundle(bundle)
    config = pg.state()
    name = 'restore_seo_tiendanube_' + secrets.token_hex(8)
    started = time.monotonic()
    env = os.environ.copy()
    env['PGPASSWORD'] = config['app_password']
    with pg.connect(config, admin=True) as administrator:
        administrator.execute(sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(
            sql.Identifier(name), sql.Identifier(pg.APP_USER)))
        try:
            administrator.execute(sql.SQL('REVOKE CONNECT ON DATABASE {} FROM PUBLIC').format(sql.Identifier(name)))
            subprocess.run([pg.binary('pg_restore'), '--host', '127.0.0.1', '--port', str(config['port']),
                            '--username', pg.APP_USER, '--dbname', name, '--no-password', '--single-transaction',
                            '--exit-on-error', '--no-owner', '--no-acl', str(Path(bundle) / 'database.dump')],
                           env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True, timeout=120)
            with pg.connect(config, name) as restored:
                restored.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
                if snapshot_inventory(restored) != manifest['inventory']:
                    raise RecoveryError('Los datos o la estructura restaurados no coinciden con la captura del respaldo.')
                checked = validate_keys(restored, Path(bundle) / 'environment.private')
                restored.execute('ROLLBACK')
        finally:
            administrator.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
    result = {'version': 1, 'verified_at': datetime.now(timezone.utc).isoformat(),
              'tables': len(manifest['inventory']['tables']),
              'rows': sum(table['rows'] for table in manifest['inventory']['tables'].values()),
              'connections_decrypted': checked, 'restore_seconds': round(time.monotonic() - started, 3),
              'application_database_overwritten': False,
              'lock_matches_current_checkout': manifest['lock_sha256'] == file_hash(pg.ROOT / 'uv.lock')}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'verify'])
    parser.add_argument('--bundle', type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'create':
            if args.bundle is not None:
                parser.error('--bundle solo se utiliza al verificar.')
            bundle = create_bundle()
            print('Respaldo privado creado: var/backups/' + bundle.name)
        else:
            if args.bundle is None:
                parser.error('Indica --bundle var/backups/recovery-...')
            result = verify_bundle(args.bundle)
            private_file(args.bundle / ('verification-' + secrets.token_hex(4) + '.json'), json.dumps(result, indent=2).encode())
            print(f"Recuperación temporal comprobada: {result['tables']} tablas, {result['rows']} filas, "
                  f"{result['connections_decrypted']} conexiones descifradas, {result['restore_seconds']} s. La base de aplicación se conserva.")
    except (RecoveryError, psycopg.Error, subprocess.SubprocessError, OSError, ValueError, KeyError):
        raise SystemExit('No se completó la recuperación local. No se imprimen datos, consultas ni credenciales. Revisa la copia y la instancia privada.') from None


if __name__ == '__main__':
    main()
