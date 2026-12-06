from contextlib import closing

from django.db import transaction
from django.utils import timezone

from crawler.policy import UnsafeURL, normalize
from crawler.process import CrawlError, crawl_events
from crawler.limits import response_limit
from .models import AuditJob, CrawlRecord


def run_crawl(guard, job, deadline, stop):
    # Lazy import avoids a cycle and keeps Scrapy/Twisted out of Django's web process.
    from .worker import StopJob, check_job, finish

    def checkpoint():
        guard.check()
        current = AuditJob.objects.get(pk=job.pk)
        check_job(current, deadline, stop)

    final = None
    with closing(crawl_events(job.domain, job.max_pages, checkpoint)) as events:
        for event in events:
            if event["event"] == "done":
                if event.get("failure"):
                    raise CrawlError(event["failure"])
                with transaction.atomic():
                    current = AuditJob.objects.select_for_update().get(pk=job.pk)
                    check_job(current, deadline, stop)
                    current.summary = {key: event.get(key) for key in ("discovered", "excluded_links", "blocked_robots", "limited", "reason")}
                    current.save(update_fields=["summary"])
                final = event
                continue
            with transaction.atomic():
                guard.check()
                current = AuditJob.objects.select_for_update().get(pk=job.pk)
                check_job(current, deadline, stop)
                if current.pages_processed >= current.max_pages:
                    raise StopJob(AuditJob.Status.LIMITED, "Se alcanzó el presupuesto de recursos del rastreo.")
                try:
                    url = normalize(event["url"], f"https://{job.domain}/", job.domain)
                    if url != event["url"] or event.get("kind") not in {"robots", "sitemap", "page"}:
                        raise UnsafeURL()
                    for field in ("source", "redirect_to"):
                        value = event.get(field, "")
                        if value and normalize(value, url, job.domain) != value:
                            raise UnsafeURL()
                    status = event.get("status")
                    if status is not None and (type(status) is not int or not 100 <= status <= 599):
                        raise UnsafeURL()
                    links = event.get("links", [])
                    body = event.get('body', '')
                    if not isinstance(links, list) or len(links) > 200 or not isinstance(body, str) or len(body.encode('utf-8')) > response_limit(event['kind']):
                        raise UnsafeURL()
                    if 'size_limit_bytes' in event and (type(event['size_limit_bytes']) is not int or event['size_limit_bytes'] != response_limit(event['kind'])):
                        raise UnsafeURL()
                    for link in links:
                        if normalize(link["url"], url, job.domain) != link["url"] or type(link.get("robots_allowed")) is not bool:
                            raise UnsafeURL()
                except (KeyError, TypeError, UnsafeURL):
                    raise CrawlError() from None
                record = CrawlRecord.objects.create(job=current, url=url, resource=event["kind"], source=event.get("source", ""),
                    status_code=event.get("status"), outcome=event["outcome"], redirect_to=event.get("redirect_to", ""),
                    content_type=event.get("content_type", ""), body_hash=event.get("body_hash", ""), body=event.get("body", ""), links=links,
                    metadata={key: event[key] for key in ("x_robots_tag", "http_link", "entries", "sitemap_kind", "truncated", "size_limit_bytes") if key in event})
                from diagnostics.services import save_page
                save_page(current, record)
                check_job(current, deadline, stop)
                current.pages_processed += 1
                current.items_processed += len(links)
                current.heartbeat_at = timezone.now()
                current.save(update_fields=["pages_processed", "items_processed", "heartbeat_at"])
            if event.get("status") in {403, 429}:
                raise CrawlError("http_blocked")
            if event.get('outcome') == 'body_too_large':
                raise CrawlError('body_too_large')
    if final is None:
        raise CrawlError()
    checkpoint()
    with transaction.atomic():
        current = AuditJob.objects.select_for_update().get(pk=job.pk)
        check_job(current, deadline, stop)
        from diagnostics.services import finalize
        finalize(current)
        check_job(current, deadline, stop)
    finish(guard, job.pk, AuditJob.Status.LIMITED if final.get("limited") else AuditJob.Status.SUCCEEDED,
        "Recorrido limitado por el presupuesto o la cobertura de enlaces." if final.get("limited") else
        "Se terminó el recorrido de las URLs descubiertas dentro del alcance permitido. Esto no confirma la indexación en Google.")
