import json
from unittest import skipUnless
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audits.models import AuditJob, QueueState, WebQuality
from audits.services import enqueue as enqueue_audit
from audits.worker import claim_next, run_job, worker_lock
from quality.providers import ENDPOINT, pagespeed
from quality.results import MAX_REPORT, QualityError, project_result, target
from quality.services import enqueue, import_report
from reporting.snapshot import build
from workspace.models import Membership, Organization, Project, ProjectAccess


def lighthouse(url='https://public.example.com/producto/', device='mobile'):
    return {'requestedUrl': url, 'finalDisplayedUrl': url, 'fetchTime': '2026-12-06T12:00:00Z',
            'lighthouseVersion': '13.0.0', 'configSettings': {'formFactor': device, 'throttlingMethod': 'simulate'},
            'categories': {key: {'score': score, 'auditRefs': [{'id': audit}]}
                for key, score, audit in [('performance', .67, 'render-blocking-resources'), ('accessibility', .92, 'image-alt'),
                                         ('best-practices', 1, 'is-on-https'), ('seo', None, 'robots-txt')]},
            'audits': {'render-blocking-resources': {'title': 'Recursos que bloquean el renderizado', 'description': 'Revisar los recursos.',
                'score': .2, 'scoreDisplayMode': 'numeric', 'details': {'overallSavingsMs': 250, 'items': [
                    {'url': 'https://cdn.example.com/file.js?private=do-not-store', 'node': {'selector': 'img', 'snippet': '<script>UNTRUSTED</script>'}}]}},
                'image-alt': {'title': 'Comprobar imágenes', 'score': None, 'scoreDisplayMode': 'manual'},
                'is-on-https': {'title': 'HTTPS', 'score': 1, 'scoreDisplayMode': 'binary'},
                'robots-txt': {'title': 'Robots no evaluado', 'score': None, 'scoreDisplayMode': 'error'},
                'largest-contentful-paint': {'numericValue': 2700, 'numericUnit': 'millisecond'},
                'total-blocking-time': {'numericValue': 180, 'numericUnit': 'millisecond'},
                'cumulative-layout-shift': {'numericValue': .03, 'numericUnit': 'unitless'},
                'screenshot-thumbnails': {'details': {'data': 'RAW_SCREENSHOT_DO_NOT_STORE'}}}, 'runWarnings': ['Muestra de laboratorio.']}


