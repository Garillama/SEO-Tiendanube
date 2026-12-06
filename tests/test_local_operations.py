"""Recovery uses synthetic data and randomly named temporary databases only."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from unittest import skipUnless
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytics.models import AnalyticsConnection
from audits.models import AuditJob, AuditPage, CrawlRecord, Finding, PageDiagnostic
from audits.worker import worker_lock
from reporting.models import Report
from scripts import local_recovery as recovery, postgres_local as pg
from searchconsole.models import SearchConnection
from tiendanube.models import StoreConnection, StoreGrant
from workspace.models import Membership, Organization, Project


class BackupBoundaryTests(SimpleTestCase):
    def test_bundle_rejects_corruption_and_symlinks_before_accessing_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / 'var/backups/recovery-synthetic'
            bundle.mkdir(parents=True)
            recovery.private_file(bundle / 'database.dump', b'synthetic-private-archive')
            recovery.private_file(bundle / 'environment.private', b'synthetic-private-config')
            manifest = {'version': 1, 'files': {name: recovery.file_hash(bundle / name) for name in ('database.dump', 'environment.private')}}
            recovery.private_file(bundle / 'manifest.json', json.dumps(manifest).encode())
            with patch.object(pg, 'ROOT', root), patch.object(pg, 'state') as access:
                self.assertEqual(recovery.validate_bundle(bundle), manifest)
                self.assertEqual(stat.S_IMODE((bundle / 'environment.private').stat().st_mode), 0o600)
                (bundle / 'database.dump').write_bytes(b'changed')
                with self.assertRaises(recovery.RecoveryError):
                    recovery.verify_bundle(bundle)
                (bundle / 'database.dump').unlink()
                (bundle / 'database.dump').symlink_to(bundle / 'environment.private')
                with self.assertRaises(recovery.RecoveryError):
                    recovery.verify_bundle(bundle)
                access.assert_not_called()

    def test_foreign_path_is_not_a_restore_target(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(pg, 'state') as access:
            with self.assertRaises(recovery.RecoveryError):
                recovery.verify_bundle(Path(folder))
            access.assert_not_called()


class LocalViewQueryBudgets(TestCase):
    def setUp(self):
        self.actor = get_user_model().objects.create_user(username='local-query-admin')
        self.org = Organization.objects.create(name='Query budget')
        Membership.objects.create(user=self.actor, organization=self.org, role='admin')
        self.project = Project.objects.create(organization=self.org, name='Query project', domain='synthetic.example')
        self.job = AuditJob.objects.create(project=self.project, created_by=self.actor, domain=self.project.domain,
                    source_connected_at=timezone.now(), kind='crawl', status='succeeded', summary={'diagnostic': {'complete': True}})
        record = CrawlRecord.objects.create(job=self.job, url='https://synthetic.example/', resource='page',
                    outcome='received', status_code=200, body='BODY_NOT_FOR_LIST')
        self.diagnostic = PageDiagnostic.objects.create(job=self.job, record=record, engine_version='test',
                    facts={'html_analyzed': True, 'title': 'Query test', 'padding': 'x' * 10000})
        self.client.force_login(self.actor)

    def test_diagnostic_counts_and_bounded_queries_preserve_filter_semantics(self):
        Finding.objects.bulk_create([Finding(diagnostic=self.diagnostic, code=f'rule-{i}', priority=('P1','P2','P3')[i % 3],
                    category='metadata', certainty='verified_by_tool', title=f'Synthetic observation {i}') for i in range(150)])
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse('audit_diagnostics', args=[self.project.pk, self.job.pk]), {'priority': 'P1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['totals'], {'total': 150, 'P1': 50, 'P2': 50, 'P3': 50})
        self.assertEqual(len(response.context['findings']), 25)
        self.assertTrue(all(row.priority == 'P1' for row in response.context['findings']))
        self.assertLessEqual(len(captured), 9)
        finding_query = [item['sql'] for item in captured if 'FROM "audits_finding"' in item['sql'] and 'LIMIT 25' in item['sql']]
        self.assertEqual(len(finding_query), 1)
        self.assertNotIn('"facts"', finding_query[0])
        self.assertNotIn('"body"', finding_query[0])
        self.assertNotContains(response, 'BODY_NOT_FOR_LIST')

    def test_connected_project_does_not_add_queries_for_grant_or_duplicate_role_checks(self):
        grant = StoreGrant.objects.create(organization=self.org, store_id='12345', app_slug='clustok')
        StoreConnection.objects.create(project=self.project, grant=grant, store_name='Synthetic store', language='es',
                                       checked_domain=self.project.domain, sealed_token='synthetic-unused')
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse('project', args=[self.project.pk]))
        self.assertContains(response, 'Synthetic store')
        self.assertContains(response, '12345')
        self.assertLessEqual(len(captured), 8)


@skipUnless(settings.DB_ENGINE == 'postgresql', 'Recuperación del trabajador requiere PostgreSQL')
class WorkerRestartRecoveryTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.settings_dict['NAME'], settings.DATABASES['default']['TEST']['NAME'])
        actor = get_user_model().objects.create_user(username='recovery-worker')
        org = Organization.objects.create(name='Recovery worker')
        self.project = Project.objects.create(organization=org, name='Synthetic worker', domain='synthetic.example')
        self.job = AuditJob.objects.create(project=self.project, created_by=actor, kind='catalog', domain=self.project.domain,
                    status='running', source_connected_at=timezone.now(), pages_processed=1, items_processed=1)
        AuditPage.objects.create(job=self.job, resource='products', number=1, items=[{'name': 'Saved before interruption'}])

    def worker(self):
        env = {key: value for key, value in os.environ.items() if key in {'PATH','LANG','LC_ALL','HOME'}}
        database = connection.settings_dict
        env.update(DJANGO_SECRET_KEY=settings.SECRET_KEY, DJANGO_DEBUG='true', DB_ENGINE='postgresql',
                   POSTGRES_DB=database['NAME'], POSTGRES_TEST_DB='unused_worker_tests',
                   POSTGRES_HOST=database['HOST'], POSTGRES_PORT=str(database['PORT']),
                   POSTGRES_USER=database['USER'], POSTGRES_PASSWORD=database['PASSWORD'])
        return subprocess.run([sys.executable, 'manage.py', 'audit_worker', '--once'], cwd=settings.BASE_DIR,
                              env=env, capture_output=True, timeout=20)

    def test_real_worker_restart_preserves_partial_results_without_replay(self):
        result = self.worker()
        self.assertEqual(result.returncode, 0, 'Worker subprocess failed; output intentionally withheld.')
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, 'failed')
        self.assertIn('interrumpió', self.job.message)
        finished = self.job.finished_at
        self.assertEqual(self.job.pages.count(), 1)
        self.assertEqual(self.worker().returncode, 0)
        self.job.refresh_from_db()
        self.assertEqual(self.job.finished_at, finished)
        self.assertEqual(self.job.pages.get().items, [{'name': 'Saved before interruption'}])

    def test_second_real_worker_cannot_recover_jobs_owned_by_active_worker(self):
        with worker_lock():
            result = self.worker()
            self.assertNotEqual(result.returncode, 0)
            self.job.refresh_from_db()
            self.assertEqual(self.job.status, 'running')
        self.assertEqual(self.worker().returncode, 0)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, 'failed')


@skipUnless(settings.DB_ENGINE == 'postgresql', 'La restauración real requiere PostgreSQL local')
class RealBackupRecoveryTests(TransactionTestCase):
    def test_full_data_and_three_encryption_keys_survive_restore_and_wrong_key_is_rejected(self):
        # Administrator access is used only for the owned local cluster and a new random database.
        if not pg.METADATA.is_file():
            self.skipTest('No hay un clúster privado identificado en este equipo.')
        config = pg.state()
        db = connection.settings_dict
        if (db['HOST'], str(db['PORT']), db['USER']) != ('127.0.0.1', str(config['port']), pg.APP_USER):
            self.skipTest('La base de pruebas no pertenece al clúster privado del proyecto.')
        self.assertEqual(db['NAME'], settings.DATABASES['default']['TEST']['NAME'])
        actor = get_user_model().objects.create_user(username='recovery-data', password='synthetic-only-password')
        org = Organization.objects.create(name='Recuperación sintética 🌎')
        Membership.objects.create(user=actor, organization=org, role='admin')
        project = Project.objects.create(organization=org, name='Synthetic restore', domain='synthetic.example')
        keys = {name: Fernet.generate_key().decode() for name in (
            'TIENDANUBE_ENCRYPTION_KEY','GOOGLE_SEARCH_ENCRYPTION_KEY','GOOGLE_ANALYTICS_ENCRYPTION_KEY')}
        sealed = {key: Fernet(value.encode()).encrypt(b'synthetic-private-credential').decode() for key,value in keys.items()}
        grant = StoreGrant.objects.create(organization=org, store_id='123456', app_slug='synthetic')
        StoreConnection.objects.create(project=project, grant=grant, store_name='Synthetic', language='es',
                                       checked_domain=project.domain, sealed_token=sealed['TIENDANUBE_ENCRYPTION_KEY'])
        SearchConnection.objects.create(project=project, authorized_by=actor, sealed_credentials=sealed['GOOGLE_SEARCH_ENCRYPTION_KEY'])
        AnalyticsConnection.objects.create(project=project, authorized_by=actor, checked_domain=project.domain,
                                           sealed_credentials=sealed['GOOGLE_ANALYTICS_ENCRYPTION_KEY'])
        job = AuditJob.objects.create(project=project, created_by=actor, kind='crawl', status='succeeded',
                                      domain=project.domain, source_connected_at=timezone.now())
        Report.objects.create(job=job, snapshot={'localized': 'Frío, recuperación 🌎'}, html=b'<html>synthetic</html>',
                              pdf=b'%PDF-synthetic-binary\x00\xff', renderer={'test': True})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copyfile(settings.BASE_DIR / 'uv.lock', root / 'uv.lock')
            values = {**keys, 'DJANGO_SECRET_KEY': 'synthetic-secret-key-' * 5, 'DB_ENGINE': 'postgresql',
                      'POSTGRES_DB': db['NAME'], 'POSTGRES_USER': pg.APP_USER,
                      'POSTGRES_HOST': '127.0.0.1', 'POSTGRES_PORT': str(config['port'])}
            recovery.private_file(root / '.env', ('\n'.join(f'{key}={value}' for key,value in values.items())+'\n').encode())
            with patch.object(pg, 'ROOT', root), patch.object(pg, 'DATABASE', db['NAME']), patch.object(pg, 'state', return_value=config):
                original_run = subprocess.run
                def write_during_dump(command, **kwargs):
                    if Path(command[0]).name == 'pg_dump':
                        Project.objects.filter(pk=project.pk).update(name='Changed during backup')
                    return original_run(command, **kwargs)
                with patch.object(recovery.subprocess, 'run', side_effect=write_during_dump):
                    bundle = recovery.create_bundle()
                # A later source write must not invalidate the backup's original consistent snapshot.
                Project.objects.filter(pk=project.pk).update(name='Changed after backup')
                result = recovery.verify_bundle(bundle)
                self.assertFalse(result['application_database_overwritten'])
                self.assertEqual(result['connections_decrypted'], 3)
                self.assertTrue(result['lock_matches_current_checkout'])
                project.refresh_from_db()
                self.assertEqual(project.name, 'Changed after backup')
                self.assertEqual(bytes(Report.objects.get(pk=job.report.pk).pdf), b'%PDF-synthetic-binary\x00\xff')
                # Model an incomplete recovery bundle containing a different encryption key.
                values['GOOGLE_SEARCH_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
                (bundle / 'environment.private').write_text('\n'.join(f'{key}={value}' for key,value in values.items())+'\n')
                manifest = json.loads((bundle / 'manifest.json').read_text())
                manifest['files']['environment.private'] = recovery.file_hash(bundle / 'environment.private')
                (bundle / 'manifest.json').write_text(json.dumps(manifest))
                with self.assertRaises(recovery.RecoveryError):
                    recovery.verify_bundle(bundle)
                with pg.connect(config, admin=True) as admin:
                    remaining = admin.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'restore_seo_tiendanube_%'").fetchone()[0]
                self.assertEqual(remaining, 0)
