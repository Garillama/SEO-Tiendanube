"""Deterministic observations of captured evidence. No fetching, rendering or SEO score."""
from collections import defaultdict
import hashlib
import json
import re
from urllib.parse import parse_qs, quote, urljoin, urlsplit, urlunsplit

from lxml import etree

VERSION = "seo-html-2.2"
OBSERVED = "verified_by_tool"
EXTERNAL = "requires_external_verification"
MAX_NODES = 200


def compact(value):
    return " ".join((value or "").split())


def identity(value, base):
    try:
        value = value.strip()
        if re.search(r"[\x00-\x20\\]", value):
            return ""
        parsed = urlsplit(urljoin(base, value))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or re.search(r"[\x00-\x20\\]", parsed.netloc):
            return ""
        port = parsed.port
        host = parsed.hostname.encode("idna").decode().lower()
        if ":" in host:
            host = f"[{host}]"
        netloc = host if port in {None, 443 if parsed.scheme == "https" else 80} else f"{host}:{port}"
        return urlunsplit((parsed.scheme, netloc, quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~"), parsed.query, ""))
    except (ValueError, UnicodeError, TypeError):
        return ""


def paginated(url):
    parsed = urlsplit(url)
    pages = parse_qs(parsed.query).get("page", [])
    segment = re.search(r"/(?:page|pagina)/([0-9]+)/?(?:$|/)", parsed.path)
    return bool((pages and pages[0].isdigit() and int(pages[0]) > 1) or (segment and int(segment[1]) > 1))


def header_links(headers):
    links = []
    for header in headers[:10]:
        for match in re.finditer(r"<([^<>]+)>\s*([^<>]*)", header[:4000]):
            attributes = {}
            for parameter in re.finditer(r';\s*([\w-]+)\s*=\s*(?:"([^"]*)"|([^;,\s]+))', match[2]):
                attributes[parameter[1].lower()] = parameter[2] if parameter[2] is not None else parameter[3]
            links.append({"href": match[1], **attributes})
    return links[:MAX_NODES]


def directives(meta, headers):
    tokens = set()
    for value in meta:
        tokens.update(part.strip().lower() for part in value.split(","))
    for value in headers:
        scope = ""
        for part in value.lower().split(","):
            match = re.match(r"\s*([\w*-]+):\s*(.*)", part)
            if match and match[1] not in {"max-snippet", "max-image-preview", "max-video-preview", "unavailable_after"}:
                scope, part = match[1], match[2]
            if scope in {"", "*", "googlebot"}:
                tokens.add(part.strip())
    return {"noindex": bool(tokens & {"noindex", "none"}), "nofollow": bool(tokens & {"nofollow", "none"})}


def finding(code, title, category, evidence, recommendation, priority="P3", certainty=OBSERVED):
    return dict(code=code, title=title, category=category, priority=priority, certainty=certainty,
                evidence=evidence, recommendation=recommendation)


def analyze(record):
    facts = {"layer": "http_response" if record.status_code is not None else "crawl_observation", "html_analyzed": False, "extraction_partial": False,
             "indexation_verified": False, "url": record.url, "status": record.status_code}
    results = []

    def add(*args, **kwargs):
        results.append(finding(*args, **kwargs))

    status = record.status_code
    if status in {403, 429}:
        add("http_blocked", f"El servidor respondió HTTP {status}", "technical", {"status": status},
            "Revisar disponibilidad, permisos o límites con el proveedor. No intentar evadir el bloqueo.", priority="P1")
    elif record.resource == "page" and status and status >= 400:
        add("http_error", f"La página respondió HTTP {status}", "technical", {"status": status},
            "Confirmar si la URL debe existir. Corregir los enlaces o la respuesta según su propósito; no redirigir todos los errores a la home.", priority="P1" if status >= 500 else "P2")
    if record.outcome in {"redirect_loop", "redirect_limit"}:
        add(record.outcome, "La redirección forma un bucle o excede el límite", "technical", {"outcome": record.outcome, "target": record.redirect_to},
            "Revisar los saltos observados y apuntar al destino definitivo sin bucles.", priority="P1")
    if record.outcome == "blocked_robots":
        add("robots_excluded", "Robots.txt no permite consultar esta URL", "technical", {"outcome": record.outcome},
            "Confirmar si la exclusión es intencional. Puede ser correcta; no implica por sí sola que la URL esté desindexada.")
    if record.outcome in {"download_failed", "blocked_destination", "invalid_sitemap", "redirect_excluded"}:
        add("capture_incomplete", "El recurso no pudo revisarse dentro del alcance", "technical", {"outcome": record.outcome},
            "Comprobar el destino o formato fuera de esta muestra antes de sacar conclusiones.", priority="P2", certainty=EXTERNAL)
    if record.outcome == 'body_too_large':
        add('capture_size_limit', 'El recurso supera el límite de tamaño de la captura', 'technical',
            {'outcome': record.outcome, 'size_limit_bytes': record.metadata.get('size_limit_bytes')},
            'La herramienta detuvo esta descarga por tamaño. Revisar el peso del recurso; no implica que la página esté bloqueada o desindexada.',
            priority='P2', certainty=EXTERNAL)
    if record.resource != "page" or not status or not 200 <= status < 300 or not record.body:
        return facts, results
    content_type = record.content_type.lower()
    if content_type and not any(value in content_type for value in ("text/html", "application/xhtml+xml")):
        return facts, results
    if len(record.body.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError("HTML outside capture bounds")
    parser = etree.HTMLParser(no_network=True, recover=True, huge_tree=False, encoding="utf-8")
    try:
        tree = etree.fromstring(record.body.encode("utf-8"), parser)
    except (etree.ParserError, etree.XMLSyntaxError):
        tree = None
    if tree is None:
        facts["extraction_partial"] = True
        add("html_unparsed", "No se pudo extraer el HTML de esta captura", "technical", {},
            "Revisar la captura y el render antes de diagnosticar sus etiquetas. La evidencia original se conserva.", priority="P2", certainty=EXTERNAL)
        return facts, results
    facts["html_analyzed"] = True
    facts["layer"] = "received_html"
    from .structured_extract import extract
    structured_inventory = extract(tree, record.url)
    facts["extraction_partial"] = any(error.level_name == "FATAL" or "RESOURCE_LIMIT" in error.type_name for error in parser.error_log)
    ignored = {"script", "style", "template", "noscript"}
    for node in list(tree.iter()):
        if isinstance(node.tag, str) and node.tag.lower() in ignored:
            parent = node.getparent()
            if parent is not None:
                tail = node.tail or ""
                previous = node.getprevious()
                if previous is not None:
                    previous.tail = (previous.tail or "") + tail
                else:
                    parent.text = (parent.text or "") + tail
                parent.remove(node)
    text = lambda node: compact(" ".join(node.itertext()))
    titles = [text(node) for node in tree.xpath("//head/title")]
    descriptions = [node.get("content", "") for node in tree.xpath("//head/meta[translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='description']")]
    facts.update(title=titles[0] if titles else "", description=compact(descriptions[0]) if descriptions else "",
                 title_count=len(titles), description_count=len(descriptions))
    for field in ("title", "description"):
        value = facts[field]
        facts[field + "_key"] = hashlib.sha256(value.casefold().encode()).hexdigest() if value else ""
        facts[field + "_characters"] = len(value)
        facts[field] = value[:1000]
        facts["extraction_partial"] |= len(value) > 1000
    if not titles or not titles[0]:
        add("title_missing", "Falta texto en el título del HTML recibido", "metadata", {"titles": [value[:300] for value in titles[:5]]},
            "Comprobar el HTML renderizado y definir un título específico para la página.", priority="P2", certainty=EXTERNAL)
    elif len(titles) > 1:
        add("title_multiple", "Hay varios elementos title", "metadata", {"titles": [value[:300] for value in titles[:5]]},
            "Conservar un título de documento coherente y revisar qué integración duplica la etiqueta.", priority="P2")
    if not descriptions or not compact(descriptions[0]):
        add("description_missing", "Falta texto en la metadescripción recibida", "metadata", {"descriptions": descriptions[:5]},
            "Comprobar el render y redactar un resumen específico si conviene a esta página. Google puede elegir otro fragmento.", certainty=EXTERNAL)
    elif len(descriptions) > 1:
        add("description_multiple", "Hay varias metadescripciones", "metadata", {"descriptions": [compact(value)[:300] for value in descriptions[:5]]},
            "Revisar la plantilla y las integraciones para emitir una descripción coherente.")
    base_values = tree.xpath("//head/base/@href")
    base = identity(base_values[0], record.url) if base_values else record.url
    base = base or record.url
    http_links = header_links(record.metadata.get("http_link", []))
    facts["extraction_partial"] |= len(http_links) >= MAX_NODES
    head_links = tree.xpath("//head/link")
    canonical_nodes = [node for node in head_links if "canonical" in node.get("rel", "").lower().split()]
    canonical_raw = [node.get("href", "") for node in canonical_nodes] + [link.get("href", "") for link in http_links if "canonical" in link.get("rel", "").lower().split()]
    canonicals = [identity(value, base) if compact(value) else "" for value in canonical_raw]
    facts["canonicals"] = canonicals[:MAX_NODES]
    facts["extraction_partial"] |= len(canonicals) > MAX_NODES
    if not canonicals:
        add("canonical_not_observed", "No se observó una canonical HTML o HTTP", "technical", {},
            "Comprobar el render y otras señales de canonicalización. No es obligatorio añadir una canonical a toda URL.", certainty=EXTERNAL)
    elif any(not value for value in canonicals):
        add("canonical_invalid", "Se observó una canonical sin destino HTTP válido", "technical", {"values": [value[:300] for value in canonical_raw[:5]]},
            "Corregir los destinos vacíos o inválidos y comprobar que representan el contenido equivalente.", priority="P2")
    if len(set(value for value in canonicals if value)) > 1:
        add("canonical_conflict", "Las canonicals declaran destinos distintos", "technical", {"targets": canonicals[:5]},
            "Revisar las fuentes HTML y HTTP y declarar un destino coherente. La canonical declarada no demuestra cuál eligió Google.", priority="P1")
    own = identity(record.url, record.url)
    if paginated(own):
        parsed = urlsplit(own)
        for target in canonicals:
            candidate = urlsplit(target)
            if candidate.netloc == parsed.netloc and candidate.path == parsed.path and not paginated(target) and target != own:
                add("pagination_canonical_first", "Una página paginada apunta a otra página de la secuencia", "links", {"url": own, "canonical": target},
                    "Comprobar que cada página ofrece productos distintos; en ese caso usar una canonical propia en cada página de la secuencia.", priority="P2", certainty=EXTERNAL)
                break
    meta_robots = [node.get("content", "") for node in tree.xpath("//head/meta") if node.get("name", "").lower() in {"robots", "googlebot"}]
    robots = directives(meta_robots, record.metadata.get("x_robots_tag", []))
    facts["robots"] = robots
    if robots["noindex"]:
        add("noindex_observed", "Se observó una directiva noindex aplicable a Google", "technical", {"meta": [value[:300] for value in meta_robots[:5]], "headers": record.metadata.get("x_robots_tag", [])[:5]},
            "Confirmar si la exclusión es intencional. No retirarla automáticamente ni afirmar el estado de indexación sin Search Console.", priority="P2")
    headings = [node for node in tree.iter() if isinstance(node.tag, str) and re.fullmatch(r"h[1-6]", node.tag.lower())]
    facts["headings"] = [{"level": int(node.tag[1]), "text": text(node)[:300]} for node in headings[:MAX_NODES]]
    facts["h1_count"] = sum(node.tag.lower() == "h1" for node in headings)
    facts["extraction_partial"] |= len(headings) > MAX_NODES
    if not facts["h1_count"]:
        add("h1_not_observed", "No se encontró H1 en el HTML recibido", "headings", {"h1_count": 0},
            "Comprobar el render y la estructura principal antes de elegir un encabezado descriptivo. Esto no prueba un fallo de indexación.", certainty=EXTERNAL)
    empty = [node.tag for node in headings if not text(node)]
    if empty:
        add("headings_empty", "Se observaron encabezados sin texto", "headings", {"count": len(empty), "examples": empty[:5]},
            "Revisar su contexto y nombre accesible; eliminar los que no representen una sección o completar su contenido.", certainty=EXTERNAL)
    mains = tree.xpath("//main | //*[@role='main']")
    main = mains[0] if mains else next(iter(tree.xpath("//body")), tree)
    if mains:
        levels = [int(node.tag[1]) for node in main.iter() if isinstance(node.tag, str) and re.fullmatch(r"h[1-6]", node.tag)]
        jumps = [[left, right] for left, right in zip(levels, levels[1:]) if right > left + 1]
        if jumps:
            add("heading_levels_review", "Hay saltos de nivel dentro del contenido principal", "headings", {"jumps": jumps[:5]},
                "Revisar si la jerarquía refleja las secciones. Un salto no demuestra por sí solo una penalización ni un incumplimiento de accesibilidad.", certainty=EXTERNAL)
    images = list(tree.iter("img"))
    missing = [node for node in images if "alt" not in node.attrib and node.get("role", "").lower() not in {"presentation", "none"} and node.get("aria-hidden", "").lower() != "true"]
    facts["images"] = {"count": len(images), "missing_alt": len(missing), "empty_alt": sum(node.get("alt") == "" for node in images)}
    if missing:
        add("image_alt_missing", "Hay imágenes sin atributo alt", "images", {"count": len(missing), "sources": [node.get("src", node.get("data-src", ""))[:300] for node in missing[:5]]},
            "Revisar la función de cada imagen: describir las informativas y usar alt vacío en las decorativas. Un alt vacío no es ausencia de atributo.", priority="P2", certainty=EXTERNAL)
    links = []
    anchors = list(tree.iter("a"))
    placeholders = []
    for node in anchors[:MAX_NODES]:
        href = node.get("href", "")
        if re.search(r"\{\s*url\s*\}|%7burl%7d", href, re.I):
            placeholders.append(href[:300])
        target = identity(href, base) if href and not href.startswith("#") else ""
        if target and urlsplit(target).hostname == urlsplit(record.url).hostname:
            links.append(target)
    facts["links"] = list(dict.fromkeys(links))
    facts["extraction_partial"] |= len(anchors) > MAX_NODES or bool(record.metadata.get("truncated"))
    if placeholders:
        add("link_placeholder", "Hay enlaces con una variable url sin sustituir", "links", {"hrefs": placeholders[:5]},
            "Corregir el bloque que genera la variable antes de evaluar una redirección para el enlace roto.", priority="P2")
    alternates = [dict(href=node.get("href", ""), hreflang=node.get("hreflang", "")) for node in head_links if "hreflang" in node.attrib and "alternate" in node.get("rel", "").lower().split()]
    alternates += [link for link in http_links if "alternate" in link.get("rel", "").lower().split() and "hreflang" in link]
    facts["hreflang"] = [{"language": value["hreflang"], "url": identity(value.get("href", ""), base) if value.get("href") else ""} for value in alternates[:MAX_NODES]]
    facts["extraction_partial"] |= len(alternates) > MAX_NODES
    if any(not value["language"] or not value["url"] for value in facts["hreflang"]):
        add("hreflang_incomplete", "Hay versiones localizadas con idioma o destino vacío", "international", {"alternates": facts["hreflang"][:5]},
            "Revisar el idioma y la URL de cada alternativa. No se ha validado aquí todo el vocabulario de idiomas y regiones.", priority="P2")
    # Hash a textual sample, excluding global navigation. It is a clue, not a duplicate penalty.
    main_text = compact(" ".join(main.xpath(".//text()[not(ancestor::nav) and not(ancestor::header) and not(ancestor::footer)]")))
    facts["main_text_hash"] = hashlib.sha256(main_text.encode()).hexdigest() if main_text else ""
    from .structured import evaluate
    facts["structured_data"], schema_findings = evaluate(structured_inventory, facts)
    results.extend(schema_findings)
    return facts, results


def corpus(pages):
    """pages: sequence of (key, record, facts). Only compare captured responses."""
    additional = defaultdict(list)
    lookup = {identity(record.url, record.url): (record, facts) for _, record, facts in pages}
    for key, record, facts in pages:
        broken = [{"url": url, "status": lookup[url][0].status_code} for url in facts.get("links", []) if url in lookup and lookup[url][0].status_code in {404, 410}]
        if broken:
            additional[key].append(finding("internal_broken_links", "Hay enlaces internos hacia respuestas 404 o 410 observadas", "links", {"targets": broken[:5]}, "Corregir los enlaces en sus páginas de origen o restaurar el contenido si debe existir.", priority="P2"))
        bad_canonical = [{"url": url, "status": lookup[url][0].status_code} for url in facts.get("canonicals", []) if url in lookup and lookup[url][0].status_code and lookup[url][0].status_code >= 400]
        if bad_canonical:
            additional[key].append(finding("canonical_error_target", "La canonical apunta a una respuesta de error observada", "technical", {"targets": bad_canonical[:5]}, "Comprobar que el destino definitivo sea válido, accesible y represente el contenido equivalente.", priority="P1"))
        alternatives = facts.get("hreflang", [])
        unconfirmed = [value["url"] for value in alternatives if value["url"] and value["url"] != identity(record.url, record.url) and (value["url"] not in lookup or not any(back["url"] == identity(record.url, record.url) for back in lookup[value["url"]][1].get("hreflang", [])))]
        if unconfirmed:
            additional[key].append(finding("hreflang_return_unconfirmed", "No se confirmó el retorno de algunas versiones localizadas", "international", {"targets": unconfirmed[:5]}, "Comprobar las páginas destino y las alternativas declaradas mediante HTML, HTTP o sitemap. La muestra no demuestra que todo el conjunto sea inválido.", certainty=EXTERNAL))
    for field, code, title, category in [
        ("title", "title_repeated", "Se repite el título en distintas URLs de la muestra", "metadata"),
        ("description", "description_repeated", "Se repite la descripción en distintas URLs de la muestra", "metadata"),
        ("main_text_hash", "content_repeated", "Coincide el texto principal extraído en varias URLs", "content"),
    ]:
        groups = defaultdict(list)
        for key, record, facts in pages:
            # Canonical alternatives, paginated pages and noindex URLs may intentionally repeat text.
            own = identity(record.url, record.url)
            targets = [target for target in facts.get("canonicals", []) if target]
            if not facts.get("html_analyzed") or facts.get("extraction_partial") or paginated(own) or facts.get("robots", {}).get("noindex") or (targets and any(target != own for target in targets)):
                continue
            value = compact(facts.get(field + "_key", facts.get(field, ""))).casefold()
            if value:
                groups[value].append((key, record.url))
        for members in groups.values():
            if len(members) > 1:
                for key, url in members:
                    additional[key].append(finding(code, title, category, {"other_urls": [other for _, other in members if other != url][:5]},
                        "Comprobar intención, equivalencia y contenido visible. La coincidencia no implica por sí sola una penalización ni obliga a canonicalizar estas páginas.", certainty=EXTERNAL if field == "main_text_hash" else OBSERVED))
    return additional


def fingerprint(record):
    data = dict(url=record.url, status=record.status_code, resource=record.resource, outcome=record.outcome,
        body=record.body, metadata=record.metadata, links=record.links, redirect_to=record.redirect_to)
    return hashlib.sha256(json.dumps(data, ensure_ascii=True, sort_keys=True).encode()).hexdigest()
