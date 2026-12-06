from datetime import timedelta
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audits.models import AuditJob, AuditPage, CrawlRecord, Finding, PageDiagnostic
from audits.services import enqueue_diagnosis
from audits.worker import claim_next, run_job, worker_lock
from diagnostics.engine import EXTERNAL, analyze, corpus, directives, fingerprint, identity, paginated
from diagnostics.services import finalize, save_page
from tests.test_audits import AuditFixture, KEY

ROOT = "https://shop.example.com/"


def record(body, url=ROOT, **kwargs):
    return SimpleNamespace(body=body, url=url, status_code=200, resource="page", outcome="received", redirect_to="",
        content_type="text/html; charset=utf-8", metadata=kwargs.get("metadata", {}), links=[])


def healthy(url=ROOT, title="Producto de prueba", extra_head="", content="<h1>Producto de prueba</h1><h2>Detalles</h2><p>Contenido específico.</p>"):
    return f'<html><head><title>{title}</title><meta name="description" content="Descripción útil de esta página"><link rel="canonical" href="{url}">{extra_head}</head><body><header><h2>Menú</h2></header><main>{content}</main></body></html>'


class DiagnosticEngineTests(SimpleTestCase):
    def codes(self, value):
        return {item["code"] for item in analyze(value)[1]}

    def test_good_html_is_not_penalized_for_long_text_multiple_h1_or_empty_alt(self):
        html = healthy(title="Título descriptivo " * 10, content='<h1>Primero</h1><h1>Segundo</h1><h2>Detalles</h2><img src="/deco.svg" alt=""><img role="presentation" src="/icon.svg">')
        facts, findings = analyze(record(html))
        self.assertEqual(findings, [])
        self.assertEqual(facts["h1_count"], 2)
        self.assertEqual(facts["images"]["empty_alt"], 1)
        self.assertFalse(facts["indexation_verified"])

    def test_absence_is_scoped_to_received_html_and_needs_render_verification(self):
        facts, findings = analyze(record("<html><body><p>Página</p></body></html>"))
        selected = {value["code"]: value for value in findings}
        for code in ["title_missing", "description_missing", "canonical_not_observed", "h1_not_observed"]:
            self.assertEqual(selected[code]["certainty"], EXTERNAL)
        self.assertEqual(facts["layer"], "received_html")

    def test_navigation_before_h1_is_not_a_heading_order_error(self):
        self.assertNotIn("heading_levels_review", self.codes(record(healthy())))
        codes = self.codes(record(healthy(content="<h1>Tema</h1><h3>Detalle</h3><h2>Otra sección</h2>")))
        self.assertIn("heading_levels_review", codes)

    def test_hidden_template_and_script_contents_are_not_counted_as_headings_or_images(self):
        content = '<h1>Principal</h1><template><img src="x"><h1>Plantilla</h1></template><script>"<img><h1>JS</h1>"</script>'
        facts, findings = analyze(record(healthy(content=content)))
        self.assertEqual(facts["h1_count"], 1)
        self.assertEqual(facts["images"]["count"], 0)

    def test_missing_alt_is_distinct_from_empty_alt_and_not_a_claim_of_aa_compliance(self):
        facts, findings = analyze(record(healthy(content='<h1>Producto</h1><img src="/producto.webp"><img src="/decorativo.svg" alt="">')))
        item = next(value for value in findings if value["code"] == "image_alt_missing")
        self.assertEqual(item["evidence"]["count"], 1)
        self.assertEqual(item["certainty"], EXTERNAL)

    def test_relative_and_http_header_canonicals_are_valid_sources(self):
        value = record(healthy().replace(f'href="{ROOT}"', 'href="/"'))
        self.assertNotIn("canonical_invalid", self.codes(value))
        value.body = healthy().replace(f'<link rel="canonical" href="{ROOT}">', "")
        value.metadata = {"http_link": [f'<{ROOT}>; rel="canonical"']}
        self.assertNotIn("canonical_not_observed", self.codes(value))

    def test_conflicting_canonicals_are_observed_without_claiming_googles_choice(self):
        codes = self.codes(record(healthy(extra_head='<link rel="canonical" href="/otra/">')))
        self.assertIn("canonical_conflict", codes)
        self.assertNotIn("canonical_conflict", self.codes(record(healthy(extra_head=f'<link rel="canonical" href="{ROOT}">'))))

    def test_google_robots_scope_and_restrictive_directives_are_respected(self):
        self.assertFalse(directives([], ["bingbot: noindex, nofollow"])["noindex"])
        self.assertTrue(directives(["index", "noindex"], [])["noindex"])
        self.assertTrue(directives([], ["googlebot: NoIndex", "otherbot: follow"])["noindex"])
        self.assertTrue(directives(["none"], [])["nofollow"])
        self.assertFalse(directives([], ["max-snippet: 50"])["noindex"])

    def test_pagination_to_first_page_is_reviewed_but_its_repeated_titles_are_allowed(self):
        url = ROOT + "coleccion/?page=2"
        value = record(healthy(url=ROOT + "coleccion/"), url=url)
        self.assertIn("pagination_canonical_first", self.codes(value))
        self.assertTrue(paginated(ROOT + "page/10/"))
        facts, _ = analyze(value)
        first = record(healthy(), url=ROOT)
        first_facts, _ = analyze(first)
        self.assertFalse(any(item["code"] == "title_repeated" for values in corpus([(1, value, facts), (2, first, first_facts)]).values() for item in values))

    def test_duplicate_comparison_excludes_declared_alternatives(self):
        a = record(healthy())
        b = record(healthy(url=ROOT), url=ROOT + "alternativa/")
        values = corpus([(1, a, analyze(a)[0]), (2, b, analyze(b)[0])])
        self.assertFalse(any(value["code"].endswith("repeated") for group in values.values() for value in group))
        b.body = healthy(url=b.url)
        values = corpus([(1, a, analyze(a)[0]), (2, b, analyze(b)[0])])
        self.assertIn("title_repeated", {value["code"] for value in values[1]})

    def test_only_captured_error_targets_become_broken_links(self):
        value = record(healthy(content='<h1>Producto</h1><a href="/roto/">Roto</a><a href="/no-consultado/">Otro</a>'))
        broken = record("", url=ROOT + "roto/")
        broken.status_code = 404
        values = corpus([(1, value, analyze(value)[0]), (2, broken, analyze(broken)[0])])
        item = next(value for value in values[1] if value["code"] == "internal_broken_links")
        self.assertEqual(item["evidence"]["targets"], [{"url": ROOT + "roto/", "status": 404}])

    def test_placeholder_link_and_hreflang_checks_do_not_request_destinations(self):
        value = record(healthy(extra_head='<link rel="alternate" hreflang="en" href="/english/">', content='<h1>Producto</h1><a href="{url}">Compartir</a>'))
        facts, findings = analyze(value)
        self.assertIn("link_placeholder", {item["code"] for item in findings})
        rows = corpus([(1, value, facts)])
        self.assertEqual(next(item for item in rows[1] if item["code"] == "hreflang_return_unconfirmed")["certainty"], EXTERNAL)

    def test_inert_dtd_and_external_entities_cannot_expand_into_facts(self):
        body = '<!DOCTYPE html [<!ENTITY test SYSTEM "file:///etc/hostname">]>' + healthy(content="<h1>&test;</h1>")
        facts, _ = analyze(record(body))
        self.assertIn("&test;", facts["headings"][-1]["text"])

    def test_input_fingerprint_changes_when_evidence_changes(self):
        value = record(healthy())
        initial = fingerprint(value)
        value.body += "<!-- changed capture -->"
        self.assertNotEqual(initial, fingerprint(value))

    def test_extraction_limits_are_reported_without_turning_length_into_an_seo_error(self):
        value = record(healthy(title="L" * 1200))
        facts, findings = analyze(value)
        self.assertTrue(facts["extraction_partial"])
        self.assertEqual(len(facts["title"]), 1000)
        self.assertEqual(facts["title_characters"], 1200)
        self.assertFalse(any("long" in item["code"] or "length" in item["code"] for item in findings))

    def test_relation_tokens_accept_whitespace_and_parser_errors_keep_evidence_inert(self):
        value = record(healthy().replace('rel="canonical"', 'rel="\tCANONICAL\n"'))
        self.assertNotIn("canonical_not_observed", self.codes(value))
        from lxml import etree
        with patch("diagnostics.engine.etree.fromstring", side_effect=etree.ParserError("test-only parser failure")):
            facts, findings = analyze(value)
        self.assertFalse(facts["html_analyzed"])
        self.assertTrue(facts["extraction_partial"])
        self.assertIn("html_unparsed", {item["code"] for item in findings})


