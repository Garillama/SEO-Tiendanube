from datetime import timedelta
import hashlib
import json
from pathlib import Path
import subprocess
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection
from django.http import Http404
from django.test import Client,TestCase,SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from audits.models import AuditJob,CrawlRecord,PageDiagnostic,Finding,QueueState
from audits.worker import claim_next,run_job,worker_lock
from reporting.models import Report
from reporting.documents import render,assets
from reporting.pdf import export,ReportError
from reporting.services import enqueue,snapshot_hash,digest
from reporting.snapshot import build,compare,link
from searchconsole.models import SearchImport,SearchInspection
from workspace.models import Membership,Organization,Project,ProjectAccess


class ReportFixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        QueueState.objects.get_or_create(pk=1)
        users=get_user_model()
        cls.admin=users.objects.create_user(username='report-admin')
        cls.reader=users.objects.create_user(username='report-reader')
        cls.editor=users.objects.create_user(username='report-editor')
        cls.other=users.objects.create_user(username='report-other')
        cls.org=Organization.objects.create(name='Report A')
        cls.foreign=Organization.objects.create(name='Report B')
        Membership.objects.create(user=cls.admin,organization=cls.org,role='admin')
        Membership.objects.create(user=cls.other,organization=cls.foreign,role='admin')
        cls.project=Project.objects.create(organization=cls.org,name='Prueba de reportes',domain='tienda.example')
        cls.foreign_project=Project.objects.create(organization=cls.foreign,name='Foreign',domain='foreign.example')
        for actor,role in [(cls.reader,'viewer'),(cls.editor,'editor')]:
            membership=Membership.objects.create(user=actor,organization=cls.org)
            ProjectAccess.objects.create(project=cls.project,membership=membership,role=role)

    def source(self,project=None,kind='crawl',code='title_missing'):
        project=project or self.project
        job=AuditJob.objects.create(project=project,created_by=self.admin,kind=kind,domain=project.domain,
            source_connected_at=timezone.now(),status='succeeded',finished_at=timezone.now(),
            summary={'diagnostic':{'complete':True}})
        if kind=='crawl':
            record=CrawlRecord.objects.create(job=job,url='https://'+project.domain+'/',resource='page',outcome='received',status_code=200,
                body='<script>UNTRUSTED-RAW-HTML</script>',body_hash='a'*64)
            diagnostic=PageDiagnostic.objects.create(job=job,record=record,engine_version='test-rules-1',fingerprint='a'*64,
                facts={'html_analyzed':True,'title':'Título de prueba','h1_count':1,'structured_data':{'entities_count':3,'vocabulary':{'index_sha256':'x'}}})
            if code:
                Finding.objects.create(diagnostic=diagnostic,code=code,priority='P1',category='metadata',certainty='verified_by_tool',
                    title='Falta un título identificable',recommendation='Revisar el título en la captura.',evidence={'value':'Prueba con acentos: recuperación.'})
        return job


