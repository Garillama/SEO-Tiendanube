import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from audits.models import AuditJob, QueueState
from audits.worker import check_job, run_job
from tiendanube import cli, cli_services
from tiendanube.models import CliConnection, ThemeDownload
from workspace.models import Membership, Organization, Project, ProjectAccess

STORE = {'alias': 'shop', 'store_id': '123', 'url': 'https://tienda.example/'}
THEME = {'id': '456', 'name': 'Plantilla original', 'published': True}


class CliAdapterTests(SimpleTestCase):
    def test_metadata_projection_omits_unknown_private_fields(self):
        payload = {'identities': [{'alias': 'shop', 'storeId': 123, 'storeUrl': 'https://tienda.example',
                    'tokens': ['api'], 'accessToken': 'private-never-project'}]}
        with patch('tiendanube.cli.version'), patch('tiendanube.cli.json_command', return_value=payload):
            result = cli.stores()
        self.assertEqual(result[0]['store_id'], '123')
        self.assertNotIn('private', json.dumps(result))

    def test_aliases_cannot_inject_flags_or_commands(self):
        with patch('tiendanube.cli.json_command') as command:
            for alias in ['--token', '../store', 'shop;rm', 'shop\nsecret']:
                with self.assertRaises(cli.CliError):
                    cli.themes(alias)
            command.assert_not_called()

    def test_private_and_traversal_files_are_not_visible(self):
        for path in ['.nuvem', '.env', '.git/config', '../layout.tpl', '/layout.tpl', 'credentials.json', 'secrets.json']:
            self.assertFalse(cli.visible_file(path), path)
        self.assertTrue(cli.visible_file('layouts/layout.tpl'))

    def test_inventory_rejects_symlinks_and_excess_size(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'link.tpl').symlink_to('/etc/passwd')
            with self.assertRaises(cli.CliError):
                cli.inventory(root)
            (root / 'link.tpl').unlink()
            (root / 'large.tpl').write_text('12345')
            with patch('tiendanube.cli.MAX_BYTES', 4), self.assertRaises(cli.CliError):
                cli.inventory(root)

    def test_process_failure_does_not_expose_output(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(TIENDANUBE_CLI_ROOT=Path(directory), TIENDANUBE_CLI_BIN=sys.executable):
            with self.assertRaises(cli.CliError) as problem:
                cli.invoke(['-c', 'import sys; print("private-token"); sys.exit(1)'])
            self.assertNotIn('private-token', str(problem.exception))

    def test_process_is_stopped_when_checkpoint_cancels(self):
        checkpoint = Mock(side_effect=PermissionDenied)
        with tempfile.TemporaryDirectory() as directory, override_settings(TIENDANUBE_CLI_ROOT=Path(directory), TIENDANUBE_CLI_BIN=sys.executable):
            start = time.monotonic()
            with self.assertRaises(PermissionDenied):
                cli.invoke(['-c', 'import time; time.sleep(30)'], checkpoint=checkpoint)
            self.assertLess(time.monotonic() - start, 5)


class ThemeCliTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        QueueState.objects.get_or_create(pk=1)
        users = get_user_model().objects
        cls.operator = users.create(username='cli-operator', is_superuser=True)
        cls.admin = users.create(username='cli-admin')
        cls.viewer = users.create(username='cli-viewer')
        cls.foreign = users.create(username='cli-foreign')
        cls.org = Organization.objects.create(name='CLI A')
        cls.other = Organization.objects.create(name='CLI B')
        Membership.objects.create(user=cls.admin, organization=cls.org, role='admin')
        member = Membership.objects.create(user=cls.viewer, organization=cls.org, role='member')
        Membership.objects.create(user=cls.foreign, organization=cls.other, role='admin')
        cls.project = Project.objects.create(organization=cls.org, name='CLI project', domain='tienda.example')
        ProjectAccess.objects.create(project=cls.project, membership=member, role='viewer')

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings_override = override_settings(TIENDANUBE_CLI_ROOT=Path(self.directory.name) / 'themes')
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        for target, result in [('version', '3.1.0'), ('stores', [STORE]), ('themes', [THEME])]:
            mocked = patch(f'tiendanube.cli.{target}', return_value=result)
            mocked.start()
            self.addCleanup(mocked.stop)

    def connect(self):
        return cli_services.connect(self.operator, self.project.pk, STORE['alias'])

    def enqueue(self):
        self.connect()
        return cli_services.enqueue(self.admin, self.project.pk, THEME['id'])

    def test_connection_works_without_clustok_or_copied_tokens(self):
        connection = self.connect()
        self.assertEqual(connection.store_id, '123')
        self.assertEqual(connection.checked_domain, self.project.domain)
        self.assertNotIn('token', ' '.join(field.name for field in CliConnection._meta.fields))

    def test_only_operator_can_link_global_credentials(self):
        with self.assertRaises(PermissionDenied):
            cli_services.connect(self.admin, self.project.pk, 'shop')

    def test_wrong_domain_and_cross_organization_reuse_are_rejected(self):
        with patch('tiendanube.cli.stores', return_value=[{**STORE, 'url': 'https://other.example'}]):
            with self.assertRaises(ValidationError):
                self.connect()
        other_project = Project.objects.create(organization=self.other, name='Other', domain='tienda.example')
        CliConnection.objects.create(project=other_project, organization=self.other, alias='other', store_id='123', checked_domain='tienda.example')
        with self.assertRaises(ValidationError):
            self.connect()

    def test_viewer_cannot_download_and_foreign_user_cannot_read(self):
        self.connect()
        self.client.force_login(self.viewer)
        response = self.client.post(reverse('theme_cli', args=[self.project.pk]), {'action': 'download', 'theme_id': '456'})
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.foreign)
        self.assertEqual(self.client.get(reverse('theme_cli', args=[self.project.pk])).status_code, 404)

    def test_forms_require_csrf(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.operator)
        self.assertEqual(client.post(reverse('theme_cli', args=[self.project.pk]), {'action': 'stores'}).status_code, 403)

    def test_duplicate_download_and_invalid_theme_are_rejected(self):
        job = self.enqueue()
        with self.assertRaises(ValidationError):
            cli_services.enqueue(self.admin, self.project.pk, '456')
        job.status = AuditJob.Status.CANCELLED
        job.save()
        with self.assertRaises(ValidationError):
            cli_services.enqueue(self.admin, self.project.pk, '999')

    def test_domain_or_connection_change_invalidates_queued_job(self):
        job = self.enqueue()
        CliConnection.objects.filter(project=self.project).update(checked_domain='other.example')
        with self.assertRaises(PermissionDenied):
            check_job(job, time.monotonic() + 60, lambda: False)

    def test_removed_cli_credential_blocks_download(self):
        job = self.enqueue()
        job.status = AuditJob.Status.RUNNING
        job.save()
        with patch('tiendanube.cli.stores', return_value=[]), patch('tiendanube.cli.download') as download:
            run_job(Mock(), job)
        job.refresh_from_db()
        self.assertEqual(job.status, AuditJob.Status.FAILED)
        download.assert_not_called()

    def test_full_worker_flow_saves_safe_snapshot_and_escaped_view(self):
        job = self.enqueue()
        job.status = AuditJob.Status.RUNNING
        job.save()
        def download(alias, theme_id, directory, checkpoint):
            checkpoint()
            directory.mkdir(parents=True)
            (directory / 'layout.tpl').write_text('<script>alert("test")</script>')
            (directory / '.nuvem').write_text('private-token')
            return cli.inventory(directory)
        with patch('tiendanube.cli.download', side_effect=download):
            run_job(Mock(), job)
        job.refresh_from_db()
        row = ThemeDownload.objects.get(job=job)
        self.assertEqual(job.status, AuditJob.Status.SUCCEEDED)
        self.assertTrue(row.complete)
        self.assertEqual(len(row.manifest), 1)
        self.client.force_login(self.admin)
        url = reverse('theme_snapshot', args=[self.project.pk, job.pk])
        response = self.client.get(url, {'file': 'layout.tpl'})
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(')
        self.assertNotContains(response, 'private-token')
        for path in ['.nuvem', '../layout.tpl', '/etc/passwd']:
            self.assertContains(self.client.get(url, {'file': path}), 'no está disponible')
        self.client.force_login(self.foreign)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_browser_rejects_symlink_even_if_file_is_in_manifest(self):
        job = self.enqueue()
        row = job.theme_download
        directory = cli.root() / str(job.pk)
        directory.mkdir()
        (directory / 'layout.tpl').symlink_to('/etc/passwd')
        row.complete = True
        row.manifest = [{'path': 'layout.tpl', 'bytes': 12}]
        with self.assertRaises(cli.CliError):
            cli_services.read_file(row, 'layout.tpl')

    def test_operator_sees_store_and_theme_choices(self):
        self.client.force_login(self.operator)
        url = reverse('theme_cli', args=[self.project.pk])
        self.assertContains(self.client.post(url, {'action': 'stores'}), 'Vincular esta tienda')
        self.connect()
        self.assertContains(self.client.post(url, {'action': 'themes'}), 'Plantilla original')
        self.assertContains(self.client.get(reverse('project', args=[self.project.pk])), 'Conectar CLI y explorar plantillas')

    def test_opening_page_never_starts_cli_even_if_unavailable(self):
        self.client.force_login(self.operator)
        with patch('tiendanube.cli.version', side_effect=cli.CliError('CLI unavailable')) as version, patch('tiendanube.cli.invoke') as invoke:
            response = self.client.get(reverse('theme_cli', args=[self.project.pk]))
        self.assertContains(response, 'Comprobar instalación del CLI')
        version.assert_not_called()
        invoke.assert_not_called()

    def test_version_check_is_explicit_and_requires_permission(self):
        url = reverse('theme_cli', args=[self.project.pk])
        self.client.force_login(self.admin)
        with patch('tiendanube.cli.version', return_value='3.1.0') as version:
            self.assertContains(self.client.post(url, {'action': 'check'}), 'CLI 3.1.0 disponible')
            version.assert_called_once()
        self.client.force_login(self.viewer)
        with patch('tiendanube.cli.version') as version:
            self.assertEqual(self.client.post(url, {'action': 'check'}).status_code, 403)
            version.assert_not_called()

    def test_disconnect_does_not_require_a_working_cli(self):
        self.connect()
        self.client.force_login(self.operator)
        with patch('tiendanube.cli.version', side_effect=cli.CliError('CLI unavailable')) as version:
            response = self.client.post(reverse('theme_cli', args=[self.project.pk]), {'action': 'disconnect'})
            version.assert_not_called()
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CliConnection.objects.filter(project=self.project).exists())
