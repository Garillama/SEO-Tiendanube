"""Scoped local checks, not JSON-LD expansion, full Schema.org validation or a Google test."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import urlsplit

from .structured_vocabulary import schema_term, subclass, vocabulary

VERSION = "schema-local-1.0"
SNIPPET = "https://developers.google.com/search/docs/appearance/structured-data/product-snippet?hl=es"
MERCHANT = "https://developers.google.com/search/docs/appearance/structured-data/merchant-listing?hl=es"


def scalar(value):
    return value.get("literal") if isinstance(value, dict) and "literal" in value else value


def values(node, name):
    return [scalar(value) for value in node["properties"].get(name, []) if value is not None]


def related(node, name, inventory):
    return [inventory.nodes[value["ref"]] for value in values(node, name) if isinstance(value, dict) and value.get("ref") in inventory.nodes]


def text_value(node, name):
    return next((value for value in values(node, name) if isinstance(value, str) and value.strip()), "")


def amount(value):
    value = scalar(value)
    if type(value) in {int, float}:
        value = str(value)
    if not isinstance(value, str) or len(value) > 100 or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value.strip()):
        return None
    try:
        result = Decimal(value.strip())
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def active_price(offer, inventory):
    direct = values(offer, "price")
    if direct:
        return direct, values(offer, "priceCurrency"), False
    specifications = related(offer, "priceSpecification", inventory)
    if len(specifications) == 1 and not values(specifications[0], "priceType") and not values(specifications[0], "validForMemberTier"):
        return values(specifications[0], "price"), values(specifications[0], "priceCurrency"), False
    return [], [], bool(values(offer, "priceSpecification"))


def evaluate(inventory, page):
    from .engine import EXTERNAL, OBSERVED, compact, finding, identity
    index, metadata = vocabulary()
    issues = {}
    def note(code, title, example, priority="P3", certainty=OBSERVED, recommendation=None):
        if code not in issues:
            issues[code] = finding(code, title, "structured", {"instances": [], "count": 0},
                recommendation or "Revisar la fuente del marcado y su contexto antes de modificarla. No añadir datos comerciales sin respaldo.", priority=priority, certainty=certainty)
        issues[code]["evidence"]["count"] += 1
        if len(issues[code]["evidence"]["instances"]) < 5:
            issues[code]["evidence"]["instances"].append(example)
    for block in inventory.blocks:
        if block["status"] == "invalid_json":
            note("schema_json_invalid", "Un bloque JSON-LD no se pudo interpretar como JSON", {key: block[key] for key in ("index", "line", "column")}, "P2",
                recommendation="Corregir la serialización en la fuente. La ubicación corresponde al bloque capturado; no se ejecutó una prueba de Google.")
        elif block["status"] == "duplicate_keys":
            note("schema_duplicate_keys", "Hay claves repetidas dentro de un objeto JSON", {"block": block["index"], "paths": block["duplicates"]}, "P2",
                recommendation="Resolver las claves repetidas en la fuente. Se registran aparte de la sintaxis y no se interpretó ese bloque usando solo el último valor.")
        elif block["status"] in {"limited", "unsupported_root"}:
            note("schema_reading_limited", "La lectura de un bloque alcanzó un límite o una estructura no soportada", {"block": block["index"], "status": block["status"]}, certainty=EXTERNAL)
    nodes = list(inventory.nodes.values())
    for node in nodes:
        if not node["supported"]:
            continue
        unknown_types = [value for value in node["types"] if value not in index["classes"] and value not in index["members"] and ":" not in value]
        if unknown_types:
            note("schema_unknown_type", "Hay tipos no encontrados en la copia local de Schema.org", {"id": node["id"], "types": unknown_types[:5], "snapshot": metadata["captured_on"]})
        unknown_properties = [name for name in node["properties"] if name not in index["properties"] and ":" not in name]
        if unknown_properties:
            note("schema_unknown_property", "Hay propiedades no encontradas en la copia local del vocabulario", {"id": node["id"], "properties": unknown_properties[:5], "snapshot": metadata["captured_on"]})
        for brand in related(node, "brand", inventory):
            if brand["types"] and not subclass(brand["types"], "Brand") and not subclass(brand["types"], "Organization"):
                note("schema_brand_range", "Conviene revisar el tipo usado para brand", {"id": node["id"], "types": brand["types"], "expected": index["properties"].get("brand")}, certainty=EXTERNAL,
                    recommendation="Schema.org espera Brand u Organization. Un tipo poco específico no es un error de sintaxis JSON; revisar el significado y la fuente.")
        if subclass(node["types"], "AggregateOffer"):
            low, high = values(node, "lowPrice"), values(node, "highPrice")
            if len(low) == len(high) == 1 and amount(low[0]) is not None and amount(high[0]) is not None and amount(low[0]) > amount(high[0]):
                note("schema_offer_range", "El rango de AggregateOffer declara un máximo menor al mínimo", {"id": node["id"], "low": str(low[0])[:100], "high": str(high[0])[:100]}, "P2")
        if subclass(node["types"], "Offer"):
            prices, currencies, complex_price = active_price(node, inventory)
            unique = {amount(value) for value in prices if amount(value) is not None}
            if len(unique) > 1 and len(set(str(value) for value in currencies)) <= 1:
                note("schema_offer_conflict", "La misma identidad de oferta declara varios precios activos", {"id": node["id"], "prices": [str(value)[:100] for value in prices[:5]]}, "P2", EXTERNAL,
                    "Comprobar si es la misma oferta, moneda y condición. Se conservan las declaraciones originales; no se elige un precio ni se altera la tienda.")
            for availability in values(node, "availability"):
                if isinstance(availability, str):
                    term = schema_term(availability)
                    if term not in index["members"] or "ItemAvailability" not in index["members"][term]:
                        note("schema_availability_review", "No se reconoció el valor como ItemAvailability en la copia local", {"id": node["id"], "value": availability[:200]}, certainty=EXTERNAL)
    own = identity(page["url"], page["url"])
    def on_page(node):
        candidates = [text_value(node, "url")]
        if not node["id"].startswith("_:"):
            candidates.append(node["id"])
        return any(value and identity(value, own) == own for value in candidates)
    collection = any(subclass(node["types"], "CollectionPage") and on_page(node) for node in nodes)
    explicit = []
    for node in nodes:
        if subclass(node["types"], "WebPage") and on_page(node):
            explicit.extend(related(node, "mainEntity", inventory))
    candidates = [node for node in explicit if subclass(node["types"], "Product")]
    basis = "WebPage.mainEntity"
    if not candidates:
        candidates = [node for node in nodes if subclass(node["types"], "Product") and on_page(node)]
        basis = "identidad o URL de la página"
    groups = [node for node in candidates if subclass(node["types"], "ProductGroup")]
    if groups:
        candidates = groups
    # A related card is never selected merely because it is the first Product.
    if not candidates and re.fullmatch(r"/productos/[^/]+/?", urlsplit(own).path):
        h1s = [heading["text"] for heading in page.get("headings", []) if heading["level"] == 1 and heading["text"]]
        if len(h1s) == 1:
            candidates = [node for node in nodes if subclass(node["types"], "Product") and compact(text_value(node, "name")).casefold() == compact(h1s[0]).casefold()]
            basis = "ruta PDP y nombre coincidente con el H1 capturado"
    candidates = list({node["key"]: node for node in candidates}.values())
    primary = candidates[0] if len(candidates) == 1 and not collection else None
    profiles = []
    if primary and primary["supported"] and not inventory.partial:
        h1s = [heading["text"] for heading in page.get("headings", []) if heading["level"] == 1 and heading["text"]]
        name = text_value(primary, "name")
        if name and len(h1s) == 1 and compact(name).casefold() != compact(h1s[0]).casefold():
            note("schema_name_context", "El nombre de la entidad principal difiere del H1 capturado", {"entity": primary["id"], "name": name[:300], "h1": h1s[0][:300]}, certainty=EXTERNAL,
                recommendation="Comprobar identidad, variante, idioma y texto visible. No se exige igualdad literal ni un nivel de encabezado para los nombres de producto.")
        if subclass(primary["types"], "ProductGroup"):
            missing = [] if name else ["ProductGroup.name"]
            issues_group = []
            allowed = {"color", "size", "suggestedAge", "suggestedGender", "material", "pattern"}
            for value in values(primary, "variesBy"):
                target = inventory.nodes.get(value.get("ref")) if isinstance(value, dict) else None
                term = schema_term(target["id"] if target else value)
                if term not in allowed:
                    issues_group.append("variesBy no coincide con la lista de propiedades de Google comprobada")
            source = "https://developers.google.com/search/docs/appearance/structured-data/product-variants?hl=es"
            profiles.append(dict(profile="ProductGroup", status="required_subset_not_met" if missing or issues_group else "requires_review", missing=missing, issues=issues_group[:5],
                checked=["name", "variesBy cuando está presente", "Identidad del grupo y relaciones hasVariant/isVariantOf"], source=source))
            if missing or issues_group:
                note("schema_google_group_subset", "Conviene revisar campos básicos del grupo de variantes para Google", {"entity": primary["id"], "profile": "ProductGroup", "missing": missing, "issues": issues_group[:5], "source": source}, "P2", EXTERNAL)
        elif "Product" not in primary["types"]:
            profiles.append(dict(profile="Tipo específico de producto", status="requires_review", missing=[], issues=[],
                checked=["No se asume que Google reconozca automáticamente todo subtipo de Product"], source=SNIPPET))
        else:
            for profile, source in [("Fragmentos de producto", SNIPPET), ("Fichas de comerciantes", MERCHANT)]:
                missing, errors, review = [], [], False
                if not name:
                    (errors if values(primary, "name") else missing).append("Product.name sin texto comprobable" if values(primary, "name") else "Product.name")
                offer_values = values(primary, "offers")
                offers = related(primary, "offers", inventory)
                if profile == "Fragmentos de producto":
                    if not any(values(primary, key) for key in ("offers", "review", "aggregateRating")):
                        missing.append("Product.offers o review o aggregateRating")
                else:
                    if not any((isinstance(value, str) and value.strip()) or (isinstance(value, dict) and value.get("ref")) for value in values(primary, "image")):
                        missing.append("Product.image")
                    if not offer_values:
                        missing.append("Product.offers (Offer)")
                if offer_values and not offers:
                    review = True  # External @id can be a valid reference outside this capture.
                for offer in offers:
                    aggregate = subclass(offer["types"], "AggregateOffer")
                    if profile == "Fichas de comerciantes" and aggregate:
                        errors.append("AggregateOffer no satisface la comprobación de Offer para esta experiencia")
                        continue
                    if aggregate:
                        prices, currencies, complex_price = values(offer, "lowPrice"), values(offer, "priceCurrency"), False
                    elif subclass(offer["types"], "Offer"):
                        prices, currencies, complex_price = active_price(offer, inventory)
                    else:
                        review = True
                        continue
                    if complex_price:
                        review = True
                        continue
                    review |= len(prices) > 1 or len(currencies) > 1
                    if not prices:
                        missing.append("AggregateOffer.lowPrice" if aggregate else "Offer.price o priceSpecification.price")
                    elif any(amount(value) is None or amount(value) < 0 for value in prices):
                        errors.append("Precio sin formato numérico no negativo comprobable")
                    elif profile == "Fichas de comerciantes" and any(amount(value) <= 0 for value in prices):
                        errors.append("El precio de esta experiencia debe ser superior a cero")
                    required_currency = aggregate or profile == "Fichas de comerciantes"
                    if required_currency and not currencies:
                        missing.append("priceCurrency")
                    elif currencies and any(not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value) for value in currencies):
                        errors.append("priceCurrency no tiene el formato de tres letras mayúsculas; no se validó todo ISO 4217")
                status = "required_subset_not_met" if missing or errors else "requires_review" if review else "checked_subset_only"
                profiles.append(dict(profile=profile, source=source, status=status, missing=missing[:10], issues=errors[:10],
                    checked=["name", "image solo en fichas de comerciantes", "offers y alternativa review/aggregateRating", "precio activo básico", "formato de moneda; sin catálogo ISO completo"]))
                if missing or errors:
                    note("schema_google_subset", "Hay requisitos básicos por revisar para una experiencia de producto de Google", {"entity": primary["id"], "profile": profile, "missing": missing[:5], "issues": errors[:5], "source": source}, "P2", EXTERNAL,
                        "Revisar la experiencia indicada y validar en la herramienta de Google. Esta comprobación parcial no acredita elegibilidad ni autoriza inventar precios, reseñas o políticas.")
    edges, entities = [], []
    preview_properties = {"name", "url", "sku", "price", "priceCurrency", "availability", "lowPrice", "highPrice", "productGroupID", "variesBy"}
    for node in nodes:
        attributes = {}
        outgoing = []
        for name, entries in node["properties"].items():
            if name in preview_properties:
                attributes[name] = [str(scalar(value))[:250] for value in entries[:5] if not isinstance(value, dict) or "literal" in value]
            for value in entries:
                if isinstance(value, dict) and "ref" in value:
                    target = inventory.nodes.get(value["ref"])
                    relation = dict(source=node["key"], source_id=node["id"], property=name[:100], target=target["id"] if target else inventory.reference_ids.get(value["ref"], value["ref"]), resolved=bool(target))
                    edges.append(relation)
                    outgoing.append(relation)
        entities.append(dict(key=node["key"], id=node["id"], graph=node["graph"], types=node["types"],
            property_names=list(node["properties"])[:50], attributes=attributes, sources=node["sources"][:5],
            relationships=outgoing[:50],
            context_supported=node["supported"], main=bool(primary and primary["key"] == node["key"])))
    unsupported_contexts = sum(not node["supported"] for node in nodes)
    syntax_errors = sum(block["status"] == "invalid_json" for block in inventory.blocks)
    for block in inventory.blocks:
        block["status_label"] = {"parsed": "JSON leído", "duplicate_keys": "Claves repetidas", "invalid_json": "JSON no interpretable", "limited": "Lectura limitada", "unsupported_root": "Estructura no interpretada"}.get(block["status"], "Sin lectura")
    output = dict(version=VERSION, scope="received_html", blocks=inventory.blocks, entities=entities,
        relationships=edges[:1000], limited=inventory.partial or len(edges) > 1000,
        blocks_count=len(inventory.blocks), entities_count=len(nodes), relationships_count=len(edges),
        microdata_items=inventory.microdata_count, rdfa_items_detected=inventory.rdfa_count,
        unsupported_contexts=unsupported_contexts, primary_id=primary["id"] if primary else None,
        primary_basis=basis if primary else "no identificada de forma única", collection_context=collection,
        profiles=profiles, vocabulary={key: metadata[key] for key in ("captured_on", "source_sha256", "index_sha256", "official_release")},
        layers={"json_syntax": "errors_observed" if syntax_errors else "no_errors_in_parsed_blocks" if any(block["status"] == "parsed" for block in inventory.blocks) else "not_assessed",
            "jsonld_expansion": "not_performed", "vocabulary": "partial_local_checks",
            "page_consistency": "limited_identity_and_text", "commercial_consistency": "not_verified",
            "google": "partial_profile_checks" if profiles else "not_assessed",
            "rich_results_test": "not_run", "search_console": "not_connected"})
    return output, list(issues.values())
