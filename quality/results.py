"""Bounded projection of untrusted Lighthouse JSON; no raw HTML or screenshots saved."""
from datetime import datetime
import math
import re
from urllib.parse import urlsplit, urlunsplit

from crawler.policy import UnsafeURL, normalize

CATEGORIES = {'performance': 'Rendimiento', 'accessibility': 'Accesibilidad', 'best-practices': 'Buenas prácticas', 'seo': 'SEO'}
METRICS = {'largest-contentful-paint': ('LCP', 'ms'), 'first-contentful-paint': ('FCP', 'ms'),
           'cumulative-layout-shift': ('CLS', 'unitless'), 'total-blocking-time': ('TBT', 'ms'),
           'speed-index': ('Speed Index', 'ms'), 'server-response-time': ('Respuesta del servidor', 'ms')}
MAX_REPORT = 12 * 1024 * 1024


class QualityError(Exception):
    MESSAGES = {
        'invalid': 'No se pudo validar el reporte Lighthouse. Comprueba su URL, dispositivo, fecha y formato JSON.',
        'runtime': 'Lighthouse no pudo completar la navegación o sus pruebas. No se guardaron puntuaciones como si fueran válidas.',
        'quota': 'Google alcanzó su cuota de PageSpeed. No se reintentó. Configura una clave propia o importa un JSON de Lighthouse.',
        'auth': 'Google rechazó la solicitud. Revisa la habilitación de PageSpeed Insights API y su clave en el servidor.',
        'unavailable': 'PageSpeed no respondió correctamente dentro de sus límites. No se reintentó; puedes importar un JSON de Lighthouse.',
    }
    def __init__(self, code='invalid'):
        self.code = code
        super().__init__(self.MESSAGES[code])


def text(value, limit=1000):
    if not isinstance(value, str):
        return ''
    value = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', value)
    return value[:limit]


def number(value, maximum=1e12):
    return value if type(value) in {int, float} and math.isfinite(value) and 0 <= value <= maximum else None


def target(value, domain):
    try:
        if not isinstance(value, str) or not value.startswith('https://'):
            raise UnsafeURL()
        result = normalize(value, 'https://' + domain + '/', domain)
        if urlsplit(result).query:
            raise UnsafeURL()
        return result
    except (UnsafeURL, ValueError, TypeError):
        raise QualityError() from None


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.isoformat()
    except (ValueError, TypeError, AttributeError):
        raise QualityError() from None


