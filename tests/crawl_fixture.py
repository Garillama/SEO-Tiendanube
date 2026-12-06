"""Network-free Scrapy handler used only by tests, never selected by production settings."""
from scrapy.http import HtmlResponse, TextResponse

SCENARIO = "normal"


class FixtureHandler:
    @classmethod
    def from_crawler(cls, crawler):
        return cls()

    async def download_request(self, request):
        from urllib.parse import urlsplit
        path = urlsplit(request.url).path
        status, content_type = 200, "text/html; charset=utf-8"
        headers = {}
        if path == "/robots.txt":
            content_type = "text/plain"
            body = b"User-agent: *\nDisallow: /privado/\nAllow: /privado/permitido/\nSitemap: https://shop.example.com/mapa.xml\n"
            if SCENARIO == "robots_missing":
                status, body = 404, b"missing"
            if SCENARIO == "robots_error":
                status, body = 503, b"unavailable"
            if SCENARIO == "robots_html":
                content_type, body = "text/html", b"<html>Password screen</html>"
        elif path in {"/sitemap.xml", "/mapa.xml"}:
            content_type = "application/xml"
            body = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://shop.example.com/final/</loc></url></urlset>'
            if SCENARIO == "invalid_sitemap":
                body = b"<urlset><broken>"
            if SCENARIO in {'large_sitemap', 'oversized_sitemap'}:
                import gzip
                size = 5 * 1024 * 1024 if SCENARIO == 'large_sitemap' else 8 * 1024 * 1024 + 1
                body = b'<urlset><!--' + b'x' * size + b'--><url><loc>https://shop.example.com/final/</loc></url></urlset>'
                headers['Content-Encoding'] = 'gzip'
                body = gzip.compress(body)
        elif path == "/":
            body = b'<html><head><title>Tienda</title></head><body><a href="/viejo/">Viejo</a><a href="/privado/">Privado</a><a href="/privado/permitido/">Permitido</a><a href="/checkout/">Comprar</a><a href="https://other.example.com/">Externo</a><a href="/?token=secret">Token</a></body></html>'
            if SCENARIO in {'large_html', 'oversized_html', 'oversized_forbidden', 'oversized_rate_limit'}:
                import gzip
                size = 1536 * 1024 if SCENARIO == 'large_html' else 2 * 1024 * 1024 + 1
                body = b'<html><title>Large page</title><h1>Large</h1><!--' + b'x' * size + b'--></html>'
                headers['Content-Encoding'] = 'gzip'
                body = gzip.compress(body)
                if SCENARIO == 'oversized_forbidden':
                    status = 403
                elif SCENARIO == 'oversized_rate_limit':
                    status = 429
            if SCENARIO == "rate_limit":
                status = 429
            if SCENARIO == "forbidden":
                status = 403
            if SCENARIO in {"seo", "schema"}:
                body = b'<html><head><title>Tienda</title><meta name="description" content="Descripcion de prueba"><link rel="canonical" href="https://shop.example.com/"></head><body><main><h1>Tienda</h1><img src="/producto.webp"><a href="/roto/">Enlace roto</a><a href="/viejo/">Viejo</a></main></body></html>'
            if SCENARIO == "schema":
                import json
                root = "https://shop.example.com/"
                data = {"@context": "https://schema.org", "@graph": [
                    {"@type": "Organization", "@id": root + "#organization", "name": "Tienda"},
                    {"@type": "WebPage", "@id": root + "#webpage", "url": root, "mainEntity": {"@id": root + "#product"}},
                    {"@type": "Product", "@id": root + "#product", "url": root, "name": "Tienda", "image": root + "producto.webp", "brand": {"@id": root + "#brand"},
                     "offers": {"@type": "Offer", "@id": root + "#offer", "price": "$99.90", "priceCurrency": "MXN", "seller": {"@id": root + "#organization"}}},
                    {"@type": "Brand", "@id": root + "#brand", "name": "Marca de prueba"},
                ]}
                script = '<script type="application/ld+json">' + json.dumps(data) + '</script>'
                body = body.replace(b'</head>', script.encode() + b'</head>')
        elif path == "/viejo/":
            status, headers, body = 301, {"Location": "/final/"}, b""
            if SCENARIO == "redirect_private":
                headers = {"Location": "https://127.0.0.1/secret"}
        elif path in {"/final/", "/privado/permitido/"}:
            body = b"<html><title>Final</title><p>Contenido observado.</p></html>"
        elif path == "/privado/":
            raise AssertionError("robots-disallowed path reached the handler")
        elif path == "/roto/" and SCENARIO in {"seo", "schema"}:
            status, body = 404, b"not found"
        else:
            raise AssertionError("unexpected fixture URL")
        headers["Content-Type"] = content_type
        cls = HtmlResponse if content_type.startswith("text/html") else TextResponse
        return cls(request.url, status=status, headers=headers, body=body, request=request, encoding="utf-8")


def main():
    import sys
    from crawler import runner
    global SCENARIO
    SCENARIO = sys.argv.pop(1)
    original = runner.settings
    def fixture_settings():
        result = original()
        if SCENARIO == "dns_private":
            result["TWISTED_DNS_RESOLVER"] = "tests.crawl_fixture.PrivateAnswerResolver"
        else:
            result["DOWNLOAD_HANDLERS"] = {"http": "tests.crawl_fixture.FixtureHandler", "https": "tests.crawl_fixture.FixtureHandler"}
        return result
    runner.settings = fixture_settings
    # -m creates __main__; the handler loader imports the canonical module name.
    sys.modules["tests.crawl_fixture"] = sys.modules[__name__]
    runner.main()


from crawler.resolver import PublicResolver


class PrivateAnswerResolver(PublicResolver):
    @classmethod
    def from_crawler(cls, crawler, reactor):
        from scrapy.resolver import HostResolution
        from twisted.internet.address import IPv4Address
        instance = cls(reactor, 0)
        class PrivateDNS:
            def resolveHostName(self, receiver, hostname, portNumber=0, addressTypes=None, transportSemantics="TCP"):
                receiver.resolutionBegan(HostResolution(hostname))
                receiver.addressResolved(IPv4Address("TCP", "127.0.0.1", portNumber))
                receiver.resolutionComplete()
                return receiver
        instance.original_resolver = PrivateDNS()
        return instance


if __name__ == "__main__":
    main()
