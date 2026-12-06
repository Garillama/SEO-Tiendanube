"""Shared download and capture limits in bytes; compressed bodies are bounded too."""
MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_SITEMAP_BYTES = 8 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024


def response_limit(kind):
    return {'page': MAX_HTML_BYTES, 'sitemap': MAX_SITEMAP_BYTES, 'robots': MAX_ROBOTS_BYTES}[kind]
