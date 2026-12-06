"""Bounded, fixed-origin read-only Google REST transport. No automatic retries."""
import json
import math
from urllib.parse import quote, urlencode, urlsplit

import httpx
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

SCOPE = 'https://www.googleapis.com/auth/webmasters.readonly'
API = 'https://www.googleapis.com/webmasters/v3/sites'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
ROW_LIMIT = 1000
PERMISSIONS = {'siteOwner', 'siteFullUser', 'siteRestrictedUser'}
MESSAGES = {
    'configuration': 'Configura el cliente OAuth de Google y la clave de cifrado en el servidor.',
    'authorization': 'La autorización de Google venció o fue retirada. Vuelve a conectar la cuenta.',
    'forbidden': 'Google no permite consultar esta propiedad. Revisa sus permisos y que Search Console API esté habilitada.',
    'rate_limited': 'Google limitó las consultas. No se reintentó automáticamente; espera antes de iniciar otro trabajo.',
    'unavailable': 'Google no respondió con datos que se pudieran comprobar. Puedes volver a intentarlo después.',
    'scope': 'Google no concedió el permiso de lectura de Search Console.',
    'state': 'La conexión venció o no corresponde a esta sesión. Iníciala de nuevo desde el proyecto.',
    'denied': 'No se autorizó la conexión con Google.',
}


class SearchError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(MESSAGES[code])


def configuration():
    redirect_uri = settings.GOOGLE_SEARCH_REDIRECT_URI
    try:
        parsed = urlsplit(redirect_uri)
        valid = (parsed.scheme == 'https' or (settings.DEBUG and parsed.scheme == 'http' and parsed.hostname in {'localhost', '127.0.0.1'}))
        valid = valid and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
        valid = valid and parsed.path == '/integrations/google/callback/'
        parsed.port
    except ValueError:
        valid = False
    if not valid or not settings.GOOGLE_SEARCH_CLIENT_ID or not settings.GOOGLE_SEARCH_CLIENT_SECRET:
        raise SearchError('configuration')
    return redirect_uri


def authorization_url(state):
    return AUTH_URL + '?' + urlencode({
        'client_id': settings.GOOGLE_SEARCH_CLIENT_ID, 'redirect_uri': configuration(),
        'response_type': 'code', 'scope': SCOPE, 'state': state,
        'access_type': 'offline', 'prompt': 'consent select_account',
        'include_granted_scopes': 'false',
    })


