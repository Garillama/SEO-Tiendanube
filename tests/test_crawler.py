import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from unittest import skipUnless

from django.test import SimpleTestCase, override_settings
from django.conf import settings
from twisted.internet.address import IPv4Address, IPv6Address

from audits.models import AuditJob, CrawlRecord
from audits.services import enqueue
from audits.worker import claim_next, run_job, worker_lock
from crawler.documents import sitemap_document
from crawler.policy import UnsafeURL, domain_name, normalize, public_address
from crawler.resolver import BLOCKED_HOSTS, PublicReceiver
from tests.test_audits import AuditFixture, KEY


class CrawlPolicyTests(SimpleTestCase):
    def test_scope_rejects_private_literals_credentials_ports_schemes_and_sensitive_routes(self):
        invalid = ["http://shop.example.com/", "https://127.0.0.1/", "https://shop.example.com:8000/", "https://user:secret@shop.example.com/",
            "https://other.example.com/", "file:///etc/passwd", "data:text/plain,a", "//169.254.169.254/", "/checkout/", "/%63heckout/", "/%2563heckout/",
            "/search/?q=perfume", "/?access_token=secret", "/?email=private@example.com", "/?page=2&page=3", "/?page=0", "/imagen.webp", "/bad%0d%0apath"]
        for url in invalid:
            with self.subTest(url=url), self.assertRaises(UnsafeURL):
                normalize(url, "https://shop.example.com/", "shop.example.com")

    def test_normalization_preserves_pagination_without_inventing_canonicals(self):
        self.assertEqual(normalize("/coleccion/?page=2#lista", "https://shop.example.com/", "shop.example.com"), "https://shop.example.com/coleccion/?page=2")
        self.assertEqual(normalize("/recuperación/", "https://shop.example.com/", "shop.example.com"), "https://shop.example.com/recuperaci%C3%B3n/")
        for domain in ["localhost", "127.0.0.1", "internal.local", "a.test", "foo.com.", "foo..com", "2130706433"]:
            with self.assertRaises(UnsafeURL):
                domain_name(domain)

    def test_ip_policy_blocks_private_reserved_multicast_and_ipv6_tunnels(self):
        for ip in ["127.0.0.1", "10.0.0.1", "169.254.169.254", "100.100.100.200", "192.168.1.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "invalid"]:
            self.assertFalse(public_address(ip), ip)
        self.assertTrue(public_address("8.8.8.8"))
        self.assertTrue(public_address("2606:4700:4700::1111"))

    def test_dns_receiver_does_not_release_even_public_addresses_from_a_mixed_answer(self):
        class Receiver:
            def __init__(self): self.addresses, self.completed = [], False
            def resolutionBegan(self, resolution): pass
            def addressResolved(self, address): self.addresses.append(address)
            def resolutionComplete(self): self.completed = True
        receiver = Receiver()
        wrapped = PublicReceiver(receiver, "mixed.example.com")
        wrapped.resolutionBegan(None)
        wrapped.addressResolved(IPv4Address("TCP", "8.8.8.8", 443))
        self.assertEqual(receiver.addresses, [])
        wrapped.addressResolved(IPv6Address("TCP", "::1", 443))
        wrapped.resolutionComplete()
        self.assertEqual(receiver.addresses, [])
        self.assertTrue(receiver.completed)
        self.assertIn("mixed.example.com", BLOCKED_HOSTS)

    def test_sitemaps_support_indexes_and_bounded_gzip_and_reject_entities(self):
        xml = b'<sitemapindex><sitemap><loc>https://shop.example.com/map.xml</loc></sitemap></sitemapindex>'
        kind, urls, partial = sitemap_document(gzip.compress(xml))
        self.assertEqual(kind, "sitemapindex")
        self.assertEqual(len(urls), 1)
        self.assertFalse(partial)
        for body in [b'<!DOCTYPE foo [<!ENTITY x "expanded">]><urlset>&x;</urlset>', b'<html/>', b'<urlset><broken>', gzip.compress(b'x' * (8 * 1024 * 1024 + 1))]:
            with self.assertRaises((ValueError, OSError)):
                sitemap_document(body)

    def test_large_sitemap_reads_bounded_locations_and_rejects_over_eight_mib(self):
        xml = b'<urlset><!--' + b'x' * (5 * 1024 * 1024) + b'--><url><loc>https://shop.example.com/producto/</loc></url></urlset>'
        kind, urls, partial = sitemap_document(gzip.compress(xml))
        self.assertEqual(kind, 'urlset')
        self.assertEqual(urls, ['https://shop.example.com/producto/'])
        self.assertFalse(partial)
        with self.assertRaisesRegex(ValueError, 'sitemap too large'):
            sitemap_document(gzip.compress(b'<urlset><!--' + b'x' * (8 * 1024 * 1024) + b'--></urlset>'))
        many = b'<urlset>' + b''.join(b'<url><loc>https://shop.example.com/' + str(i).encode() + b'/</loc></url>' for i in range(2100)) + b'</urlset>'
        self.assertEqual(len(sitemap_document(many)[1]), 2000)
        self.assertTrue(sitemap_document(many)[2])


class ScrapyProcessTests(SimpleTestCase):
    def run_spider(self, scenario="normal", budget=20):
        command = [sys.executable, "-m", "tests.crawl_fixture", scenario, "--domain", "shop.example.com", "--budget", str(budget)]
        result = subprocess.run(command, input="continue\n" * 30, text=True, capture_output=True, timeout=35, cwd=Path(__file__).resolve().parent.parent)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(events[-1]["event"], "done")
        return events

    def test_real_scrapy_pipeline_handles_robots_sitemaps_and_redirects_without_network(self):
        events = self.run_spider()
        pages = events[:-1]
        self.assertEqual(pages[0]["kind"], "robots")
        self.assertTrue(any(page.get("outcome") == "blocked_robots" for page in pages))
        self.assertTrue(any(page.get("redirect_to") == "https://shop.example.com/final/" for page in pages))
        self.assertTrue(any(page.get("sitemap_kind") == "urlset" for page in pages))
        self.assertTrue(any(page["url"].endswith("/privado/permitido/") and page.get("status") == 200 for page in pages))
        self.assertFalse(events[-1]["failure"])
        self.assertFalse(events[-1]["limited"])

    def test_403_and_429_stop_before_more_requests(self):
        for scenario, code in [("forbidden", 403), ("rate_limit", 429), ('oversized_forbidden', 403), ('oversized_rate_limit', 429)]:
            events = self.run_spider(scenario)
            self.assertEqual(len(events), 3)
            self.assertEqual(events[-2]["status"], code)
            self.assertEqual(events[-1]["failure"], "http_blocked")

    def test_compressed_html_between_one_and_two_mib_is_received(self):
        events = self.run_spider('large_html', budget=2)
        page = events[1]
        self.assertEqual(page['outcome'], 'received')
        self.assertGreater(len(page['body'].encode('utf-8')), 1024 * 1024)
        self.assertLess(len(page['body'].encode('utf-8')), 2 * 1024 * 1024)
        self.assertFalse(events[-1]['failure'])

    def test_decompression_over_two_mib_keeps_size_error_and_continues_other_urls(self):
        events = self.run_spider('oversized_html')
        page = events[1]
        self.assertEqual(page['outcome'], 'body_too_large')
        self.assertEqual(page['size_limit_bytes'], 2 * 1024 * 1024)
        self.assertNotIn('body', page)
        self.assertFalse(events[-1]['failure'])
        self.assertTrue(events[-1]['limited'])
        self.assertTrue(any(event.get('kind') == 'sitemap' and event.get('outcome') == 'received' for event in events))
        self.assertEqual(sum(event.get('url') == 'https://shop.example.com/' for event in events), 1)

    def test_real_compression_pipeline_accepts_five_mib_sitemap(self):
        events = self.run_spider('large_sitemap', budget=3)
        sitemap = next(event for event in events if event.get('kind') == 'sitemap')
        self.assertEqual(sitemap['outcome'], 'received')
        self.assertEqual(sitemap['sitemap_kind'], 'urlset')
        self.assertEqual(sitemap['entries'], 1)
        self.assertNotIn('body', sitemap)
        self.assertFalse(events[-1]['failure'])

    def test_real_compression_pipeline_skips_sitemap_over_eight_mib_without_retry(self):
        events = self.run_spider('oversized_sitemap')
        sitemap = next(event for event in events if event.get('kind') == 'sitemap')
        self.assertEqual(sitemap['outcome'], 'body_too_large')
        self.assertEqual(sitemap['size_limit_bytes'], 8 * 1024 * 1024)
        self.assertFalse(events[-1]['failure'])
        self.assertTrue(events[-1]['limited'])
        self.assertTrue(any(event.get('url') == 'https://shop.example.com/final/' and event.get('status') == 200 for event in events))
        self.assertEqual(sum(event.get('url') == 'https://shop.example.com/sitemap.xml' for event in events), 1)

    def test_unavailable_robots_fails_closed_and_budget_is_explicitly_partial(self):
        events = self.run_spider("robots_error")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[-1]["failure"], "robots_unavailable")
        limited = self.run_spider(budget=2)
        self.assertEqual(len(limited[:-1]), 2)
        self.assertTrue(limited[-1]["limited"])

    def test_redirect_to_private_address_is_observed_but_never_followed(self):
        events = self.run_spider("redirect_private")
        self.assertTrue(any(page.get("outcome") == "redirect_excluded" for page in events))
        self.assertFalse(any("127.0.0.1" in page.get("url", "") for page in events))

    def test_actual_http_handler_uses_the_filtered_dns_answers(self):
        events = self.run_spider("dns_private")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["outcome"], "blocked_destination")
        self.assertIsNone(events[0]["status"])
        self.assertEqual(events[-1]["failure"], "blocked_destination")

    def test_html_instead_of_robots_does_not_open_the_rest_of_the_site(self):
        events = self.run_spider("robots_html")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[-1]["failure"], "robots_unavailable")


