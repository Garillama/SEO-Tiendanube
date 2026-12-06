"""Local CLI adapter. Fixed commands, bounded output, no credential export."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

from django.conf import settings

ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
ID = re.compile(r"[1-9][0-9]{0,29}\Z")
TEXT_EXTENSIONS = {'.tpl', '.html', '.css', '.scss', '.sass', '.js', '.json', '.txt', '.md', '.svg'}
MAX_OUTPUT = 1024 * 1024
MAX_FILES = 10000
MAX_BYTES = 256 * 1024 * 1024


class CliError(Exception):
    pass


def private_directory(path):
    path = Path(path)
    if path.is_symlink():
        raise CliError('La carpeta de trabajo local no es válida.')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.is_dir() or path.resolve() != path.absolute():
        raise CliError('La carpeta de trabajo local no es válida.')
    path.chmod(0o700)
    return path


def root():
    return private_directory(settings.TIENDANUBE_CLI_ROOT)


def binary():
    executable = shutil.which(settings.TIENDANUBE_CLI_BIN)
    if not executable:
        raise CliError('No se encontró el CLI de Tiendanube en esta computadora.')
    return executable


def invoke(arguments, *, cwd=None, timeout=25, checkpoint=lambda: None):
    """Never expose stderr/stdout of failed commands (may contain credentials)."""
    environment = {key: value for key, value in os.environ.items()
                   if key in {'HOME', 'PATH', 'LANG', 'LC_ALL', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME'}}
    environment.update(NO_COLOR='1', CI='1')
    started = time.monotonic()
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen([binary(), *arguments], cwd=cwd or root(), env=environment,
                stdin=subprocess.DEVNULL, stdout=output, stderr=errors, start_new_session=True)
        except OSError:
            raise CliError('No se pudo iniciar el CLI local de Tiendanube.') from None
        last_checkpoint = 0
        try:
            while True:
                if time.monotonic() - last_checkpoint >= 1:
                    checkpoint()
                    last_checkpoint = time.monotonic()
                if output.tell() > MAX_OUTPUT or errors.tell() > MAX_OUTPUT:
                    raise CliError('La respuesta del CLI supera el límite permitido.')
                if time.monotonic() - started > timeout:
                    raise CliError('El CLI agotó el tiempo de espera. Revisa la autorización e inténtalo de nuevo.')
                if process.poll() is not None:
                    break
                time.sleep(0.15)
            if process.returncode:
                raise CliError('El CLI no pudo completar la consulta. Revisa la autorización de la tienda en tu terminal.')
            checkpoint()
            output.seek(0)
            return output.read(MAX_OUTPUT + 1).decode('utf-8', errors='strict')
        except (OSError, UnicodeError):
            raise CliError('No se pudo leer la respuesta del CLI.') from None
        finally:
            # Also remove descendants that might outlive their parent.
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=2)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


def json_command(arguments):
    try:
        value = json.loads(invoke(arguments))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, RecursionError):
        raise CliError('El CLI devolvió una respuesta que no pudimos validar.') from None


def version():
    value = invoke(['--version']).strip()
    if not re.fullmatch(r'v?3\.[0-9]+\.[0-9]+', value):
        raise CliError('Esta integración requiere el CLI 3 de Tiendanube.')
    return value


def stores():
    version()
    rows = json_command(['auth', 'list', '--json', '--no-verify']).get('identities')
    if not isinstance(rows, list) or len(rows) > 500:
        raise CliError('No se pudo validar la lista de tiendas del CLI.')
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        alias, store_id = str(row.get('alias', '')), str(row.get('storeId', ''))
        if ALIAS.fullmatch(alias) and ID.fullmatch(store_id) and 'api' in (row.get('tokens') or []):
            result.append({'alias': alias, 'store_id': store_id, 'url': str(row.get('storeUrl') or '')[:2048]})
    return result


def themes(alias):
    if not ALIAS.fullmatch(alias):
        raise CliError('Alias de tienda no válido.')
    rows = json_command(['theme', 'list', '--json', '--alias', alias]).get('themes')
    if not isinstance(rows, list) or len(rows) > 1000:
        raise CliError('No se pudo validar la lista de plantillas.')
    return [{'id': str(row['theme_id']), 'name': str(row.get('title') or 'Sin nombre')[:200],
             'published': row.get('is_productive') is True}
            for row in rows if isinstance(row, dict) and ID.fullmatch(str(row.get('theme_id', '')))]


def visible_file(relative):
    path = Path(relative)
    return (not path.is_absolute() and bool(path.parts)
            and all(ord(char) >= 32 and ord(char) != 127 for char in relative)
            and all(not part.startswith('.') for part in path.parts)
            and path.suffix.lower() in TEXT_EXTENSIONS
            and path.name.lower() not in {'credentials.json', 'secrets.json'})


def inventory(directory):
    files, total, count = [], 0, 0
    for base, directories, names in os.walk(directory, followlinks=False):
        for name in [*directories, *names]:
            path = Path(base) / name
            if path.is_symlink():
                raise CliError('La descarga contiene un enlace simbólico no permitido.')
        for name in names:
            path = Path(base) / name
            if not path.is_file():
                raise CliError('La descarga contiene un archivo no permitido.')
            size = path.stat().st_size
            total += size
            count += 1
            if count > MAX_FILES or total > MAX_BYTES:
                raise CliError('La plantilla supera el límite local de 10 000 archivos o 256 MiB.')
            relative = path.relative_to(directory).as_posix()
            if visible_file(relative):
                files.append({'path': relative, 'bytes': size})
    return sorted(files, key=lambda item: item['path'])


def download(alias, theme_id, directory, checkpoint):
    if not ALIAS.fullmatch(alias) or not ID.fullmatch(theme_id):
        raise CliError('Tienda o plantilla no válida.')
    private_directory(directory)
    def bounded_checkpoint():
        checkpoint()
        inventory(directory)
    invoke(['--yes', 'theme', 'pull', '--theme-id', theme_id, '--alias', alias],
           cwd=directory, timeout=240, checkpoint=bounded_checkpoint)
    return inventory(directory)