class QualityProjectionTests(SimpleTestCase):
    def test_four_categories_missing_score_and_distinct_manual_errors(self):
        result = project_result(lighthouse(), 'https://public.example.com/producto/', 'public.example.com', 'mobile')
        self.assertEqual([row['score'] for row in result['categories']], [67, 92, 100, None])
        self.assertEqual(result['counts'], {'review': 1, 'manual': 1, 'error': 1, 'passed': 1, 'not_applicable': 0})
        self.assertEqual(result['metrics'][0]['display'], '2.70 s')
        self.assertTrue(any(row['label'] == 'TBT' for row in result['metrics']))
        self.assertFalse(any(row['label'] == 'INP' for row in result['metrics']))
        encoded = json.dumps(result)
        self.assertNotIn('RAW_SCREENSHOT_DO_NOT_STORE', encoded)
        self.assertNotIn('do-not-store', encoded)
        self.assertIn('https://cdn.example.com/file.js', encoded)
        self.assertEqual(result['field'], [])
        sample = lighthouse()
        sample['audits']['largest-contentful-paint']['numericUnit'] = 'second'
        incompatible = project_result(sample, sample['requestedUrl'], 'public.example.com')
        self.assertFalse(any(row['label'] == 'LCP' for row in incompatible['metrics']))

    def test_field_data_remains_separate_and_origin_scope_is_explicit(self):
        result = project_result({'lighthouseResult': lighthouse(), 'originLoadingExperience': {'id': 'https://public.example.com/',
            'metrics': {'INTERACTION_TO_NEXT_PAINT': {'percentile': 240, 'category': 'AVERAGE'}}}},
            'https://public.example.com/producto/', 'public.example.com')
        self.assertEqual(result['field'][0]['scope'], 'Origen devuelto por Google')
        self.assertEqual(result['field'][0]['metrics'][0]['percentile_raw'], 240)

    def test_foreign_urls_private_targets_runtime_errors_and_wrong_device_are_rejected(self):
        for url in ['http://public.example.com/', 'https://127.0.0.1/', 'https://public.example.com/admin/',
                    'https://public.example.com/?token=private', 'https://other.example.com/', '']:
            with self.subTest(url=url), self.assertRaises(QualityError):
                target(url, 'public.example.com')
        for field, value in [('requestedUrl', 'https://other.example.com/'), ('finalDisplayedUrl', 'https://other.example.com/'),
                             ('requestedUrl', ''), ('runtimeError', {'code': 'NO_FCP'}), ('fetchTime', 'missing')]:
            sample = lighthouse();sample[field] = value
            with self.subTest(field=field), self.assertRaises(QualityError):
                project_result(sample, 'https://public.example.com/producto/', 'public.example.com')
        with self.assertRaises(QualityError):
            project_result(lighthouse(), 'https://public.example.com/producto/', 'public.example.com', 'desktop')

    def test_nonfinite_boolean_scores_are_not_zero_and_issue_lists_are_bounded(self):
        sample = lighthouse();sample['categories']['performance']['score'] = True
        sample['audits']['largest-contentful-paint']['numericValue'] = float('nan')
        sample['categories']['seo']['auditRefs'] = [{'id': 'issue-' + str(i)} for i in range(200)]
        sample['audits'].update({'issue-' + str(i): {'title': 'Synthetic', 'score': 0, 'scoreDisplayMode': 'binary'} for i in range(200)})
        result = project_result(sample, sample['requestedUrl'], 'public.example.com')
        self.assertIsNone(result['categories'][0]['score'])
        self.assertTrue(result['issues_truncated'])
        self.assertEqual(len(result['issues']), 120)
        self.assertFalse(any(row['label'] == 'LCP' for row in result['metrics']))
        self.assertEqual(result['counts']['review'], 201)


@override_settings(PAGESPEED_API_KEY='synthetic-pagespeed-private-key')
class PageSpeedProviderTests(SimpleTestCase):
    def test_fixed_origin_repeated_categories_strategy_and_private_key(self):
        def handle(request):
            self.assertEqual(str(request.url).split('?')[0], ENDPOINT)
            self.assertEqual(set(request.url.params.get_list('category')), {'PERFORMANCE','ACCESSIBILITY','BEST_PRACTICES','SEO'})
            self.assertEqual(request.url.params['strategy'], 'mobile')
            self.assertEqual(request.url.params['key'], 'synthetic-pagespeed-private-key')
            return httpx.Response(200, json={'lighthouseResult': lighthouse()})
        self.assertIn('lighthouseResult', pagespeed('https://public.example.com/producto/', 'mobile', transport=httpx.MockTransport(handle)))

    def test_quotas_errors_redirects_and_timeouts_never_retry_or_disclose_response(self):
        for status, expected in [(429, 'quota'), (401, 'auth'), (403, 'auth'), (500, 'unavailable'), (302, 'unavailable')]:
            calls = []
            def handle(request):
                calls.append(request)
                return httpx.Response(status, text='PRIVATE_PROVIDER_BODY')
            with self.subTest(status=status), self.assertRaises(QualityError) as problem:
                pagespeed('https://public.example.com/', 'mobile', transport=httpx.MockTransport(handle))
            self.assertEqual(problem.exception.code, expected)
            self.assertEqual(len(calls), 1)
            self.assertNotIn('PRIVATE_PROVIDER_BODY', str(problem.exception))
            self.assertNotIn('synthetic-pagespeed-private-key', str(problem.exception))
        def timeout(request):
            raise httpx.ReadTimeout('PRIVATE_TIMEOUT_URL')
        with self.assertRaises(QualityError) as problem:
            pagespeed('https://public.example.com/', 'mobile', transport=httpx.MockTransport(timeout))
        self.assertNotIn('PRIVATE_TIMEOUT_URL', str(problem.exception))

    def test_oversized_and_invalid_json_responses_are_rejected(self):
        for body in [b'x' * (MAX_REPORT + 1), b'not json']:
            with self.assertRaises(QualityError):
                pagespeed('https://public.example.com/', 'mobile', transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body)))


