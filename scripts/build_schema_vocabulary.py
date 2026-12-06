"""Build a local term index from an operator-supplied official Schema.org JSON-LD snapshot.

No network access: updating the source is an explicit maintainer operation.
The derived data retains Schema.org's CC BY-SA 3.0 attribution, separately from application code.
"""
import argparse
import hashlib
import json
from pathlib import Path


def values(value):
    return value if isinstance(value, list) else [value] if value is not None else []


def term(value):
    if isinstance(value, dict):
        value = value.get("@id", "")
    return value.removeprefix("schema:") if isinstance(value, str) and value.startswith("schema:") else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--captured-on", required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent.parent / "diagnostics/data")
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if len(raw) > 8 * 1024 * 1024:
        raise SystemExit("Source exceeds 8 MiB")
    graph = json.loads(raw)["@graph"]
    classes, properties, members = {}, {}, {}
    for node in graph:
        name = term(node.get("@id"))
        if not name:
            continue
        types = values(node.get("@type"))
        if "rdfs:Class" in types:
            classes[name] = [result for value in values(node.get("rdfs:subClassOf")) if (result := term(value))]
        elif "rdf:Property" in types:
            properties[name] = [result for value in values(node.get("schema:rangeIncludes")) if (result := term(value))]
        else:
            members[name] = [result for value in types if (result := term(value))]
    index = json.dumps(dict(classes=classes, properties=properties, members=members), sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"
    metadata = {
        "source_url": "https://schema.org/version/latest/schemaorg-current-https.jsonld",
        "captured_on": args.captured_on, "source_sha256": hashlib.sha256(raw).hexdigest(),
        "index_sha256": hashlib.sha256(index).hexdigest(), "official_release": None,
        "classes": len(classes), "properties": len(properties), "members": len(members),
        "license": "CC-BY-SA-3.0", "attribution": "Schema.org sponsors; derived term and hierarchy index by Codefy.",
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "schemaorg-index.json").write_bytes(index)
    (args.output / "schemaorg-index.meta.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({key: metadata[key] for key in ("captured_on", "classes", "properties", "members", "index_sha256")}))


if __name__ == "__main__":
    main()
