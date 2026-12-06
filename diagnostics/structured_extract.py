"""Bounded inventory of common JSON-LD and nested microdata. Not a JSON-LD expander."""
import hashlib
import json
import math
from urllib.parse import urljoin

from .structured_vocabulary import schema_term

MAX_ENTITIES, MAX_VALUES, MAX_DEPTH = 200, 5000, 32
MAX_BLOCK, MAX_TOTAL = 256 * 1024, 512 * 1024
SCHEMA_CONTEXTS = {"https://schema.org", "https://schema.org/", "http://schema.org", "http://schema.org/"}


class Limited(ValueError):
    pass


class Pairs(list):
    pass


class NonJSONConstant(ValueError):
    pass


def json_document(raw):
    duplicates, visits = [], 0
    def reject_constant(value):
        raise NonJSONConstant()
    def convert(value, path="$", depth=0):
        nonlocal visits
        visits += 1
        if depth > MAX_DEPTH or visits > MAX_VALUES:
            raise Limited()
        if isinstance(value, Pairs):
            output = {}
            for key, child in value:
                if key in output:
                    duplicates.append((path + "." + key)[:200])
                output[key] = convert(child, path + "." + key, depth + 1)
            return output
        if isinstance(value, list):
            return [convert(child, f"{path}[{index}]", depth + 1) for index, child in enumerate(value)]
        if isinstance(value, float) and not math.isfinite(value):
            raise Limited()
        return value
    return convert(json.loads(raw, object_pairs_hook=Pairs, parse_constant=reject_constant)), duplicates


def context(value, inherited, base):
    if value is None:
        return inherited, base
    if isinstance(value, str):
        return value in SCHEMA_CONTEXTS, base
    if isinstance(value, list):
        results = [context(part, inherited, base) for part in value]
        return bool(results) and all(part[0] for part in results), base
    if isinstance(value, dict):
        allowed = {"@vocab", "@base", "@language", "schema"}
        # An official context URL may omit '/', but an inline @vocab is an IRI prefix.
        vocabularies = {"https://schema.org/", "http://schema.org/"}
        vocab_supported = inherited
        if "@vocab" in value:
            vocab_supported = isinstance(value["@vocab"], str) and value["@vocab"] in vocabularies
        supported = not (set(value) - allowed) and vocab_supported
        if "schema" in value and (not isinstance(value["schema"], str) or value["schema"] not in vocabularies):
            supported = False
        new_base = urljoin(base, value["@base"]) if isinstance(value.get("@base"), str) else base
        return supported, new_base
    return False, base


class Inventory:
    def __init__(self, url):
        self.url, self.nodes, self.blocks = url, {}, []
        self.partial, self.visits, self.references = False, 0, []
        self.reference_ids = {}
        self.microdata_count, self.rdfa_count = 0, 0

    def iri(self, value, base):
        if not isinstance(value, str) or len(value) > 2048:
            raise Limited()
        return value if value.startswith("_:") else urljoin(base, value)

    def key(self, identifier, graph, source, anonymous=False):
        # Named graphs and blank-node document scopes must not be merged accidentally.
        parts = [graph, source["block"] if identifier.startswith("_:") else None, identifier, source["path"] if anonymous else None]
        return hashlib.sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()

    def node(self, identifier, graph, source, supported, anonymous=False):
        key = self.key(identifier, graph, source, anonymous)
        self.reference_ids[key] = identifier
        if key not in self.nodes:
            if len(self.nodes) >= MAX_ENTITIES:
                raise Limited()
            self.nodes[key] = dict(key=key, id=identifier, graph=graph, types=[], properties={}, sources=[], supported=supported)
        result = self.nodes[key]
        source = {**source, "path": source["path"][:500]}
        if source not in result["sources"]:
            result["sources"].append(source)
        result["supported"] = result["supported"] and supported
        return result

    def walk(self, value, source, supported=False, base=None, graph="", depth=0):
        self.visits += 1
        if self.visits > MAX_VALUES or depth > MAX_DEPTH:
            raise Limited()
        base = base or self.url
        if isinstance(value, list):
            return [self.walk(child, {**source, "path": f'{source["path"]}[{index}]'}, supported, base, graph, depth + 1) for index, child in enumerate(value)]
        if not isinstance(value, dict):
            if isinstance(value, str) and len(value) > 1000:
                return {"literal": value[:1000], "truncated": True}
            return value
        supported, base = (False, base) if "@context" in value and value["@context"] is None else context(value.get("@context"), supported, base)
        if "@value" in value:
            return {"literal": str(value["@value"])[:1000], "language": str(value.get("@language", ""))[:50]}
        for wrapper in ("@list", "@set"):
            if wrapper in value:
                return self.walk(value[wrapper], source, supported, base, graph, depth + 1)
        identifier = self.iri(value["@id"], base) if "@id" in value else f'_:b{source["block"]}_' + hashlib.sha256(source["path"].encode()).hexdigest()
        properties = {key: child for key, child in value.items() if not key.startswith("@")}
        if set(value) <= {"@id", "@context"} and "@id" in value:
            key = self.key(identifier, graph, source)
            self.reference_ids[key] = identifier
            self.references.append(dict(target=key, id=identifier, source=source))
            return {"ref": key}
        result = None
        if properties or "@type" in value:
            result = self.node(identifier, graph, source, supported, anonymous="@id" not in value)
            types = value.get("@type", [])
            for typename in types if isinstance(types, list) else [types]:
                if isinstance(typename, str):
                    normalized = (schema_term(typename) if supported or not typename.startswith("schema:") else None) or (typename if supported else self.iri(typename, base))
                    if normalized not in result["types"]:
                        result["types"].append(normalized[:300])
            if len(properties) > 100:
                self.partial = True
            for name, child in list(properties.items())[:100]:
                if len(name) > 2048:
                    raise Limited()
                name = (schema_term(name) if supported or not name.startswith("schema:") else None) or name
                converted = self.walk(child, {**source, "path": source["path"] + "." + name}, supported, base, graph, depth + 1)
                values = converted if isinstance(converted, list) else [converted]
                collection = result["properties"].setdefault(name, [])
                for item in values:
                    if item not in collection:
                        collection.append(item)
        if "@graph" in value:
            child_graph = identifier if "@id" in value else graph
            self.walk(value["@graph"], {**source, "path": source["path"] + ".@graph"}, supported, base, child_graph, depth + 1)
        # Unsupported keywords require a real JSON-LD processor; inventory is conservative.
        if any(key.startswith("@") and key not in {"@context", "@id", "@type", "@graph"} for key in value):
            self.partial = True
        return {"ref": result["key"]} if result else None