def safe_resource(value):
    if not isinstance(value, str):
        return ''
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {'https', 'http'} or parsed.username or parsed.password or not parsed.hostname:
            return ''
        return text(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', '')), 1500)
    except ValueError:
        return ''


def project_result(payload, requested_url, domain, strategy=None):
    if not isinstance(payload, dict):
        raise QualityError()
    lighthouse = payload.get('lighthouseResult', payload)
    if not isinstance(lighthouse, dict):
        raise QualityError()
    if lighthouse.get('runtimeError'):
        raise QualityError('runtime')
    requested = target(lighthouse.get('requestedUrl', ''), domain)
    if requested != target(requested_url, domain):
        raise QualityError()
    final = target(lighthouse.get('finalDisplayedUrl') or lighthouse.get('finalUrl') or '', domain)
    settings = lighthouse.get('configSettings')
    if not isinstance(settings, dict):
        raise QualityError()
    device = settings.get('formFactor')
    if device not in {'mobile', 'desktop'} or (strategy and strategy != device):
        raise QualityError()
    categories, audits = lighthouse.get('categories'), lighthouse.get('audits')
    if not isinstance(categories, dict) or not isinstance(audits, dict) or len(audits) > 1000:
        raise QualityError()
    result = {'version': 'quality-projection-1', 'requested_url': requested, 'final_url': final, 'strategy': device,
              'fetch_time': timestamp(lighthouse.get('fetchTime')), 'lighthouse_version': text(lighthouse.get('lighthouseVersion'), 40),
              'throttling': text(settings.get('throttlingMethod'), 40), 'categories': [], 'metrics': [], 'issues': [], 'warnings': [],
              'field': [], 'counts': {'review': 0, 'manual': 0, 'error': 0, 'passed': 0, 'not_applicable': 0},
              'issues_truncated': False}
    if not result['lighthouse_version']:
        raise QualityError()
    references = {}
    for key, label in CATEGORIES.items():
        category = categories.get(key)
        score = number(category.get('score'), 1) if isinstance(category, dict) else None
        result['categories'].append({'id': key, 'label': label, 'score': round(score * 100) if score is not None else None,
                                     'tone': 'none' if score is None else 'good' if score >= .9 else 'average' if score >= .5 else 'poor'})
        if not isinstance(category, dict):
            continue
        refs = category.get('auditRefs', [])
        if not isinstance(refs, list) or len(refs) > 500:
            raise QualityError()
        for reference in refs:
            if isinstance(reference, dict) and isinstance(reference.get('id'), str):
                references.setdefault(reference['id'], []).append(label)
    if not any(isinstance(categories.get(key), dict) for key in CATEGORIES):
        raise QualityError()
    for key, (label, unit) in METRICS.items():
        audit = audits.get(key, {})
        value = number(audit.get('numericValue')) if isinstance(audit, dict) else None
        reported_unit = audit.get('numericUnit', unit) if isinstance(audit, dict) else None
        unit_matches = reported_unit in {'ms', 'millisecond'} if unit == 'ms' else reported_unit == unit
        if value is not None and audit.get('scoreDisplayMode') != 'error' and unit_matches:
            display = f'{value / 1000:.2f} s' if unit == 'ms' and key not in {'total-blocking-time', 'server-response-time'} else f'{value:.0f} ms' if unit == 'ms' else f'{value:.3f}'
            result['metrics'].append({'id': key, 'label': label, 'value': value, 'unit': unit, 'display': display})
    for key, labels in references.items():
        audit = audits.get(key)
        if not isinstance(audit, dict):
            continue
        mode = audit.get('scoreDisplayMode')
        score = number(audit.get('score'), 1)
        if mode == 'manual':
            state = 'manual'
        elif mode == 'error':
            state = 'error'
        elif mode == 'notApplicable':
            result['counts']['not_applicable'] += 1
            continue
        elif mode == 'informative':
            continue
        elif score == 1:
            result['counts']['passed'] += 1
            continue
        elif score is not None:
            state = 'review'
        else:
            continue
        result['counts'][state] += 1
        if len(result['issues']) >= 120:
            result['issues_truncated'] = True
            continue
        details = audit.get('details') if isinstance(audit.get('details'), dict) else {}
        evidence = []
        items = details.get('items', [])
        if isinstance(items, list):
            for row in items[:5]:
                if not isinstance(row, dict):
                    continue
                values = []
                url = safe_resource(row.get('url'))
                if url:
                    values.append(url)
                node = row.get('node')
                if isinstance(node, dict):
                    values.extend(text(node.get(field), 1000) for field in ('selector', 'snippet', 'explanation') if node.get(field))
                if values:
                    evidence.append(' · '.join(values)[:2000])
        result['issues'].append({'id': text(key, 100), 'title': text(audit.get('title'), 300),
                                'description': text(audit.get('description'), 3000), 'categories': labels, 'state': state,
                                'display': text(audit.get('displayValue'), 500), 'explanation': text(audit.get('explanation'), 2000),
                                'savings_ms': number(details.get('overallSavingsMs')), 'savings_bytes': number(details.get('overallSavingsBytes')),
                                'evidence': evidence})
    warnings = lighthouse.get('runWarnings')
    if isinstance(warnings, list):
        result['warnings'] = [text(value, 1000) for value in warnings[:20] if isinstance(value, str)]
    # PSI may omit or discontinue CrUX data. Preserve only explicitly returned percentiles and scope.
    for key, scope in [('loadingExperience', 'URL devuelta por Google'), ('originLoadingExperience', 'Origen devuelto por Google')]:
        field = payload.get(key)
        if not isinstance(field, dict) or not isinstance(field.get('metrics'), dict):
            continue
        rows = []
        for metric, label in [('LARGEST_CONTENTFUL_PAINT_MS','LCP'), ('INTERACTION_TO_NEXT_PAINT','INP'), ('CUMULATIVE_LAYOUT_SHIFT_SCORE','CLS')]:
            entry = field['metrics'].get(metric)
            value = number(entry.get('percentile')) if isinstance(entry, dict) else None
            if value is not None:
                rows.append({'id': metric, 'label': label, 'percentile_raw': value, 'category': text(entry.get('category'), 40)})
        if rows:
            result['field'].append({'scope': scope, 'id': safe_resource(field.get('id')), 'metrics': rows})
    return result
