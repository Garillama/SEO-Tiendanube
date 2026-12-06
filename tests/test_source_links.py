from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audits.models import AuditJob, CrawlRecord, Finding, PageDiagnostic, QueueState
from audits.worker import run_job
from tiendanube import cli, source_engine as engine, source_services as services
from tiendanube.models import CodeProposal, SourceMatch, SourceReview, ThemeDownload
from workspace.models import Membership, Organization, Project, ProjectAccess


class SourceEngineTests(SimpleTestCase):
    def finding(self, **changes):
        return Mock(code=changes.get('code', 'h1_missing'), category=changes.get('category', 'headings'),
                    diagnostic=Mock(record=Mock(url='https://tienda.example/productos/uno/')))

    def test_candidate_has_exact_line_and_no_causality_claim(self):
        file = engine.index_file('snipplets/product.tpl', '<main>\n<h2>Producto</h2>\n</main>')
        candidates = engine.candidates(self.finding(), [file])
        self.assertEqual(candidates[0]['line'], 2)
        self.assertEqual(candidates[0]['file_hash'], file['hash'])
        self.assertIn('contexto', candidates[0]['guidance'])

    def test_platform_or_capture_problems_do_not_invent_template_matches(self):
        files = [engine.index_file('layout.tpl', '<title>Algo</title><h1>Hola</h1>')]
        for code in ['robots_excluded', 'http_error', 'capture_size_limit', 'catalog_title_difference']:
            self.assertEqual(engine.candidates(self.finding(code=code), files), [])

    def test_ranking_prefers_route_context_and_limits_results(self):
        files = [engine.index_file(name, '<h2>Nombre</h2>') for name in
                 ['a.tpl', 'b.tpl', 'c.tpl', 'product.tpl', 'other.js']]
        results = engine.candidates(self.finding(), files)
        self.assertEqual(len(results), engine.MAX_MATCHES)
        self.assertEqual(results[0]['path'], 'product.tpl')

    def test_snippet_is_bounded_even_for_single_line_bundle(self):
        file = engine.index_file('bundle.js', 'x' * 10000 + '<h1>' + 'x' * 10000)
        self.assertLessEqual(len(file['profiles']['headings']['snippet']), 700)

    def test_placeholder_rule_matches_the_literal_instead_of_unrelated_links(self):
        files = [engine.index_file('navigation.tpl', '<a href="/productos/">Ver</a>'),
                 engine.index_file('button.tpl', '<a href="{url}">Ver</a>')]
        matches = engine.candidates(self.finding(code='link_placeholder', category='links'), files)
        self.assertEqual([item['path'] for item in matches], ['button.tpl'])


class SourceLinksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        QueueState.objects.get_or_create(pk=1)
        users = get_user_model().objects
        cls.admin = users.create(username='source-admin')
        cls.viewer = users.create(username='source-viewer')
        cls.foreign = users.create(username='source-foreign')
        cls.org = Organization.objects.create(name='Source A')
        cls.other = Organization.objects.create(name='Source B')
        Membership.objects.create(user=cls.admin, organization=cls.org, role='admin')
        member = Membership.objects.create(user=cls.viewer, organization=cls.org, role='member')
        Membership.objects.create(user=cls.foreign, organization=cls.other, role='admin')
        cls.project = Project.objects.create(name='Source', organization=cls.org, domain='tienda.example')
        ProjectAccess.objects.create(project=cls.project, membership=member, role='viewer')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        setting = override_settings(TIENDANUBE_CLI_ROOT=Path(self.temp.name) / 'sources')
        setting.enable(); self.addCleanup(setting.disable)
        self.audit = AuditJob.objects.create(project=self.project, created_by=self.admin, domain=self.project.domain,
            kind='crawl', status='succeeded', source_connected_at=timezone.now(), summary={'diagnostic': {'complete': True}})
        record = CrawlRecord.objects.create(job=self.audit, url='https://tienda.example/', resource='page', outcome='received', status_code=200)
        diagnostic = PageDiagnostic.objects.create(job=self.audit, record=record, engine_version='test-1', fingerprint='a' * 64)
        self.finding = Finding.objects.create(diagnostic=diagnostic, code='h1_missing', category='headings',
            priority='P2', certainty='verified_by_tool', title='Falta encabezado', recommendation='Revisar el H1.', evidence={'h1_count': 0})
        job = AuditJob.objects.create(project=self.project, domain=self.project.domain, kind='theme', status='succeeded', source_connected_at=timezone.now())
        self.directory = cli.root() / str(job.pk)
        self.directory.mkdir()
        self.original = '<main>\n<h2>Catálogo</h2>\n</main>\n'
        (self.directory / 'layout.tpl').write_text(self.original)
        self.download = ThemeDownload.objects.create(job=job, theme_id='456', theme_name='Original', complete=True, manifest=cli.inventory(self.directory))

    def queue(self):
        return services.enqueue(self.admin, self.project.pk, self.audit.pk, self.download.pk)

    def complete(self):
        job = self.queue()
        job.status = AuditJob.Status.RUNNING; job.save()
        with patch('tiendanube.cli.invoke') as invoke:
            run_job(Mock(), job)
            invoke.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, AuditJob.Status.SUCCEEDED)
        return SourceMatch.objects.get(review__job=job)

    def proposal(self):
        match = self.complete()
        return services.create_proposal(self.admin, self.project.pk, match.pk,
            self.original.replace('h2', 'h1'), 'Ajustar el encabezado de esta sección después de revisar sus inclusiones.')

    def test_worker_records_provenance_without_remote_commands(self):
        match = self.complete()
        self.assertEqual(match.file_hash, engine.digest(self.original))
        self.assertEqual(match.line, 2)
        self.assertEqual(match.review.job.source_job_id, self.audit.pk)
        self.assertFalse(match.review.summary['causality_verified'])
        self.assertEqual(match.review.summary['matched_findings'], 1)

    def test_other_project_and_different_domains_are_rejected(self):
        other_project = Project.objects.create(organization=self.other, name='Other', domain='other.example')
        audit = AuditJob.objects.create(project=other_project, domain='other.example', source_connected_at=timezone.now())
        from django.http import Http404
        with self.assertRaises(Http404):
            services.enqueue(self.admin, self.project.pk, audit.pk, self.download.pk)
        self.download.job.domain = 'other.example'; self.download.job.save()
        with self.assertRaises(ValidationError):
            self.queue()

    def test_active_or_incomplete_sources_and_duplicate_job_are_rejected(self):
        self.download.complete = False; self.download.save()
        with self.assertRaises(ValidationError):self.queue()
        self.download.complete = True; self.download.save()
        self.queue()
        with self.assertRaises(ValidationError):self.queue()

    def test_evidence_changed_after_enqueue_prevents_correlating(self):
        job = self.queue()
        job.status = 'running'; job.save()
        self.finding.evidence = {'h1_count': 1}; self.finding.save()
        run_job(Mock(), job)
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertFalse(SourceMatch.objects.filter(review__job=job).exists())

    def test_sampling_limits_are_reported_as_partial(self):
        job = self.queue(); job.status = 'running'; job.save()
        with patch('tiendanube.source_engine.MAX_FILES', 0):run_job(Mock(), job)
        job.refresh_from_db()
        self.assertEqual(job.status, 'limited')
        self.assertTrue(job.source_review.summary['partial'])
        self.assertEqual(job.source_review.summary['files_scanned'], 0)

    def test_approval_never_changes_snapshot_or_executes_commands(self):
        row = self.proposal()
        with patch('tiendanube.cli.invoke') as invoke:
            updated = services.revise_proposal(self.admin, self.project.pk, row.pk, row.revision_hash, 'approve')
            invoke.assert_not_called()
        self.assertEqual(updated.status, 'approved')
        self.assertEqual((self.directory / 'layout.tpl').read_text(), self.original)
        self.assertEqual(updated.reviewed_by, self.admin)
        self.assertIn('+<h1>', services.diff(updated))

    def test_file_changes_block_saving_and_reviewing(self):
        row = self.proposal()
        (self.directory / 'layout.tpl').write_text('externally changed')
        with self.assertRaises(ValidationError):
            services.revise_proposal(self.admin, self.project.pk, row.pk, row.revision_hash, 'approve')
        with self.assertRaises(ValidationError):
            services.create_proposal(self.admin, self.project.pk, row.match_id, 'new', 'A change')

    def test_finding_change_blocks_review(self):
        row = self.proposal()
        self.finding.recommendation = 'Changed recommendation'; self.finding.save()
        with self.assertRaises(ValidationError):
            services.revise_proposal(self.admin, self.project.pk, row.pk, row.revision_hash, 'approve')

    def test_changing_finding_category_invalidates_previous_candidate(self):
        row = self.proposal()
        self.finding.category = 'structured'; self.finding.save()
        with self.assertRaises(ValidationError):
            services.revise_proposal(self.admin, self.project.pk, row.pk, row.revision_hash, 'approve')

    def test_revision_edits_withdraw_previous_approval_and_reject_stale_tabs(self):
        row = self.proposal()
        original_hash = row.revision_hash
        services.revise_proposal(self.admin, self.project.pk, row.pk, original_hash, 'approve')
        updated = services.revise_proposal(self.admin, self.project.pk, row.pk, original_hash, 'save',
            proposed=self.original.replace('h2', 'h3'), explanation='Una nueva propuesta para revisar.')
        self.assertEqual(updated.status, 'review')
        self.assertIsNone(updated.reviewed_by)
        self.assertNotEqual(updated.revision_hash, original_hash)
        with self.assertRaises(ValidationError):
            services.revise_proposal(self.admin, self.project.pk, row.pk, original_hash, 'approve')

    def test_unchanged_empty_or_oversized_proposals_are_rejected(self):
        match = self.complete()
        for content in [self.original, '', 'x' * (services.MAX_EDIT + 1)]:
            with self.assertRaises(ValidationError):
                services.create_proposal(self.admin, self.project.pk, match.pk, content, 'Reason')

    def test_viewer_cannot_prepare_or_approve_and_foreign_user_cannot_read(self):
        row = self.proposal()
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse('source_prepare', args=[self.project.pk, row.match_id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('code_proposal', args=[self.project.pk, row.pk]),
            {'action': 'approve', 'revision_hash': row.revision_hash}).status_code, 403)
        self.client.force_login(self.foreign)
        for name, pk in [('source_review', row.match.review.job_id), ('code_proposal', row.pk)]:
            self.assertEqual(self.client.get(reverse(name, args=[self.project.pk, pk])).status_code, 404)

    def test_csrf_is_required_for_proposal_review(self):
        row = self.proposal(); client = Client(enforce_csrf_checks=True); client.force_login(self.admin)
        self.assertEqual(client.post(reverse('code_proposal', args=[self.project.pk, row.pk]),
            {'action': 'approve', 'revision_hash': row.revision_hash}).status_code, 403)

    def test_html_in_proposed_code_is_displayed_as_text(self):
        match = self.complete()
        row = services.create_proposal(self.admin, self.project.pk, match.pk, '<script>alert("test")</script>', 'Propuesta sintética de prueba.')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('code_proposal', args=[self.project.pk, row.pk]))
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(')

    def test_get_pages_do_not_scan_files_or_start_workers(self):
        self.client.force_login(self.admin)
        with patch('tiendanube.source_engine.index_file') as scan, patch('tiendanube.cli.invoke') as invoke:
            self.assertEqual(self.client.get(reverse('source_links', args=[self.project.pk]),
                {'download': 'x' * 36}).status_code, 200)
            scan.assert_not_called(); invoke.assert_not_called()

    def test_review_contains_candidates_and_proposal_form_then_saves_diff(self):
        match = self.complete(); self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('source_review', args=[self.project.pk, match.review.job_id])), 'Archivo candidato')
        url = reverse('source_prepare', args=[self.project.pk, match.pk])
        self.assertContains(self.client.get(url), 'Código propuesto')
        response = self.client.post(url, {'proposed': self.original.replace('h2', 'h1'), 'explanation': 'Ajustar encabezado.'})
        self.assertEqual(response.status_code, 302)
        row = CodeProposal.objects.get(match=match)
        self.assertContains(self.client.get(response['Location']), 'Antes y después')
        self.assertEqual(row.status, 'review')

    def test_source_forms_limit_audits_and_copies_to_current_project(self):
        from tiendanube.source_forms import SourceForm
        form = SourceForm(project=self.project)
        self.assertEqual(list(form.fields['audit'].queryset), [self.audit])
        self.assertEqual(list(form.fields['download'].queryset), [self.download])