def extract(tree, url):
    inventory = Inventory(url)
    scripts = [node for node in tree.iter("script") if node.get("type", "").split(";", 1)[0].strip().lower() == "application/ld+json" and not any(parent.tag in {"template", "noscript"} for parent in node.iterancestors())]
    total = 0
    inventory.partial = len(scripts) > 20
    for index, script in enumerate(scripts[:20], 1):
        raw = script.text or ""
        size = len(raw.encode("utf-8"))
        total += size
        block = dict(index=index, format="jsonld", source=tree.getroottree().getpath(script), sha256=hashlib.sha256(raw.encode()).hexdigest(), status="not_parsed")
        inventory.blocks.append(block)
        if size > MAX_BLOCK or total > MAX_TOTAL:
            block["status"], inventory.partial = "limited", True
            continue
        try:
            document, duplicates = json_document(raw)
            block["status"] = "duplicate_keys" if duplicates else "parsed"
            block["duplicates"] = duplicates[:10]
            if duplicates:
                inventory.partial = True
                continue
            if not isinstance(document, (dict, list)):
                block["status"], inventory.partial = "unsupported_root", True
                continue
            inventory.walk(document, {"format": "jsonld", "block": index, "path": "$"})
        except json.JSONDecodeError as error:
            block.update(status="invalid_json", line=error.lineno, column=error.colno)
            inventory.partial = True
        except NonJSONConstant:
            block.update(status="invalid_json", line=None, column=None, reason="nonfinite_literal")
            inventory.partial = True
        except (Limited, RecursionError, ValueError):
            block["status"], inventory.partial = "limited", True
    scopes = tree.xpath("//*[@itemscope][not(ancestor::template) and not(ancestor::script)]")
    inventory.microdata_count = len(scopes)
    inventory.rdfa_count = len(tree.xpath("//*[@typeof]"))
    inventory.partial |= len(scopes) > MAX_ENTITIES
    keys = {}
    for index, scope in enumerate(scopes[:MAX_ENTITIES], 1):
        source = {"format": "microdata", "block": "m" + str(index), "path": tree.getroottree().getpath(scope)}
        types = scope.get("itemtype", "").split()
        supported = bool(types) and all(value.startswith(("https://schema.org/", "http://schema.org/")) for value in types)
        identifier = urljoin(url, scope.get("itemid")) if scope.get("itemid") else f"_:m{index}"
        try:
            if len(identifier) > 2048:
                raise Limited()
            node = inventory.node(identifier, "", source, supported, anonymous=not scope.get("itemid"))
        except Limited:
            inventory.partial = True
            break
        keys[scope] = node["key"]
        node["types"] = list(dict.fromkeys([*node["types"], *[(schema_term(value) if value.startswith(("https://schema.org/", "http://schema.org/")) else None) or value for value in types]]))
        if scope.get("itemref"):
            inventory.partial = True
    for scope, key in keys.items():
        if inventory.visits > MAX_VALUES:
            break
        node = inventory.nodes[key]
        for descendant in scope.iterdescendants():
            if not isinstance(descendant.tag, str) or not descendant.get("itemprop"):
                continue
            closest = next((parent for parent in descendant.iterancestors() if "itemscope" in parent.attrib), None)
            if closest is not scope:
                continue
            if "itemscope" in descendant.attrib:
                value = {"ref": keys[descendant]} if descendant in keys else None
            elif descendant.tag == "meta":
                value = descendant.get("content", "")
            elif descendant.tag in {"a", "link", "area", "img", "audio", "video", "source", "iframe", "embed", "track"}:
                raw = descendant.get("href", descendant.get("src", ""))
                value = urljoin(url, raw) if raw else ""
            elif descendant.tag in {"data", "meter", "time"}:
                value = descendant.get("datetime", descendant.get("value", ""))
            else:
                value = " ".join(" ".join(descendant.itertext()).split())
            if isinstance(value, str) and len(value) > 1000:
                value = {"literal": value[:1000], "truncated": True}
            for name in descendant.get("itemprop").split()[:20]:
                name = (schema_term(name) if name.startswith(("http://schema.org/", "https://schema.org/")) else None) or name
                values = node["properties"].setdefault(name, [])
                if value not in values:
                    values.append(value)
            inventory.visits += 1
            if inventory.visits > MAX_VALUES:
                inventory.partial = True
                break
    return inventory