class ReportSnapshotTests(ReportFixtures):
    def test_projection_excludes_raw_html_credentials_and_tracks_evidence(self):
        source=self.source()
        source.summary['token']='private-not-for-report';source.save()
        data=build(source)
        encoded=json.dumps(data)
        self.assertNotIn('UNTRUSTED-RAW-HTML',encoded)
        self.assertNotIn('private-not-for-report',encoded)
        self.assertEqual(data['cards'][1]['value'],1)
        self.assertEqual(data['sources'][0]['hash'],'a'*64)
        self.assertEqual(data['findings'][0]['certainty'],'Observado en la captura')
        self.assertIn('correcciones verificadas',data['review_status'])

    def test_partial_and_bounded_findings_keep_real_denominators(self):
        source=self.source()
        diagnostic=source.diagnostics.get()
        Finding.objects.bulk_create([Finding(diagnostic=diagnostic,code=f'rule_{i}',priority='P2',category='metadata',certainty='requires_external_verification',title='Revisión',recommendation='Comprobar',evidence={}) for i in range(125)])
        source.status='failed';source.save()
        data=build(source)
        self.assertEqual(data['cards'][1]['value'],126)
        self.assertEqual(len(data['findings']),120)
        self.assertTrue(any('120 de 126' in value for value in data['limits']))
        self.assertTrue(any('no terminó' in value for value in data['limits']))

    def test_compatible_comparison_does_not_claim_resolved_or_verified(self):
        before=self.source()
        after=self.source(code=None)
        result=compare(before,after)
        self.assertTrue(result['available'])
        self.assertEqual(result['counts']['no_longer_observed'],1)
        self.assertNotIn('resolved',result)
        self.assertIn('no equivale a una corrección verificada',result['message'])

    def test_comparison_rejects_changed_cohort_rules_vocabulary_and_same_capture(self):
        before=self.source();after=self.source()
        row=after.diagnostics.get()
        for change in ['rules','vocabulary','capture','cohort']:
            with self.subTest(change=change):
                row.engine_version='different' if change=='rules' else 'test-rules-1'
                row.facts['structured_data']['vocabulary']['index_sha256']='different' if change=='vocabulary' else 'x';row.save()
                record=row.record
                record.collected_at=before.crawl_records.get().collected_at if change=='capture' else timezone.now();record.url='https://tienda.example/different/' if change=='cohort' else 'https://tienda.example/';record.save()
                self.assertFalse(compare(before,after)['available'])

    def test_search_summary_is_not_sum_of_sample_and_partial_tables_are_labelled(self):
        job=self.source(kind='search')
        end=timezone.now().date()-timedelta(days=3)
        SearchImport.objects.create(job=job,property_url='sc-domain:tienda.example',start_date=end-timedelta(days=27),end_date=end,
            datasets={'totals':{'rows':[{'clicks':200,'impressions':2000,'ctr':.1,'position':4}]},
                'queries':{'rows':[{'keys':[f'consulta {i}'],'clicks':1,'impressions':10,'ctr':.1,'ctr_percent':10,'position':4} for i in range(40)]}})
        data=build(job)
        self.assertEqual(data['cards'][0]['value'],200)
        self.assertEqual(data['tables'][0]['shown'],30)
        self.assertEqual(data['tables'][0]['received'],40)
        self.assertEqual(data['sources'][0]['href'],'')

    def test_inspection_and_catalog_are_not_html_or_live_validation(self):
        job=self.source(kind='inspect')
        SearchInspection.objects.create(job=job,property_url='https://tienda.example/',inspection_url='https://tienda.example/p',result={'verdict':'PASS'})
        self.assertTrue(any('no prueba la URL en vivo' in value for value in build(job)['limits']))
        catalog=self.source(kind='catalog')
        self.assertEqual(build(catalog)['cards'][0]['value'],0)
        self.assertTrue(any('no comprueba el HTML' in value for value in build(catalog)['limits']))

    def test_html_is_standalone_escaped_and_has_no_embedded_customer_markup(self):
        data=build(self.source())
        data['project']='</style><script>alert(1)</script>'
        data['findings'][0]['evidence']='<img src="file:///etc/passwd">'
        html=render(data,snapshot_hash(data),timezone.now()).decode()
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('<script>',html)
        self.assertNotIn('<img src="file:',html)
        self.assertIn('data:font/woff2;base64,',html)
        self.assertIn('data:image/svg+xml;base64,',html)
        self.assertNotIn('GEIST_DATA',html)
        self.assertIn('Content-Security-Policy',html)
        self.assertEqual(link('javascript:alert(1)'), '')
        self.assertEqual(link('file:///etc/passwd'),'')