class CrawlBridgeTests(SimpleTestCase):
    def test_real_subprocess_streaming_and_acknowledgement_strip_secret_environment(self):
        from crawler.process import crawl_events
        original = subprocess.Popen
        environments = []
        def fixture(command, **kwargs):
            environments.append(kwargs["env"])
            command = [command[0], "-m", "tests.crawl_fixture", "normal", *command[3:]]
            return original(command, **kwargs)
        with patch.dict(os.environ, {"CLUSTOK_API_KEY": "secret-fixture", "HTTP_PROXY": "http://127.0.0.1:4444", "POSTGRES_PASSWORD": "fixture-password"}), patch("crawler.process.subprocess.Popen", side_effect=fixture):
            events = list(crawl_events("shop.example.com", 4, lambda: None))
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(len(events[:-1]), 4)
        self.assertTrue(events[-1]["limited"])
        for key in ["CLUSTOK_API_KEY", "HTTP_PROXY", "POSTGRES_PASSWORD", "DJANGO_SETTINGS_MODULE"]:
            self.assertNotIn(key, environments[0])

    def test_cancellation_terminates_a_child_waiting_to_fetch(self):
        from crawler.process import crawl_events
        original = subprocess.Popen
        children = []
        def fixture(command, **kwargs):
            child = original([command[0], "-m", "tests.crawl_fixture", "normal", *command[3:]], **kwargs)
            children.append(child)
            return child
        calls = 0
        def checkpoint():
            nonlocal calls
            calls += 1
            if calls >= 4:
                raise RuntimeError("test-cancel")
        with patch("crawler.process.subprocess.Popen", side_effect=fixture):
            with self.assertRaisesRegex(RuntimeError, "test-cancel"):
                list(crawl_events("shop.example.com", 4, checkpoint))
        self.assertIsNotNone(children[0].poll())


