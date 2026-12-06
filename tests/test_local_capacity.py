"""Opt-in bounded local measurements. Uses only Django's isolated test database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone as dt_timezone
import json
import math
import os
from pathlib import Path
import resource
import statistics
import time
from unittest import skipUnless
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, LiveServerTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from audits.models import AuditJob, CrawlRecord, Finding, PageDiagnostic
from workspace.models import Membership, Organization, Project


def distribution(values):
    ordered = sorted(values)
    return {"samples": len(values), "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(ordered[math.ceil(len(ordered) * .95) - 1], 3),
            "max_ms": round(ordered[-1], 3)}


@skipUnless(os.environ.get("SEO_LOCAL_BENCHMARK") == "1", "Medición local opcional: bash scripts/benchmark.sh")
@skipUnless(settings.DB_ENGINE == "postgresql", "La medición concurrente requiere PostgreSQL")
class LocalCapacityMeasurements(LiveServerTestCase):
    def test_bounded_local_capacity(self):
        # Never run against the application database, even under a custom test runner.
        self.assertEqual(connection.settings_dict["NAME"], settings.DATABASES["default"]["TEST"]["NAME"])
        user = get_user_model().objects.create_user(username="capacity-synthetic")
        org = Organization.objects.create(name="Synthetic capacity")
        Membership.objects.create(user=user, organization=org, role="admin")
        projects = Project.objects.bulk_create([
            Project(organization=org, name=f"Synthetic {i:03}", domain=f"synthetic-{i}.example") for i in range(60)])
        project = projects[0]
        jobs = AuditJob.objects.bulk_create([
            AuditJob(project=project, created_by=user, kind="crawl", domain=project.domain, status="succeeded",
                     source_connected_at=timezone.now(), finished_at=timezone.now(),
                     summary={"diagnostic": {"complete": True, "html_pages": 20}}) for _ in range(80)])
        source = jobs[0]
        records = CrawlRecord.objects.bulk_create([
            CrawlRecord(job=source, url=f"https://{project.domain}/productos/item-{i}/", resource="page",
                        outcome="received", status_code=200, body="<html><title>Synthetic</title></html>" * 1000,
                        body_hash="a" * 64) for i in range(20)])
        diagnostics = PageDiagnostic.objects.bulk_create([
            PageDiagnostic(job=source, record=record, engine_version="capacity-1", fingerprint="b" * 64,
                           facts={"html_analyzed": True, "title": "Synthetic", "h1_count": 1,
                                  "measurement_padding": "x" * 16384}) for record in records])
        Finding.objects.bulk_create([
            Finding(diagnostic=diagnostics[i % 20], code=f"synthetic_{i}", priority=("P1", "P2", "P3")[i % 3],
                    category="metadata", certainty="verified_by_tool", title="Synthetic observation",
                    recommendation="Synthetic recommendation", evidence={"sample": i}) for i in range(500)])
        routes = {"workspace": reverse("workspace"), "project": reverse("project", args=[project.pk]),
                  "jobs": reverse("audit_jobs", args=[project.pk]),
                  "diagnostics": reverse("audit_diagnostics", args=[project.pk, source.pk])}
        client = Client()
        client.force_login(user)
        metrics = {}
        for name, path in routes.items():
            self.assertEqual(client.get(path).status_code, 200)  # warm-up, not measured
            durations, queries, sizes = [], [], []
            for _ in range(8):
                with CaptureQueriesContext(connection) as captured:
                    started = time.perf_counter()
                    response = client.get(path)
                    durations.append((time.perf_counter() - started) * 1000)
                self.assertEqual(response.status_code, 200)
                queries.append(len(captured))
                sizes.append(len(response.content))
            metrics[name] = {**distribution(durations), "sql_queries_max": max(queries), "response_bytes_max": max(sizes)}
            self.assertLessEqual(max(queries), {"workspace": 6, "project": 8, "jobs": 6, "diagnostics": 9}[name])
        cookie = f"{settings.SESSION_COOKIE_NAME}={client.cookies[settings.SESSION_COOKIE_NAME].value}"

        def visitor(index):
            samples = []
            for _ in range(10):
                path = list(routes.values())[index % len(routes)]
                started = time.perf_counter()
                request = Request(self.live_server_url + path, headers={"Cookie": cookie})
                with urlopen(request, timeout=15) as response:
                    if response.status != 200:
                        raise AssertionError("Local HTTP measurement failed")
                    body = response.read()
                    if not body:
                        raise AssertionError("Empty local response")
                samples.append((time.perf_counter() - started) * 1000)
            return samples

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            concurrent = [sample for group in pool.map(visitor, range(4)) for sample in group]
        elapsed = time.perf_counter() - started
        from reporting.documents import render
        from reporting.pdf import export
        from reporting.services import snapshot_hash
        from reporting.snapshot import build
        snapshot = build(source)
        html = render(snapshot, snapshot_hash(snapshot), timezone.now())
        pdf, renderer = export(html, lambda: None)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertLessEqual(renderer["peak_rss_kib"], 512 * 1024)
        self.assertLessEqual(len(pdf), 8 * 1024 * 1024)
        report = {"version": 1, "measured_at": datetime.now(dt_timezone.utc).isoformat(),
                  "scope": "Synthetic isolated PostgreSQL database; local Django test HTTP server; no external providers or browser CWV",
                  "fixture": {"projects": 60, "jobs": 80, "pages": 20, "findings": 500},
                  "routes": metrics,
                  "concurrency": {**distribution(concurrent), "clients": 4, "requests": len(concurrent),
                                  "seconds": round(elapsed, 3), "requests_per_second": round(len(concurrent) / elapsed, 2), "errors": 0},
                  "pdf": {**renderer, "bytes": len(pdf), "html_bytes": len(html)},
                  "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  "limits": ["Small local workload; not a production capacity estimate.",
                             "Process RSS includes fixtures, test runner and threaded HTTP server; PDF RSS is a separate child.",
                             "Latency has no pass/fail threshold: depends on host load. PDF RSS budget is 512 MiB for this fixture."]}
        output = Path(os.environ["SEO_BENCHMARK_OUTPUT"])
        allowed = (settings.BASE_DIR / ".logs").resolve()
        self.assertEqual(output.resolve().parent, allowed)
        with output.open("x", encoding="utf-8") as target:
            os.chmod(output, 0o600)
            json.dump(report, target, indent=2, ensure_ascii=False)
        print(f"\nMedición guardada: .logs/{output.name}; 40 HTTP correctos, PDF real generado.")