class PublicFixture(TestCase):
    def setUp(self):
        QueueState.objects.get_or_create(pk=1)
        self.admin = get_user_model().objects.create_user(username='public-admin')
        self.viewer = get_user_model().objects.create_user(username='public-viewer')
        self.other = get_user_model().objects.create_user(username='foreign-admin')
        self.org = Organization.objects.create(name='Public audit')
        foreign = Organization.objects.create(name='Foreign')
        Membership.objects.create(user=self.admin, organization=self.org, role='admin')
        Membership.objects.create(user=self.other, organization=foreign, role='admin')
        self.project = Project.objects.create(organization=self.org, name='Public site', domain='public.example.com')
        member = Membership.objects.create(user=self.viewer, organization=self.org)
        ProjectAccess.objects.create(project=self.project, membership=member, role='viewer')


class PublicAdmissionTests(PublicFixture):
    def test_public_crawl_admission_without_store_and_private_catalog_still_requires_it(self):
        with patch('tiendanube.providers.ClustokClient.token') as vault:
            job, created = enqueue_audit(self.admin, self.project.pk, 4, kind='crawl')
        self.assertTrue(created)
        self.assertIsNone(job.source_connection_id)
        vault.assert_not_called()
        with self.assertRaises(Http404):
            enqueue_audit(self.admin, self.project.pk, 4, kind='catalog')

    def test_quality_queue_never_calls_google_on_web_request_and_reuses_active_job(self):
        with patch('quality.providers.pagespeed') as provider:
            job, created = enqueue(self.admin, self.project.pk, 'https://public.example.com/producto/', 'mobile')
            duplicate, again = enqueue(self.admin, self.project.pk, 'https://public.example.com/', 'desktop')
        self.assertTrue(created);self.assertFalse(again)
        self.assertEqual(job.pk, duplicate.pk)
        self.assertIsNone(job.source_connection_id)
        self.assertEqual(WebQuality.objects.count(), 1)
        provider.assert_not_called()

    def test_import_preserves_source_and_supports_private_codefy_report(self):
        job = import_report(self.admin, self.project.pk, json.dumps(lighthouse()).encode())
        self.assertEqual(job.status, 'succeeded')
        self.assertEqual(job.web_quality.source, 'import')
        snapshot = build(job)
        self.assertEqual(snapshot['cards'][0]['value'], 67)
        self.assertEqual(snapshot['cards'][3]['value'], 'No evaluado')
        self.assertTrue(any('aportado' in value for value in snapshot['limits']))
        from reporting.documents import render
        from reporting.services import snapshot_hash
        document = render(snapshot, snapshot_hash(snapshot), timezone.now())
        self.assertIn(b'Rendimiento y calidad', document)
        self.assertNotIn(b'<script>UNTRUSTED</script>', document)
        self.client.force_login(self.admin)
        response = self.client.get(reverse('quality_report', args=[self.project.pk, job.pk]))
        self.assertContains(response, 'TBT')
        self.assertNotContains(response, '<script>UNTRUSTED</script>')
        self.assertIn('no-store', response['Cache-Control'])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('quality_report', args=[self.project.pk, job.pk])).status_code, 404)

    def test_viewer_cannot_post_import_or_measurement_and_csrf_is_required(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse('quality', args=[self.project.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('quality', args=[self.project.pk]), {}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            import_report(self.viewer, self.project.pk, json.dumps(lighthouse()).encode())
        client = Client(enforce_csrf_checks=True);client.force_login(self.admin)
        self.assertEqual(client.post(reverse('quality', args=[self.project.pk]), {}).status_code, 403)


@skipUnless(connection.vendor == 'postgresql', 'El trabajador requiere PostgreSQL')
class PublicWorkerTests(PublicFixture):
    def test_quality_import_exports_real_html_and_pdf_without_store_access(self):
        source = import_report(self.admin, self.project.pk, json.dumps(lighthouse()).encode())
        from reporting.services import enqueue as enqueue_report
        report, _ = enqueue_report(self.admin, self.project.pk, source.pk)
        with worker_lock() as guard:
            run_job(guard, claim_next(guard))
        report.refresh_from_db()
        self.assertEqual(report.status, 'succeeded', report.message)
        self.assertIn(b'Rendimiento y calidad', bytes(report.report.html))
        self.assertTrue(bytes(report.report.pdf).startswith(b'%PDF-'))
        self.assertEqual(report.report.snapshot['cards'][0]['value'], 67)

    def test_quality_worker_stores_projected_result_without_connection(self):
        job, _ = enqueue(self.admin, self.project.pk, 'https://public.example.com/producto/', 'mobile')
        with worker_lock() as guard, patch('quality.providers.pagespeed', return_value={'lighthouseResult': lighthouse()}):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'succeeded', job.message)
        self.assertEqual(job.pages_processed, 1)
        self.assertEqual(job.web_quality.result['categories'][0]['score'], 67)
        self.assertNotIn('RAW_SCREENSHOT', json.dumps(job.web_quality.result))

    def test_inflight_cancellation_domain_change_and_permission_change_discard_result(self):
        for scenario in ['cancel', 'domain', 'permission']:
            with self.subTest(scenario=scenario):
                job, _ = enqueue(self.admin, self.project.pk, 'https://public.example.com/producto/', 'mobile')
                def delayed(*args):
                    if scenario == 'cancel': AuditJob.objects.filter(pk=job.pk).update(cancel_requested=True)
                    elif scenario == 'domain': Project.objects.filter(pk=self.project.pk).update(domain='different.example.com')
                    else: Membership.objects.filter(user=self.admin, organization=self.org).update(role='member')
                    return {'lighthouseResult': lighthouse()}
                with worker_lock() as guard, patch('quality.providers.pagespeed', side_effect=delayed):
                    run_job(guard, claim_next(guard))
                job.refresh_from_db()
                self.assertIn(job.status, ['failed', 'cancelled'])
                self.assertEqual(job.web_quality.result, {})
                Project.objects.filter(pk=self.project.pk).update(domain='public.example.com')
                Membership.objects.filter(user=self.admin, organization=self.org).update(role='admin')

    def test_quota_failure_is_not_a_zero_score_report(self):
        job, _ = enqueue(self.admin, self.project.pk, 'https://public.example.com/producto/', 'mobile')
        with worker_lock() as guard, patch('quality.providers.pagespeed', side_effect=QualityError('quota')) as provider:
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertEqual(job.web_quality.result, {})
        self.assertEqual(provider.call_count, 1)

    def test_public_crawl_executes_and_reanalyzes_without_store(self):
        job, _ = enqueue_audit(self.admin, self.project.pk, 4, kind='crawl')
        def events(domain, budget, checkpoint):
            yield {'event': 'page', 'url': 'https://public.example.com/', 'kind': 'page', 'outcome': 'received',
                   'status': 200, 'content_type': 'text/html', 'body': '<html><title>Public page</title><h1>Public</h1></html>', 'links': []}
            yield {'event': 'done', 'limited': False, 'discovered': 1}
        with worker_lock() as guard, patch('audits.crawl_worker.crawl_events', side_effect=events):
            run_job(guard, claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, 'succeeded', job.message)
        self.assertEqual(job.diagnostics.count(), 1)
        from audits.services import enqueue_diagnosis
        rerun, _ = enqueue_diagnosis(self.admin, self.project.pk, job.pk)
        with worker_lock() as guard:
            run_job(guard, claim_next(guard))
        rerun.refresh_from_db()
        self.assertEqual(rerun.status, 'succeeded', rerun.message)
