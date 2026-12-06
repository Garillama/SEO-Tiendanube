"""Conservative crawl scope. A skipped query is not a canonicalization decision."""
import ipaddress
import re
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit


class UnsafeURL(ValueError):
    pass


def public_address(value):
    try:
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast or address.is_reserved:
            return False
        if address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo
                or address in ipaddress.ip_network("64:ff9b::/96")
                or address in ipaddress.ip_network("64:ff9b:1::/48")):
            return False
        return True
    except ValueError:
        return False


def domain_name(value):
    try:
        value = value.encode("idna").decode("ascii").lower()
        if len(value) > 253 or "." not in value or value.endswith("."):
            raise ValueError
        if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in value.split(".")):
            raise ValueError
        if value.endswith((".localhost", ".local", ".internal", ".invalid", ".test", ".onion")):
            raise ValueError
        # Literal addresses are not store domains, including numeric alternative spellings.
        if all(char in "0123456789." for char in value) or value.split(".")[-1].isdigit():
            raise ValueError
        return value
    except (ValueError, UnicodeError):
        raise UnsafeURL("Dominio fuera del alcance permitido.") from None


def normalize(value, base, domain):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\x00-\x20\x7f\\]", value):
        raise UnsafeURL("URL no admitida.")
    try:
        parsed = urlsplit(urljoin(base, value))
        if parsed.scheme != "https" or parsed.username or parsed.password:
            raise ValueError
        if domain_name(parsed.hostname or "") != domain or parsed.port not in {None, 443}:
            raise ValueError
        query = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True) if parsed.query else []
        if query and (len(query) != 1 or query[0][0] != "page" or not re.fullmatch(r"[1-9][0-9]{0,4}", query[0][1])):
            raise ValueError
        path = parsed.path or "/"
        decoded = path
        for _ in range(3):
            decoded = unquote(decoded)
        if re.search(r"[\x00-\x20\x7f\\]", decoded):
            raise ValueError
        # Do not visit account, transaction or internal search routes, including encoded forms.
        segments = {part.lower() for part in decoded.split("/") if part}
        if segments & {"admin", "account", "accounts", "login", "logout", "checkout", "cart", "comprar", "carrito", "search", "password"}:
            raise ValueError
        if path.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif", ".svg", ".pdf", ".zip", ".mp4", ".js", ".css", ".woff", ".woff2")):
            raise ValueError
        result = urlunsplit((parsed.scheme, domain, quote(path, safe="/%:@!$&'()*+,;=-._~"), urlencode(query), ""))
        if len(result) > 2048:
            raise ValueError
        return result
    except (ValueError, UnicodeError):
        raise UnsafeURL("URL fuera del dominio, ruta o parámetros permitidos.") from None
