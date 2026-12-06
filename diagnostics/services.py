"""Worker-only persistence. Reading the dashboard never parses or fetches a page."""
import re
from urllib.parse import unquote, urlsplit

from django.db import transaction
from django.utils import timezone

from audits.models import AuditJob, Finding, PageDiagnostic
from .engine import VERSION, analyze, compact, corpus, finding, fingerprint, EXTERNAL


def save_page(job, record):
    if record.job.project_id != job.project_id or (record.job_id != job.pk and record.job_id != job.source_job_id):
        raise ValueError("Inconsistent diagnostic source")
    facts, findings = analyze(record)
    diagnostic = PageDiagnostic.objects.create(job=job, record=record, facts=facts,
        engine_version=VERSION, fingerprint=fingerprint(record))
    Finding.objects.bulk_create([Finding(diagnostic=diagnostic, **value) for value in findings])
    return diagnostic


def compare_catalog(job, source, rows):
    catalog = AuditJob.objects.filter(project=job.project, kind=AuditJob.Kind.CATALOG, status=AuditJob.Status.SUCCEEDED,
        domain=source.domain, source_connection_id=source.source_connection_id, source_connected_at=source.source_connected_at,
        finished_at__lte=source.started_at or source.created_at).order_by("-finished_at", "-created_at").first() if source.source_connection_id else None
    if catalog is None:
        return None, 0
    products = {}
    for page in catalog.pages.filter(resource="products"):
        for item in page.items:
            products.setdefault(item.get("handle"), []).append(item)
    matched = 0
    for row in rows:
        parsed = urlsplit(row.record.url)
        match = re.fullmatch(r"/productos/([^/]+)/?", unquote(parsed.path))
        if parsed.hostname != source.domain or not match or parsed.query or not row.facts.get("html_analyzed") or row.facts.get("extraction_partial"):
            continue
        matches = products.get(match[1], [])
        if len(matches) != 1:
            continue
        item = matches[0]
        matched += 1
        for api_field, fact_field in [("seo_title", "title"), ("seo_description", "description")]:
            stored, received = compact(item.get(api_field)), compact(row.facts.get(fact_field))
            if stored and received and stored != received:
                value = finding(f"catalog_{fact_field}_difference", "El metadato recibido difiere del catálogo guardado", "metadata",
                    {"field": api_field, "catalog_value": stored[:1000], "html_value": received[:1000], "catalog_job": str(catalog.pk), "catalog_at": catalog.finished_at.isoformat()},
                    "Comparar las fechas y las reglas del tema, incluidos sufijos de marca y valores automáticos. Una diferencia no demuestra que el metadato esté mal.", certainty=EXTERNAL)
                Finding.objects.create(diagnostic=row, **value)
    return catalog, matched


def finalize(job, *, source=None):
    source = source or job
    rows = list(job.diagnostics.filter(record__job__project_id=job.project_id).select_related("record").defer("record__body"))
    values = [(row.pk, row.record, row.facts) for row in rows]
    additions = corpus(values)
    for row in rows:
        Finding.objects.bulk_create([Finding(diagnostic=row, **value) for value in additions.get(row.pk, [])])
    catalog, matched = compare_catalog(job, source, rows)
    job.refresh_from_db(fields=["summary"])
    job.summary["diagnostic"] = {
        "version": VERSION, "complete": True, "records": len(rows),
        "html_pages": sum(bool(row.facts.get("html_analyzed")) for row in rows),
        "partial_extractions": sum(bool(row.facts.get("extraction_partial")) for row in rows),
        "findings": Finding.objects.filter(diagnostic__job=job).count(),
        "source_job": str(source.pk), "catalog_job": str(catalog.pk) if catalog else None,
        "catalog_products_matched": matched,
        "structured_pages_checked": sum(bool(row.facts.get("structured_data")) for row in rows),
        "structured_entities": sum(row.facts.get("structured_data", {}).get("entities_count", 0) for row in rows),
    }
    job.save(update_fields=["summary"])


def run_saved(guard, job, deadline, stop):
    from audits.worker import check_job, finish
    guard.check()
    current = AuditJob.objects.get(pk=job.pk)
    check_job(current, deadline, stop)
    source = current.source_job
    records = source.crawl_records.order_by("collected_at", "id")
    total = records.count()
    for record in records[:job.max_pages].iterator(chunk_size=1):
        guard.check()
        with transaction.atomic():
            current = AuditJob.objects.select_for_update().get(pk=job.pk)
            check_job(current, deadline, stop)
            row = save_page(current, record)
            check_job(current, deadline, stop)
            current.pages_processed += 1
            current.items_processed += row.findings.count()
            current.heartbeat_at = timezone.now()
            current.save(update_fields=["pages_processed", "items_processed", "heartbeat_at"])
    with transaction.atomic():
        guard.check()
        current = AuditJob.objects.select_for_update().get(pk=job.pk)
        check_job(current, deadline, stop)
        finalize(current, source=source)
        check_job(current, deadline, stop)
    limited = total > job.max_pages or source.status != AuditJob.Status.SUCCEEDED
    finish(guard, job.pk, AuditJob.Status.LIMITED if limited else AuditJob.Status.SUCCEEDED,
        "Diagnóstico generado con las capturas guardadas. La muestra de origen es parcial." if limited else "Diagnóstico generado sin nuevas consultas a la tienda.")