@skipUnless(settings.DB_ENGINE == "postgresql", "La ejecución de diagnósticos requiere PostgreSQL")
@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class DiagnosticJobTests(AuditFixture):
    def source(self, status="succeeded"):
        job = self.create_job()
        job.kind = "crawl"
        job.status = status
        job.finished_at = timezone.now()
        job.save()
        page = CrawlRecord.objects.create(job=job, url=ROOT, resource="page", status_code=200, outcome="received", body=healthy())
        return job, page

    def execute(self, job):
        with worker_lock() as guard:
            run_job(guard, claim_next(guard))
        job.refresh_from_db()

    def test_saved_diagnosis_has_no_network_or_dependency_on_current_connection(self):
        source, page = self.source()
        self.store.delete()
        job, created = enqueue_diagnosis(self.editor, self.project.pk, source.pk)
        with patch("crawler.process.subprocess.Popen") as child, patch("tiendanube.providers.TiendanubeClient.read") as provider:
            self.execute(job)
        child.assert_not_called()
        provider.assert_not_called()
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.diagnostics.count(), 1)
        self.assertTrue(job.summary["diagnostic"]["complete"])
        self.assertEqual(job.diagnostics.get().record_id, page.pk)

    def test_readers_and_foreign_users_cannot_request_reanalysis(self):
        source, _ = self.source()
        for user in [self.viewer, self.other]:
            self.client.force_login(user)
            response = self.client.post(reverse("audit_diagnose_saved", args=[self.project.pk, source.pk]))
            self.assertIn(response.status_code, [403, 404])
        self.assertEqual(AuditJob.objects.count(), 1)

    def test_duplicate_requests_and_mutations_keep_existing_queue_contract(self):
        source, _ = self.source()
        job, _ = enqueue_diagnosis(self.editor, self.project.pk, source.pk)
        other, created = enqueue_diagnosis(self.admin, self.project.pk, source.pk)
        self.assertEqual(job.pk, other.pk)
        self.assertFalse(created)
        self.client.force_login(self.admin)
        url = reverse("audit_diagnose_saved", args=[self.project.pk, source.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(url).status_code, 403)

    def test_new_crawl_saves_diagnostics_and_keeps_finding_provenance(self):
        job = self.create_job()
        job.kind = "crawl"
        job.save()
        def events(*args):
            yield dict(event="page", url="https://tienda.example/", kind="page", status=200, outcome="received", body='<html><body><img src="x"></body></html>')
            yield dict(event="done", limited=True, failure="", discovered=10, excluded_links=0, blocked_robots=0, reason="finished")
        with patch("audits.crawl_worker.crawl_events", side_effect=events):
            self.execute(job)
        self.assertEqual(job.status, "limited")
        finding = Finding.objects.get(diagnostic__job=job, code="image_alt_missing")
        self.assertEqual(finding.diagnostic.record.job_id, job.pk)
        self.assertEqual(len(finding.diagnostic.fingerprint), 64)

    def test_diagnostic_view_is_scoped_paginated_filtered_and_does_not_parse_on_get(self):
        source, page = self.source()
        page.body = '<html><body><img src="&lt;script&gt;unsafe()&lt;/script&gt;"></body></html>'
        page.save()
        save_page(source, page)
        self.client.force_login(self.viewer)
        url = reverse("audit_diagnostics", args=[self.project.pk, source.pk])
        with patch("diagnostics.services.analyze") as parser:
            response = self.client.get(url, {"priority": "P2"})
        parser.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(item.priority == "P2" for item in response.context["findings"]))
        self.assertNotContains(response, "<script>unsafe()")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_cancelled_source_keeps_partial_coverage_in_reanalysis(self):
        source, page = self.source("cancelled")
        job, _ = enqueue_diagnosis(self.admin, self.project.pk, source.pk)
        self.execute(job)
        self.assertEqual(job.status, "limited")
        self.assertEqual(job.status_label, 'Diagnóstico de muestra parcial')
        self.assertTrue(job.summary["diagnostic"]["complete"])

    def test_reanalysis_preserves_previous_diagnostics_and_original_capture(self):
        source, page = self.source()
        initial = save_page(source, page)
        job, _ = enqueue_diagnosis(self.admin, self.project.pk, source.pk)
        self.execute(job)
        repeated = job.diagnostics.get()
        self.assertNotEqual(initial.pk, repeated.pk)
        self.assertEqual(initial.fingerprint, repeated.fingerprint)
        self.assertTrue(PageDiagnostic.objects.filter(pk=initial.pk).exists())
        page.refresh_from_db()
        self.assertEqual(page.body, healthy())

    def test_revoked_editor_cannot_run_a_previously_queued_diagnosis(self):
        source, page = self.source()
        job, _ = enqueue_diagnosis(self.editor, self.project.pk, source.pk)
        from workspace.models import ProjectAccess
        ProjectAccess.objects.filter(project=self.project, membership__user=self.editor).update(role="viewer")
        with patch("diagnostics.services.analyze") as parser:
            self.execute(job)
        parser.assert_not_called()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.diagnostics.count(), 0)

    def test_corrupt_cross_organization_diagnostic_rows_are_not_exposed(self):
        from workspace.models import Project
        source, page = self.source()
        foreign_project = Project.objects.create(organization=self.foreign, name="Foreign")
        foreign_job = AuditJob.objects.create(project=foreign_project, source_connected_at=timezone.now(), domain="other.example.com")
        foreign_record = CrawlRecord.objects.create(job=foreign_job, url="https://other.example.com/private/", resource="page", outcome="received")
        corrupt = PageDiagnostic.objects.create(job=source, record=foreign_record, engine_version="test", fingerprint="x" * 64, facts={})
        Finding.objects.create(diagnostic=corrupt, code="foreign", priority="P1", category="technical", certainty="verified_by_tool", title="Never disclose foreign evidence", evidence={})
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("audit_diagnostics", args=[self.project.pk, source.pk]))
        self.assertNotContains(response, "Never disclose foreign evidence")
        self.assertNotContains(response, "other.example.com")
        self.assertEqual(response.context["totals"]["total"], 0)

    def test_catalog_differences_are_review_items_with_snapshot_dates(self):
        catalog = self.create_job()
        catalog.status = "succeeded"
        catalog.finished_at = timezone.now() - timedelta(minutes=10)
        catalog.save()
        AuditPage.objects.create(job=catalog, resource="products", number=1, language="es", items=[dict(handle="producto", seo_title="Título del catálogo", seo_description="")])
        source, page = self.source()
        page.url = f"https://{source.domain}/productos/producto/"
        page.save()
        save_page(source, page)
        # Source and catalog are from the same connection, domain and captured identity.
        source.domain = catalog.domain
        source.save()
        finalize(source)
        finding = Finding.objects.get(diagnostic__job=source, code="catalog_title_difference")
        self.assertEqual(finding.certainty, EXTERNAL)
        self.assertEqual(finding.evidence["catalog_job"], str(catalog.pk))
        self.assertFalse(Finding.objects.filter(diagnostic__job=source, code="catalog_description_difference").exists())