class GoogleClient:
    def __init__(self, *, transport=None):
        self.transport = transport

    @sensitive_variables()
    def request(self, method, url, *, token=None, form=None, payload=None):
        # All callers use these fixed provider endpoints; property IDs are encoded as one path component.
        headers = {'Accept': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        try:
            with httpx.Client(timeout=15, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                with client.stream(method, url, headers=headers, data=form, json=payload) as response:
                    if response.status_code != 200:
                        raise SearchError({400: 'authorization' if url == TOKEN_URL else 'unavailable', 401: 'authorization', 403: 'forbidden', 429: 'rate_limited'}.get(response.status_code, 'unavailable'))
                    raw = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if len(raw) + len(chunk) > 4 * 1024 * 1024:
                            raise SearchError('unavailable')
                        raw.extend(chunk)
                    result = json.loads(raw)
                    if not isinstance(result, dict):
                        raise SearchError('unavailable')
                    return result
        except (httpx.HTTPError, ValueError, UnicodeError):
            raise SearchError('unavailable') from None

    @sensitive_variables()
    def exchange(self, code):
        return self.request('POST', TOKEN_URL, form={
            'code': code, 'client_id': settings.GOOGLE_SEARCH_CLIENT_ID,
            'client_secret': settings.GOOGLE_SEARCH_CLIENT_SECRET,
            'redirect_uri': configuration(), 'grant_type': 'authorization_code',
        })

    @sensitive_variables()
    def refresh(self, refresh_token):
        configuration()
        return self.request('POST', TOKEN_URL, form={
            'refresh_token': refresh_token, 'client_id': settings.GOOGLE_SEARCH_CLIENT_ID,
            'client_secret': settings.GOOGLE_SEARCH_CLIENT_SECRET, 'grant_type': 'refresh_token',
        })

    def sites(self, token):
        data = self.request('GET', API, token=token)
        entries = data.get('siteEntry', [])
        if not isinstance(entries, list) or len(entries) > 10000:
            raise SearchError('unavailable')
        result = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise SearchError('unavailable')
            site, permission = entry.get('siteUrl'), entry.get('permissionLevel')
            if not isinstance(site, str) or len(site) > 2048 or not isinstance(permission, str):
                raise SearchError('unavailable')
            if permission in PERMISSIONS:
                result[site] = {'siteUrl': site, 'permissionLevel': permission}
        return list(result.values())

    def analytics(self, token, site, start, end, dimension):
        dimensions = [dimension] if dimension else []
        # Property totals and daily series aggregate by property; page rows aggregate by page.
        aggregation = 'byPage' if dimension == 'page' else 'byProperty'
        body = {'startDate': start.isoformat(), 'endDate': end.isoformat(), 'dimensions': dimensions,
                'type': 'web', 'dataState': 'final', 'aggregationType': aggregation,
                'rowLimit': ROW_LIMIT if dimension else 1, 'startRow': 0}
        data = self.request('POST', API + '/' + quote(site, safe='') + '/searchAnalytics/query', token=token, payload=body)
        rows = data.get('rows', [])
        if not isinstance(rows, list) or len(rows) > (ROW_LIMIT if dimension else 1):
            raise SearchError('unavailable')
        observed_aggregation = data.get('responseAggregationType')
        if observed_aggregation is not None and observed_aggregation != aggregation:
            raise SearchError('unavailable')
        clean = []
        for row in rows:
            if not isinstance(row, dict):
                raise SearchError('unavailable')
            keys = row.get('keys', [])
            if not isinstance(keys, list) or len(keys) != len(dimensions) or any(not isinstance(key, str) or len(key) > 4096 for key in keys):
                raise SearchError('unavailable')
            values = {}
            for name in ('clicks', 'impressions', 'ctr', 'position'):
                number = row.get(name)
                if type(number) not in (int, float) or not math.isfinite(number) or number < 0:
                    raise SearchError('unavailable')
                values[name] = number
            if values['ctr'] > 1 or values['clicks'] > values['impressions']:
                raise SearchError('unavailable')
            if dimension == 'date':
                from datetime import date
                try:
                    if not start <= date.fromisoformat(keys[0]) <= end:
                        raise ValueError
                except ValueError:
                    raise SearchError('unavailable') from None
            clean.append({'keys': keys, **values, 'ctr_percent': round(values['ctr'] * 100, 2)})
        if dimension == 'date':
            clean.sort(key=lambda row: row['keys'])
        return {'rows': clean, 'row_limit': body['rowLimit'], 'at_limit': bool(dimension and len(clean) == ROW_LIMIT),
                'aggregation': aggregation, 'collected_from': 'Google Search Console API'}

    def inspect_url(self, token, site, url):
        data = self.request('POST', 'https://searchconsole.googleapis.com/v1/urlInspection/index:inspect', token=token,
            payload={'inspectionUrl': url, 'siteUrl': site, 'languageCode': 'es-MX'})
        result = data.get('inspectionResult')
        if not isinstance(result, dict) or not isinstance(result.get('indexStatusResult'), dict):
            raise SearchError('unavailable')
        status = result['indexStatusResult']
        fields = ('verdict', 'coverageState', 'robotsTxtState', 'indexingState', 'pageFetchState',
                  'lastCrawlTime', 'googleCanonical', 'userCanonical', 'crawledAs')
        clean = {}
        for field in fields:
            if field in status:
                value = status[field]
                if not isinstance(value, str) or len(value) > 4096:
                    raise SearchError('unavailable')
                clean[field] = value
        return clean
