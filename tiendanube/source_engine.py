"""Bounded lexical candidates, never a claim that a template produced a page."""
import hashlib
import json
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit

VERSION = 'source-links-1.0'
MAX_FILES = 600
MAX_BYTES = 16 * 1024 * 1024
MAX_FINDINGS = 300
MAX_MATCHES = 3

PROFILES = {
    'placeholder': (r'\{\s*url\s*\}|%7burl%7d',
                    'El archivo contiene el marcador url sin sustituir detectado por esta regla.',
                    'Identifica el destino correcto de este enlace y la variable nativa que debe generarlo. No reemplaces todos los marcadores por la home. Comprueba el enlace resultante en la página afectada.'),
    'title': (r'<title\b|\bseo_title\b|\bpage_title\b|head[-_]tags',
              'El archivo contiene el título o una llamada al encabezado nativo.',
              'Comprueba quién genera el título y evita duplicar la salida nativa. Si el valor viene del catálogo o CMS, corrígelo en el administrador; no sustituyas todos los títulos por un texto fijo.'),
    'description': (r'description|head[-_]tags',
                    'El archivo menciona descripciones o la salida nativa del encabezado.',
                    'Identifica si la descripción viene del catálogo, de la categoría o de una regla del tema. Conserva valores específicos de cada página y elimina una duplicación solo después de comprobar el HTML renderizado.'),
    'headings': (r'<h[1-6]\b', 'El archivo contiene encabezados HTML.',
                 'Revisa el encabezado en su contexto y la plantilla que lo incluye. Mantén una jerarquía coherente y conserva las clases de diseño. No cambies todos los títulos de producto sin comprobar su función en cada página.'),
    'images': (r'<img\b|\bimage_tag\b', 'El archivo contiene una imagen o un generador de imágenes.',
               'Localiza la imagen afectada con la evidencia de la auditoría. Define el alt según su función y contenido; una imagen decorativa puede llevar alt vacío. No inventes descripciones ni uses el mismo texto para todas las imágenes.'),
    'links': (r'<a\b|\bhref\s*=|\bpagination\b', 'El archivo contiene enlaces o paginación.',
              'Compara el destino de la evidencia con este enlace. Conserva los controles nativos, identifica el destino real y comprueba el enlace en el HTML renderizado antes de darlo por corregido.'),
    'canonical': (r'canonical|head[-_]tags', 'El archivo menciona canonical o el encabezado nativo.',
                  'Comprueba la URL canónica efectiva y sus fuentes. Conserva la salida nativa cuando sea correcta; no asignes la misma canonical a productos diferentes ni a páginas de paginación con contenido distinto.'),
    'structured': (r'application/ld\+json|["\x27]@type["\x27]|\bitemtype\s*=|structured[-_]data',
                   'El archivo contiene datos estructurados o una inclusión relacionada.',
                   'Inventaría las entidades nativas y sus identificadores antes de editar. Relaciona las entidades que correspondan y conserva precio, disponibilidad y variantes del catálogo. Valida JSON, vocabulario y coherencia con el contenido visible; una coincidencia de texto no prueba el origen de un schema.'),
    'international': (r'hreflang|\blocale\b|\blanguages\b', 'El archivo contiene señales de idioma o versiones localizadas.',
                      'Comprueba las versiones que existen realmente y sus enlaces recíprocos. No añadas idiomas ni destinos que la tienda no publique.'),
}
COMPILED = {key: re.compile(value[0], re.I) for key, value in PROFILES.items()}


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def finding_hash(finding):
    return digest(json.dumps({'code': finding.code, 'evidence': finding.evidence,
        'title': finding.title, 'category': finding.category, 'priority': finding.priority, 'certainty': finding.certainty,
        'recommendation': finding.recommendation, 'fingerprint': finding.diagnostic.fingerprint,
        'url': finding.diagnostic.record.url, 'version': finding.diagnostic.engine_version,
        'record_hash': finding.diagnostic.record.body_hash, 'status': finding.diagnostic.record.status_code},
        sort_keys=True, ensure_ascii=False))


def profile(finding):
    if finding.code == 'link_placeholder':
        return 'placeholder'
    if finding.code.startswith('catalog_') or finding.code in {
        'http_blocked', 'http_error', 'robots_excluded', 'capture_size_limit', 'capture_incomplete',
        'html_unparsed', 'redirect_loop', 'redirect_limit', 'noindex_observed',
    }:
        return None
    if finding.code.startswith('title_'):
        return 'title'
    if finding.code.startswith('description_'):
        return 'description'
    if 'canonical' in finding.code:
        return 'canonical'
    return finding.category if finding.category in PROFILES else None


def index_file(path, text):
    value = {'path': path, 'hash': digest(text), 'profiles': {}}
    for key, pattern in COMPILED.items():
        match = pattern.search(text)
        if match:
            line = text.count('\n', 0, match.start()) + 1
            # Slice by character bounds as well as lines (single-line bundles can be huge).
            before = text.rfind('\n', max(0, match.start() - 200), match.start())
            start = before + 1 if before >= 0 else max(0, match.start() - 150)
            value['profiles'][key] = {'line': line, 'snippet': text[start:start + 700]}
    return value


def candidates(finding, files):
    key = profile(finding)
    if key is None:
        return []
    route = urlsplit(finding.diagnostic.record.url).path
    context = 'product' if '/productos/' in route or '/products/' in route else 'home' if route == '/' else 'category'
    matches = []
    for file in files:
        hit = file['profiles'].get(key)
        if not hit:
            continue
        path = file['path'].lower()
        score = 1
        if PurePosixPath(path).suffix in {'.tpl', '.html'}:
            score += 4
        if any(segment in path for segment in ('layout', 'head', 'seo')) and key in {'title', 'description', 'canonical', 'structured', 'international'}:
            score += 4
        if context in path or context == 'category' and any(segment in path for segment in ('category', 'collection', 'listing')):
            score += 3
        matches.append((score, {'path': file['path'], 'file_hash': file['hash'], **hit,
            'reason': PROFILES[key][1], 'guidance': PROFILES[key][2]}))
    matches.sort(key=lambda item: (-item[0], item[1]['path']))
    return [value for _, value in matches[:MAX_MATCHES]]