@skipUnless(settings.DB_ENGINE == "postgresql", "La cola requiere PostgreSQL")
@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class CrawlIntegrationTests(AuditFixture):
    def job(self):
        self.project.domain = "shop.example.com"
        self.project.save(update_fields=["domain"])
        self.store.checked_domain = self.project.domain
        self.store.save()
        return enqueue(self.admin, self.project.pk, 4, kind="crawl")[0]

    def events(self, domain, budget, checkpoint):
        checkpoint()
        yield {"event": "page", "url": "https://shop.example.com/", "kind": "page", "source": "", "status": 200, "outcome": "received",
            "body": '<html><script>unsafe()</script></html>', "links": [{"url": "https://shop.example.com/producto/", "robots_allowed": True}]}
        checkpoint()
        yield {"event": "done", "failure": "", "limited": True, "discovered": 6, "excluded_links": 1, "blocked_robots": 0, "reason": "finished"}

    def test_enqueue_is_network_free_and_crawl_uses_same_duplicate_gate(self):
        job = self.job()
        duplicate, created = enqueue(self.editor, self.project.pk, 4, kind="catalog")
        self.assertFalse(created)
        self.assertEqual(duplicate.pk, job.pk)
        self.assertEqual(duplicate.kind, "crawl")

    def test_worker_persists_provenance_without_rendering_the_saved_html(self):
        job = self.job()
        with worker_lock() as guard, patch("audits.crawl_worker.crawl_events", side_effect=self.events):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, "limited")
        self.assertEqual(job.pages_processed, 1)
        self.assertEqual(job.items_processed, 1)
        self.assertEqual(job.crawl_records.count(), 1)
        self.client.force_login(self.viewer)
        from django.urls import reverse
        response = self.client.get(reverse("audit_job", args=[self.project.pk, job.pk]))
        self.assertNotContains(response, "<script>unsafe()")
        self.assertContains(response, "https://shop.example.com/producto/")

    def test_cancel_discards_inflight_crawl_event(self):
        job = self.job()
        def cancelling(domain, budget, checkpoint):
            from audits.services import cancel
            cancel(self.editor, self.project.pk, job.pk)
            yield next(self.events(domain, budget, lambda: None))
        with worker_lock() as guard, patch("audits.crawl_worker.crawl_events", side_effect=cancelling):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        self.assertFalse(CrawlRecord.objects.filter(job=job).exists())

    def test_response_scope_is_checked_again_by_parent(self):
        job = self.job()
        def invalid(domain, budget, checkpoint):
            event = next(self.events(domain, budget, checkpoint))
            event["url"] = "https://127.0.0.1/"
            yield event
        with worker_lock() as guard, patch("audits.crawl_worker.crawl_events", side_effect=invalid):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertFalse(job.crawl_records.exists())

    def test_parent_accepts_and_diagnoses_html_between_one_and_two_mib(self):
        job = self.job()
        def events(domain, budget, checkpoint):
            yield {'event': 'page', 'url': 'https://shop.example.com/', 'kind': 'page', 'outcome': 'received', 'status': 200,
                   'body': '<html><title>Large</title><h1>Large</h1><!--' + 'x' * (1536 * 1024) + '--></html>', 'links': []}
            yield {'event': 'done', 'limited': False, 'discovered': 1}
        with worker_lock() as guard, patch('audits.crawl_worker.crawl_events', side_effect=events):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'succeeded', job.message)
        self.assertTrue(job.diagnostics.get().facts['html_analyzed'])

    def test_parent_measures_utf8_bytes_and_rejects_oversized_child_capture(self):
        job = self.job()
        def events(domain, budget, checkpoint):
            yield {'event': 'page', 'url': 'https://shop.example.com/', 'kind': 'page', 'outcome': 'received', 'status': 200,
                   'body': 'é' * (1024 * 1024 + 1), 'links': []}
        with worker_lock() as guard, patch('audits.crawl_worker.crawl_events', side_effect=events):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertFalse(job.crawl_records.exists())

    def test_size_failure_keeps_specific_evidence_and_message(self):
        job = self.job()
        def events(domain, budget, checkpoint):
            yield {'event': 'page', 'url': 'https://shop.example.com/', 'kind': 'page', 'outcome': 'body_too_large',
                   'status': None, 'size_limit_bytes': 2 * 1024 * 1024}
            yield {'event': 'done', 'limited': True, 'discovered': 1}
        with worker_lock() as guard, patch('audits.crawl_worker.crawl_events', side_effect=events):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'limited')
        self.assertIn('tamaño', job.message)
        self.assertEqual(job.crawl_records.get().metadata['size_limit_bytes'], 2 * 1024 * 1024)
        self.assertEqual(job.diagnostics.get().findings.get().code, 'capture_size_limit')
