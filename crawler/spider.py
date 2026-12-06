from collections import deque
import hashlib
import math
import re
import time

import scrapy
from scrapy import signals
from scrapy.exceptions import DownloadCancelledError, IgnoreRequest
from scrapy.robotstxt import ProtegoRobotParser
from scrapy.http import HtmlResponse

from .documents import MAX_DISCOVERED, MAX_LINKS, sitemap_document
from .limits import response_limit
from .policy import UnsafeURL, normalize
from .resolver import BLOCKED_HOSTS

USER_AGENT = "CodefySEO/0.1 (+https://github.com/Garillama/SEO-Tiendanube)"


class ScopeMiddleware:
    def process_request(self, request, spider=None):
        spider = spider or self.crawler.spider
        if request.method != "GET" or normalize(request.url, spider.root, spider.domain) != request.url:
            raise IgnoreRequest("Scope rejected")

    @classmethod
    def from_crawler(cls, crawler):
        instance = cls()
        instance.crawler = crawler
        return instance


class StoreSpider(scrapy.Spider):
    name = "codefy_store"

    def __init__(self, domain, budget, emit, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.domain, self.budget, self.emit = domain, int(budget), emit
        self.root = f"https://{domain}/"
        self.pending = deque()
        self.seen = set()
        self.count = 0
        self.robots = None
        self.delay = 1.0
        self.last_request = 0.0
        self.limited = False
        self.failure_reason = ""
        self.excluded_links = 0
        self.blocked_robots = 0

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        crawler.signals.connect(spider.handle_error, signal=signals.spider_error)
        return spider

    def handle_error(self, failure, response, spider):
        self.failure_reason = "process_failed"

    async def start(self):
        self.enqueue(self.root + "robots.txt", "robots", "", ())
        request = self.next_request()
        if request:
            yield request

    def enqueue(self, url, kind, source, chain=(), *, front=False):
        try:
            url = normalize(url, self.root, self.domain)
        except UnsafeURL:
            self.excluded_links += 1
            return
        if url in self.seen:
            return
        if len(self.seen) >= MAX_DISCOVERED:
            self.limited = True
            return
        self.seen.add(url)
        entry = (url, kind, source, chain)
        (self.pending.appendleft if front else self.pending.append)(entry)

    def next_request(self):
        if self.failure_reason:
            return None
        while self.pending and self.count < self.budget:
            url, kind, source, chain = self.pending.popleft()
            self.count += 1
            if kind != "robots" and self.robots is not None and not self.robots.allowed(url, USER_AGENT):
                self.blocked_robots += 1
                self.emit({"event": "page", "url": url, "kind": kind, "source": source, "outcome": "blocked_robots", "status": None})
                continue
            pause = self.delay - (time.monotonic() - self.last_request)
            if pause > 0:
                time.sleep(pause)
            self.last_request = time.monotonic()
            return scrapy.Request(url, callback=self.parse_response, errback=self.request_failed,
                meta={"kind": kind, "source": source, "chain": chain, "handle_httpstatus_all": True,
                      "download_maxsize": response_limit(kind)}, dont_filter=True)
        if self.pending:
            self.limited = True
        return None

    def parse_response(self, response):
        kind = response.meta["kind"]
        event = {"event": "page", "url": response.url, "kind": kind, "source": response.meta["source"],
            "status": response.status, "outcome": "received", "content_type": response.headers.get("Content-Type", b"").decode("latin1")[:200],
            "body_hash": hashlib.sha256(response.body).hexdigest()}
        follow = None
        if response.status in {403, 429}:
            event["outcome"] = "http_blocked"
            self.failure_reason = "http_blocked"
        elif len(response.body) > response_limit(kind):
            event['outcome'] = 'body_too_large'
            event['size_limit_bytes'] = response_limit(kind)
            self.limited = True
        elif response.status in {301, 302, 303, 307, 308}:
            try:
                target = normalize(response.headers.get("Location", b"").decode("utf-8"), response.url, self.domain)
                chain = (*response.meta["chain"], response.url)
                event["redirect_to"] = target
                if target in chain:
                    event["outcome"] = "redirect_loop"
                elif len(chain) > 5:
                    event["outcome"] = "redirect_limit"
                else:
                    follow = (target, kind, response.url, chain)
            except (UnsafeURL, UnicodeError):
                event["outcome"] = "redirect_excluded"
            if kind == "robots" and not follow:
                self.failure_reason = "robots_unavailable"
        elif kind == "robots":
            if response.status in {404, 410}:
                self.robots = ProtegoRobotParser.from_crawler(self.crawler, b"")
                event["outcome"] = "robots_absent"
            elif (200 <= response.status < 300 and not response.body.decode("utf-8", errors="replace").lstrip("\ufeff \t\r\n").startswith(("<", "{", "["))
                    and "text/html" not in event["content_type"].lower()):
                self.robots = ProtegoRobotParser.from_crawler(self.crawler, response.body)
                event["body"] = response.body.decode("utf-8", errors="replace")
                delay = self.robots.crawl_delay(USER_AGENT)
                if delay is not None and math.isfinite(delay):
                    self.delay = max(1.0, delay)
            else:
                self.failure_reason = "robots_unavailable"
            if self.robots is not None:
                self.enqueue(self.root, "page", response.url)
                self.enqueue(self.root + "sitemap.xml", "sitemap", response.url)
                for sitemap in list(self.robots.sitemaps())[:20]:
                    self.enqueue(sitemap, "sitemap", response.url)
        elif kind == "sitemap" and 200 <= response.status < 300:
            try:
                map_kind, locations, truncated = sitemap_document(response.body)
                event["sitemap_kind"] = map_kind
                event["entries"] = len(locations)
                event["truncated"] = truncated or len(locations) > MAX_LINKS
                self.limited |= event["truncated"]
                references = []
                for url in locations:
                    self.enqueue(url, "sitemap" if map_kind == "sitemapindex" else "page", response.url)
                    if len(references) < MAX_LINKS:
                        try:
                            target = normalize(url, response.url, self.domain)
                            references.append({"url": target, "robots_allowed": self.robots.allowed(target, USER_AGENT)})
                        except UnsafeURL:
                            pass
                event["links"] = references
            except (ValueError, OSError, EOFError):
                event["outcome"] = "invalid_sitemap"
        elif kind == "page" and 200 <= response.status < 300 and isinstance(response, HtmlResponse):
            if len(response.text.encode('utf-8')) > response_limit(kind):
                event.update(outcome='body_too_large', size_limit_bytes=response_limit(kind))
                self.limited = True
                self.emit(event)
                request = self.next_request()
                if request:
                    yield request
                return
            event["body"] = response.text
            event["x_robots_tag"] = [value.decode("latin1")[:1000] for value in response.headers.getlist("X-Robots-Tag")[:10]]
            event["http_link"] = [value.decode("latin1")[:4000] for value in response.headers.getlist("Link")[:10]]
            links = []
            hrefs = response.css("a[href]::attr(href)").getall()
            if len(hrefs) > MAX_LINKS:
                event["truncated"] = True
                self.limited = True
            for href in hrefs[:MAX_LINKS]:
                try:
                    target = normalize(response.urljoin(href), response.url, self.domain)
                except (ValueError, UnicodeError):
                    self.excluded_links += 1
                    continue
                allowed = self.robots.allowed(target, USER_AGENT)
                links.append({"url": target, "robots_allowed": allowed})
                self.enqueue(target, "page", response.url)
            event["links"] = links
        self.emit(event)
        if follow:
            self.enqueue(*follow, front=True)
        request = self.next_request()
        if request:
            yield request

    def request_failed(self, failure):
        request = failure.request
        reason = "blocked_destination" if self.domain in BLOCKED_HOSTS else "download_failed"
        observed_status = None
        # Scrapy 2.20 raises IgnoreRequest on decompression limits and
        # DownloadCancelledError for advertised download size. Do not persist its message.
        if reason != 'blocked_destination':
            message = str(failure.value)
            if failure.check(IgnoreRequest):
                match = re.match(r'Ignored response <([1-5][0-9]{2}) ', message)
                if match:
                    observed_status = int(match[1])
            if (failure.check(IgnoreRequest) and 'exceeded DOWNLOAD_MAXSIZE' in message) or (
                failure.check(DownloadCancelledError) and 'larger than download max size' in message
            ):
                reason = 'body_too_large'
            if observed_status in {403, 429}:
                reason = 'http_blocked'
        self.emit({"event": "page", "url": request.url, "kind": request.meta["kind"], "source": request.meta["source"],
            "status": observed_status, "outcome": reason,
            **({'size_limit_bytes': response_limit(request.meta['kind'])} if reason == 'body_too_large' else {})})
        if reason == 'body_too_large' and observed_status is not None and 200 <= observed_status < 300:
            # Keep the per-resource limit and its finding, without retrying that URL.
            self.limited = True
            return self.next_request()
        # Unknown status, blocks and network/destination failures remain fail-closed.
        self.failure_reason = reason

    def closed(self, reason):
        if reason != "finished" and not self.failure_reason:
            self.failure_reason = "process_failed"
        self.emit({"event": "done", "limited": self.limited, "failure": self.failure_reason,
            "discovered": len(self.seen), "excluded_links": self.excluded_links,
            "blocked_robots": self.blocked_robots, "reason": reason}, acknowledge=False)