class ReportPermissionsTests(ReportFixtures):
    def test_creation_requires_editor_and_same_project_sources(self):
        source=self.source()
        with self.assertRaises(PermissionDenied): enqueue(self.reader,self.project.pk,source.pk)
        foreign=self.source(project=self.foreign_project)
        with self.assertRaises(Http404): enqueue(self.admin,self.project.pk,foreign.pk)
        with self.assertRaises(Http404): enqueue(self.admin,self.project.pk,source.pk,foreign.pk)
        with self.assertRaises(ValidationError): enqueue(self.admin,self.project.pk,source.pk,source.pk)

    def test_queue_is_network_free_and_reuses_active_job(self):
        source=self.source()
        with patch('reporting.pdf.export') as exporter:
            job,created=enqueue(self.editor,self.project.pk,source.pk)
            duplicate,again=enqueue(self.admin,self.project.pk,source.pk)
            exporter.assert_not_called()
        self.assertTrue(created);self.assertFalse(again)
        self.assertEqual(job.pk,duplicate.pk)
        self.assertEqual(job.source_job,source)
        self.assertIsNone(job.source_connection)

    def artifact(self):
        source=self.source();job,_=enqueue(self.admin,self.project.pk,source.pk)
        report=job.report
        report.html=b'<html>snapshot</html>';report.html_hash=digest(bytes(report.html))
        report.pdf=b'%PDF-fake';report.pdf_hash=digest(bytes(report.pdf));report.save()
        return job,report

    def test_downloads_require_current_project_access_and_verify_integrity(self):
        job,report=self.artifact()
        self.client.force_login(self.reader)
        for extension in ['html','pdf','preview']:
            response=self.client.get(reverse('report_artifact',args=[self.project.pk,job.pk,extension]))
            self.assertEqual(response.status_code,200)
            self.assertIn('no-store',response['Cache-Control'])
            self.assertIn("default-src 'none'",response['Content-Security-Policy'])
        report.html=b'changed';report.save()
        self.assertEqual(self.client.get(reverse('report_artifact',args=[self.project.pk,job.pk,'html'])).status_code,404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('report_artifact',args=[self.project.pk,job.pk,'pdf'])).status_code,404)

    def test_creation_requires_csrf_and_reports_are_private_without_login(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.admin)
        self.assertEqual(client.post(reverse('reports',args=[self.project.pk])).status_code,403)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(reverse('reports',args=[self.project.pk])).status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('reports',args=[self.project.pk])).status_code,302)

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_generates_html_and_pdf_with_real_limited_child(self):
        source=self.source()
        job,_=enqueue(self.editor,self.project.pk,source.pk)
        with worker_lock() as guard:
            run_job(guard,claim_next(guard))
        job.refresh_from_db();report=job.report
        self.assertEqual(job.status,'succeeded',job.message)
        self.assertEqual(job.pages_processed,2)
        self.assertTrue(bytes(report.pdf).startswith(b'%PDF-'))
        self.assertEqual(report.content_hash,snapshot_hash(report.snapshot))
        self.assertEqual(report.html_hash,digest(bytes(report.html)))
        self.assertEqual(report.pdf_hash,digest(bytes(report.pdf)))
        self.assertEqual(report.renderer['name'],'WeasyPrint')
        self.assertGreater(report.renderer['peak_rss_kib'],0)

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_pdf_failure_preserves_html_without_promising_a_pdf(self):
        source=self.source();job,_=enqueue(self.admin,self.project.pk,source.pk)
        with patch('reporting.pdf.export',side_effect=ReportError()),worker_lock() as guard:
            run_job(guard,claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status,'failed')
        self.assertTrue(job.report.html_hash)
        self.assertFalse(job.report.pdf_hash)
        self.assertEqual(bytes(job.report.pdf),b'')

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_cancellation_or_removed_permissions_discard_pdf_response(self):
        for scenario in ['cancel','permission']:
            source=self.source();job,_=enqueue(self.admin,self.project.pk,source.pk)
            def delayed(html,checkpoint):
                if scenario=='cancel': AuditJob.objects.filter(pk=job.pk).update(cancel_requested=True)
                else: Membership.objects.filter(user=self.admin,organization=self.org).update(role='member')
                return b'%PDF-not-persisted',{'pages':1}
            with patch('reporting.pdf.export',side_effect=delayed),worker_lock() as guard:
                run_job(guard,claim_next(guard))
            job.refresh_from_db()
            self.assertIn(job.status,['failed','cancelled'])
            self.assertFalse(job.report.pdf_hash)
            Membership.objects.filter(user=self.admin,organization=self.org).update(role='admin')


