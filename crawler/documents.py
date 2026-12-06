import gzip
from io import BytesIO
import re
import xml.etree.ElementTree as ET
import zlib
from .limits import MAX_SITEMAP_BYTES

MAX_BODY = MAX_SITEMAP_BYTES
MAX_LINKS = 200
MAX_DISCOVERED = 2000


def sitemap_document(body):
    if body.startswith(b"\x1f\x8b"):
        try:
            with gzip.GzipFile(fileobj=BytesIO(body)) as archive:
                body = archive.read(MAX_BODY + 1)
        except (OSError, EOFError, zlib.error):
            raise ValueError("invalid compressed sitemap") from None
    if len(body) > MAX_BODY:
        raise ValueError("sitemap too large")
    text = body.decode("utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("DTD and entities not accepted")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("invalid sitemap XML") from None
    kind = root.tag.split("}")[-1]
    if kind not in {"urlset", "sitemapindex"}:
        raise ValueError("unsupported sitemap")
    locations = []
    for entry in root:
        for node in entry:
            if node.tag.split("}")[-1] == "loc" and node.text:
                locations.append(node.text.strip())
                if len(locations) > MAX_DISCOVERED:
                    return kind, locations[:MAX_DISCOVERED], True
    return kind, locations, False
