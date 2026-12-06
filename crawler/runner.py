"""Private JSONL/ack protocol. This child has no Django, DB or store credentials."""
import argparse
import json
import sys

from scrapy.crawler import CrawlerProcess

from .policy import domain_name
from .limits import MAX_HTML_BYTES
from .spider import StoreSpider, USER_AGENT


def settings():
    return {
        "USER_AGENT": USER_AGENT, "ROBOTSTXT_OBEY": False,  # Explicit robots-first traversal in StoreSpider.
        "CONCURRENT_REQUESTS": 1, "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 15, "DOWNLOAD_MAXSIZE": MAX_HTML_BYTES,
        "RETRY_ENABLED": False, "REDIRECT_ENABLED": False, "METAREFRESH_ENABLED": False,
        "COOKIES_ENABLED": False, "HTTPPROXY_ENABLED": False, "COMPRESSION_ENABLED": True,
        "TWISTED_REACTOR_ENABLED": True, "TWISTED_DNS_RESOLVER": "crawler.resolver.PublicResolver",
        "DOWNLOADER_CLIENTCONTEXTFACTORY": "scrapy.core.downloader.contextfactory.BrowserLikeContextFactory",
        "DOWNLOAD_HANDLERS_BASE": {}, "DOWNLOAD_HANDLERS": {
            "http": "scrapy.core.downloader.handlers.http11.HTTP11DownloadHandler",
            "https": "scrapy.core.downloader.handlers.http11.HTTP11DownloadHandler",
        },
        "DOWNLOADER_MIDDLEWARES": {"crawler.spider.ScopeMiddleware": 50},
        "TELNETCONSOLE_ENABLED": False, "REMOTE_CONTROL_ENABLED": False,
        "LOG_ENABLED": False, "MEMUSAGE_ENABLED": False, "REACTOR_THREADPOOL_MAXSIZE": 2,
    }


def emit(event, acknowledge=True):
    sys.stdout.write(json.dumps(event, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    if acknowledge and sys.stdin.readline().strip() != "continue":
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--domain", required=True)
    parser.add_argument("--budget", type=int, required=True)
    args = parser.parse_args()
    domain = domain_name(args.domain)
    if not 2 <= args.budget <= 20:
        raise SystemExit(2)
    process = CrawlerProcess(settings(), install_root_handler=False)
    process.crawl(StoreSpider, domain=domain, budget=args.budget, emit=emit)
    process.start(install_signal_handlers=False)


if __name__ == "__main__":
    main()