class PDFBoundaryTests(SimpleTestCase):
    def test_pdf_child_has_no_database_vault_or_google_environment(self):
        import os
        original=subprocess.Popen
        environments=[]
        def spawn(command,**kwargs):
            environments.append(kwargs['env'])
            return original(command,**kwargs)
        with patch.dict(os.environ,{'POSTGRES_PASSWORD':'private','GOOGLE_SEARCH_CLIENT_SECRET':'private','CLUSTOK_API_KEY':'private'}),patch('reporting.pdf.subprocess.Popen',side_effect=spawn):
            pdf,meta=export(b'<h1>Prueba PDF</h1>',lambda:None)
        self.assertTrue(pdf.startswith(b'%PDF-'))
        for name in ['POSTGRES_PASSWORD','GOOGLE_SEARCH_CLIENT_SECRET','CLUSTOK_API_KEY','DJANGO_SETTINGS_MODULE']:
            self.assertNotIn(name,environments[0])

    def test_pdf_refuses_remote_local_and_nonbundled_resources(self):
        for url in ['https://127.0.0.1/private','file:///etc/passwd','data:text/plain;base64,SGVsbG8=']:
            with self.subTest(url=url),self.assertRaises(ReportError):
                export(('<img src="'+url+'">').encode(),lambda:None)

    def test_cancellation_stops_a_real_child(self):
        original=subprocess.Popen
        children=[]
        def spawn(command,**kwargs):
            child=original(command,**kwargs);children.append(child);return child
        def cancelled():
            raise RuntimeError('cancelled')
        with patch('reporting.pdf.subprocess.Popen',side_effect=spawn),self.assertRaisesRegex(RuntimeError,'cancelled'):
            export(b'<h1>Prueba</h1>',cancelled)
        self.assertIsNotNone(children[0].poll())


class ReportSearchComparisonTests(ReportFixtures):
    def test_search_comparison_requires_ordered_matching_periods_and_complete_totals(self):
        before=self.source(kind='search');after=self.source(kind='search')
        end=timezone.now().date()-timedelta(days=3)
        rows={'totals':{'rows':[{'clicks':10,'impressions':100,'ctr':.1,'position':3}]}}
        old=SearchImport.objects.create(job=before,property_url='sc-domain:tienda.example',start_date=end-timedelta(days=55),end_date=end-timedelta(days=28),datasets=rows)
        new=SearchImport.objects.create(job=after,property_url='sc-domain:tienda.example',start_date=end-timedelta(days=27),end_date=end,datasets=rows)
        self.assertTrue(compare(before,after)['available'])
        self.assertEqual(compare(before,after)['changed'][2]['difference'],0)
        new.property_url='https://tienda.example/';new.save()
        self.assertFalse(compare(before,after)['available'])
        new.property_url=old.property_url;new.datasets={};new.save()
        self.assertFalse(compare(before,after)['available'])


class PDFBudgetTests(SimpleTestCase):
    def test_oversized_input_never_starts_a_child(self):
        with patch('reporting.pdf.subprocess.Popen') as spawn,self.assertRaises(ReportError):
            export(b'x'*(2*1024*1024),lambda:None)
        spawn.assert_not_called()

    def test_wall_timeout_terminates_child_without_waiting_a_minute(self):
        original=subprocess.Popen
        children=[]
        def spawn(command,**kwargs):
            child=original(command,**kwargs);children.append(child);return child
        with patch('reporting.pdf.subprocess.Popen',side_effect=spawn),patch('reporting.pdf.time.monotonic',side_effect=[0,61]),self.assertRaises(ReportError):
            export(b'<h1>Prueba</h1>',lambda:None)
        self.assertIsNotNone(children[0].poll())
