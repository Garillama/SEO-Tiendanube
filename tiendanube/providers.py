"""Read-only fixed-origin clients; upstream bodies and credentials stay private."""
import json
import re

import httpx
from django.conf import settings

STORE_ID = re.compile(r"[1-9][0-9]{0,14}\Z")
SAFE_TOKEN = re.compile(r"[A-Za-z0-9._~\-]{1,4096}\Z")
MAX_BYTES = 4 * 1024 * 1024
API = "https://api.tiendanube.com/2025-03"
VAULT = "https://nubeproxy.app.codefy.com.mx/tokens"
AGENT = "SEO Tiendanube Codefy (https://github.com/Garillama/SEO-Tiendanube)"

MESSAGES = {
    "configuration": "Falta configurar las credenciales o la clave de cifrado en el servidor.",
    "unauthorized": "El proveedor rechazó la credencial. Revisa la autorización de la aplicación.",
    "forbidden": "La aplicación no tiene los permisos de lectura necesarios.",
    "rate_limited": "Se alcanzó el límite de consultas. Espera antes de intentarlo de nuevo.",
    "unavailable": "El proveedor no está disponible o respondió con datos que no pudimos validar.",
    "missing_store": "No se encontró una credencial única para esa tienda y aplicación.",
}


class ProviderError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(MESSAGES[code])


def read_json(url, headers, *, params=None, transport=None):
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False, transport=transport) as client:
            with client.stream("GET", url, headers=headers, params=params) as response:
                if response.status_code in {401, 403, 429}:
                    raise ProviderError({401: "unauthorized", 403: "forbidden", 429: "rate_limited"}[response.status_code])
                if response.status_code != 200:
                    raise ProviderError("unavailable")
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise ProviderError("unavailable")
                    body.extend(chunk)
                return json.loads(body), response.headers
    except ProviderError:
        raise
    except (httpx.HTTPError, ValueError, UnicodeError):
        raise ProviderError("unavailable") from None


def store_id(value):
    result = str(value) if type(value) in {str, int} else ""
    if not STORE_ID.fullmatch(result):
        raise ProviderError("unavailable")
    return result


class ClustokClient:
    def __init__(self, *, transport=None):
        self.transport = transport

    def _entries(self):
        if not settings.CLUSTOK_API_KEY:
            raise ProviderError("configuration")
        data, _ = read_json(VAULT, {"x-api-key": settings.CLUSTOK_API_KEY, "Accept": "application/json"}, transport=self.transport)
        if not isinstance(data, list) or len(data) > 10000:
            raise ProviderError("unavailable")
        entries = []
        for entry in data:
            if not isinstance(entry, dict):
                raise ProviderError("unavailable")
            if entry.get("app_slug") != settings.CLUSTOK_APP_SLUG:
                continue
            sid = store_id(entry.get("store_id"))
            token, scope = entry.get("access_token"), entry.get("scope")
            if not isinstance(token, str) or not SAFE_TOKEN.fullmatch(token) or not isinstance(scope, str):
                raise ProviderError("unavailable")
            entries.append({"store_id": sid, "token": token, "scope": scope})
        return entries

    def stores(self):
        return [{"store_id": row["store_id"], "scope": row["scope"]} for row in self._entries()]

    def token(self, requested_store):
        matches = [row for row in self._entries() if row["store_id"] == requested_store]
        if len(matches) != 1:
            raise ProviderError("missing_store")
        row = matches[0]
        if "read_products" not in re.split(r"[ ,]+", row["scope"]):
            raise ProviderError("forbidden")
        return row["token"]


class TiendanubeClient:
    def __init__(self, requested_store, token, *, transport=None):
        self.store_id = store_id(requested_store)
        if not isinstance(token, str) or not SAFE_TOKEN.fullmatch(token):
            raise ProviderError("unavailable")
        self._token = token
        self.transport = transport

    def read(self, resource, *, params=None):
        if resource not in {"store", "products", "categories"}:
            raise ProviderError("unavailable")
        return read_json(f"{API}/{self.store_id}/{resource}", {
            "Authorization": f"Bearer {self._token}", "User-Agent": AGENT, "Accept": "application/json",
        }, params=params, transport=self.transport)

    def store(self):
        data, _ = self.read("store", params={"fields": "id,name,domains,original_domain,main_language"})
        if not isinstance(data, dict) or store_id(data.get("id")) != self.store_id:
            raise ProviderError("unavailable")
        if not isinstance(data.get("name"), dict) or not all(isinstance(x, str) for x in data["name"].values()):
            raise ProviderError("unavailable")
        if not isinstance(data.get("domains"), list) or not all(isinstance(x, str) for x in data["domains"]):
            raise ProviderError("unavailable")
        if not isinstance(data.get("original_domain"), str) or not isinstance(data.get("main_language"), str):
            raise ProviderError("unavailable")
        return {key: data[key] for key in ["id", "name", "domains", "original_domain", "main_language"]}

    def check_catalog(self):
        data, _ = self.read("products", params={"fields": "id", "page": 1, "per_page": 1})
        if not isinstance(data, list) or len(data) > 200:
            raise ProviderError("unavailable")
