from functools import lru_cache
import hashlib
import json
from pathlib import Path


def schema_term(value):
    if not isinstance(value, str):
        return None
    for prefix in ("https://schema.org/", "http://schema.org/", "schema:"):
        if value.startswith(prefix):
            return value[len(prefix):]
    return None


@lru_cache(maxsize=1)
def vocabulary():
    root = Path(__file__).resolve().parent / "data"
    body = (root / "schemaorg-index.json").read_bytes()
    metadata = json.loads((root / "schemaorg-index.meta.json").read_text())
    if hashlib.sha256(body).hexdigest() != metadata["index_sha256"]:
        raise ValueError("Schema.org index fingerprint mismatch")
    return json.loads(body), metadata


def subclass(types, target):
    index, _ = vocabulary()
    pending, seen = list(types), set()
    while pending:
        value = pending.pop()
        if value == target:
            return True
        if value not in seen:
            seen.add(value)
            pending.extend(index["classes"].get(value, []))
    return False
