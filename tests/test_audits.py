from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import DatabaseError, IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.http import Http404
from django.utils import timezone

from audits.models import AuditJob, AuditPage, QueueState
from audits.services import cancel, enqueue
from audits.worker import LOCK_KEY, WorkerBusy, claim_next, recover_interrupted, run_job, worker_lock
from tiendanube.models import StoreConnection, StoreGrant
from tiendanube.providers import ProviderError
from workspace.models import Membership, Organization, Project, ProjectAccess

KEY = Fernet.generate_key().decode()


class AuditFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        QueueState.objects.get_or_create(pk=1)
        cls.admin = get_user_model().objects.create_user(username="jobs-admin")
        cls.viewer = get_user_model().objects.create_user(username="jobs-viewer")
        cls.editor = get_user_model().objects.create_user(username="jobs-editor")
        cls.other = get_user_model().objects.create_user(username="jobs-other")
        cls.organization = Organization.objects.create(name="Jobs organization")
        cls.foreign = Organization.objects.create(name="Foreign organization")
        Membership.objects.create(organization=cls.organization, user=cls.admin, role="admin")
        Membership.objects.create(organization=cls.foreign, user=cls.other, role="admin")
        cls.project = Project.objects.create(organization=cls.organization, name="Jobs project", domain="tienda.example")
        for user, role in [(cls.viewer, "viewer"), (cls.editor, "editor")]:
            membership = Membership.objects.create(organization=cls.organization, user=user)
            ProjectAccess.objects.create(project=cls.project, membership=membership, role=role)
        grant = StoreGrant.objects.create(organization=cls.organization, store_id="123", app_slug="clustok")
        cls.store = StoreConnection.objects.create(project=cls.project, grant=grant, store_name="Shop", language="es",
            checked_domain=cls.project.domain, sealed_token=Fernet(KEY.encode()).encrypt(b"private-job-token").decode())

    def create_job(self, pages=4, actor=None):
        return enqueue(actor or self.admin, self.project.pk, pages)[0]


@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class AuditAdmissionTests(AuditFixture):
    def test_enqueue_never_contacts_provider_and_duplicate_reuses_original_budget(self):
        with patch("tiendanube.providers.TiendanubeClient.catalog") as provider:
            job, created = enqueue(self.admin, self.project.pk, 4)
            duplicate, created_again = enqueue(self.editor, self.project.pk, 20)
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(job.pk, duplicate.pk)
        self.assertEqual(duplicate.max_pages, 4)
        provider.assert_not_called()

    def test_database_also_rejects_duplicate_active_job(self):
        job = self.create_job()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditJob.objects.create(project=self.project, source_connected_at=job.source_connected_at, domain=job.domain)

    def test_viewer_and_foreign_organization_cannot_schedule_or_cancel(self):
        job = self.create_job()
        for actor in [self.viewer, self.other]:
            self.client.force_login(actor)
            for url in [reverse("audit_jobs", args=[self.project.pk]), reverse("audit_cancel", args=[self.project.pk, job.pk])]:
                self.assertIn(self.client.post(url, {"max_pages": 4}).status_code, [403, 404])
        job.refresh_from_db()
        self.assertFalse(job.cancel_requested)

    def test_permissions_are_reloaded_from_database(self):
        get_user_model().objects.filter(pk=self.admin.pk).update(is_active=False)
        with self.assertRaises(Http404):
            self.create_job()
        self.assertEqual(AuditJob.objects.count(), 0)

    def test_invalid_budgets_and_full_organization_queue_are_rejected(self):
        for count in [0, 1, 21, True, "4"]:
            with self.assertRaises(ValidationError):
                enqueue(self.admin, self.project.pk, count)
        for index in range(20):
            project = Project.objects.create(organization=self.organization, name=str(index))
            AuditJob.objects.create(project=project, source_connected_at=self.store.connected_at, domain="example.test")
        with self.assertRaises(ValidationError):
            self.create_job()

    def test_queued_cancel_is_immediate_idempotent_and_allows_a_new_job(self):
        job = self.create_job()
        cancelled = cancel(self.editor, self.project.pk, job.pk)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNotNone(cancelled.finished_at)
        cancel(self.editor, self.project.pk, job.pk)
        self.assertNotEqual(self.create_job().pk, job.pk)

    def test_results_are_scoped_escaped_and_never_expose_credentials(self):
        job = self.create_job()
        AuditPage.objects.create(job=job, resource="products", number=1, language="es", items=[{
            "name": "<script>attack()</script>", "handle": "producto", "seo_title": "", "seo_description": None,
        }])
        self.client.force_login(self.viewer)
        url = reverse("audit_job", args=[self.project.pk, job.pk])
        page = self.client.get(url)
        self.assertContains(page, "&lt;script&gt;")
        self.assertNotContains(page, "<script>attack()")
        self.assertNotContains(page, "private-job-token")
        self.assertNotContains(page, "Cancelar trabajo")
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_polling_stops_at_terminal_status_and_history_restore_is_full_html(self):
        job = self.create_job()
        self.client.force_login(self.admin)
        url = reverse("audit_job", args=[self.project.pk, job.pk])
        self.assertContains(self.client.get(url, HTTP_HX_REQUEST="true"), 'hx-trigger="every 3s"')
        cancel(self.admin, self.project.pk, job.pk)
        self.assertNotContains(self.client.get(url, HTTP_HX_REQUEST="true"), "hx-trigger")
        self.assertContains(self.client.get(url, HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true"), "<!doctype html>")

    def test_mutations_require_post_and_csrf_and_reads_never_run_work(self):
        job = self.create_job()
        self.client.force_login(self.admin)
        with patch("tiendanube.providers.TiendanubeClient.catalog") as provider:
            self.client.get(reverse("audit_jobs", args=[self.project.pk]))
            self.client.get(reverse("audit_job", args=[self.project.pk, job.pk]))
            provider.assert_not_called()
        url = reverse("audit_cancel", args=[self.project.pk, job.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(url).status_code, 403)


@skipUnless(settings.DB_ENGINE == "postgresql", "La ejecución de la cola requiere PostgreSQL")
@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class AuditWorkerTests(AuditFixture):
    def response(self, resource, page, language):
        return {"items": [{"id": page, "name": resource, "handle": resource, "seo_title": "", "seo_description": None,
            "visibility": "Visible", "description": "Do not persist raw HTML", "secret": "private-job-token"}],
            "page": page, "next_page": None, "previous_page": None, "total": 1, "language": language}

    def execute(self, job, response=None, **kwargs):
        with worker_lock() as guard, patch("tiendanube.providers.TiendanubeClient.catalog", side_effect=response or self.response) as provider:
            claimed = claim_next(guard)
            self.assertEqual(claimed.pk, job.pk)
            run_job(guard, claimed, **kwargs)
        job.refresh_from_db()
        return provider

    def test_worker_collects_both_resources_and_only_whitelisted_evidence(self):
        job = self.create_job()
        self.execute(job)
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.pages_processed, 2)
        self.assertEqual(job.items_processed, 2)
        self.assertTrue(job.summary["categories"]["complete"])
        self.assertEqual(job.pages.count(), 2)
        text = str(list(job.pages.values_list("items", flat=True)))
        self.assertNotIn("private-job-token", text)
        self.assertNotIn("Do not persist", text)

    def test_budget_is_partial_and_does_not_claim_full_completion(self):
        job = self.create_job(2)
        def paginated(resource, page, language):
            result = self.response(resource, page, language)
            result["next_page"] = page + 1
            return result
        provider = self.execute(job, paginated)
        self.assertEqual(provider.call_count, 2)
        self.assertEqual(job.status, "limited")
        self.assertEqual(job.pages_processed, 2)
        self.assertFalse(job.summary["products"]["complete"])

    def test_cancellation_during_request_discards_that_response(self):
        job = self.create_job()
        def cancelling(resource, page, language):
            cancel(self.editor, self.project.pk, job.pk)
            return self.response(resource, page, language)
        provider = self.execute(job, cancelling)
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(job.status, "cancelled")
        self.assertEqual(job.pages.count(), 0)

    def test_revoked_role_during_request_prevents_storage_and_next_request(self):
        job = self.create_job(actor=self.editor)
        def revoking(resource, page, language):
            ProjectAccess.objects.filter(project=self.project, membership__user=self.editor).update(role="viewer")
            return self.response(resource, page, language)
        provider = self.execute(job, revoking)
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.pages.count(), 0)

    def test_changed_connection_domain_and_archive_stop_before_network(self):
        changes = [lambda: StoreConnection.objects.filter(pk=self.store.pk).update(connected_at=timezone.now()),
            lambda: Project.objects.filter(pk=self.project.pk).update(domain="changed.example"),
            lambda: Project.objects.filter(pk=self.project.pk).update(archived=True)]
        # Each subcase uses a fresh job and restores project/connection identity.
        for change in changes:
            job = self.create_job()
            change()
            provider = self.execute(job)
            provider.assert_not_called()
            self.assertEqual(job.status, "failed")
            Project.objects.filter(pk=self.project.pk).update(domain="tienda.example", archived=False)
            self.store.refresh_from_db()

    def test_provider_rate_limit_keeps_prior_pages_without_retry(self):
        job = self.create_job()
        def limited(resource, page, language):
            if resource == "categories":
                raise ProviderError("rate_limited")
            return self.response(resource, page, language)
        provider = self.execute(job, limited)
        self.assertEqual(provider.call_count, 2)
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.pages.count(), 1)
        self.assertIn("límite de consultas", job.message)

    def test_internal_exception_text_is_never_saved(self):
        job = self.create_job()
        def broken(*args):
            raise RuntimeError("private-job-token confidential response")
        self.execute(job, broken)
        self.assertEqual(job.status, "failed")
        self.assertNotIn("private-job-token", job.message)

    def test_time_limit_and_shutdown_do_not_start_requests(self):
        job = self.create_job()
        with patch("audits.worker.time.monotonic", side_effect=[0, 301]):
            provider = self.execute(job)
        provider.assert_not_called()
        self.assertIn("tiempo", job.message)
        other = self.create_job()
        provider = self.execute(other, stop=lambda: True)
        provider.assert_not_called()
        self.assertEqual(other.status, "failed")

    def test_orphan_recovery_preserves_evidence_and_does_not_requeue(self):
        job = self.create_job()
        with worker_lock() as guard:
            claim_next(guard)
        AuditPage.objects.create(job=job, resource="products", number=1, items=[], language="es")
        with worker_lock() as guard:
            recover_interrupted(guard)
            self.assertIsNone(claim_next(guard))
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertIn("interrumpió", job.message)
        self.assertEqual(job.pages.count(), 1)

    def test_second_database_session_cannot_acquire_worker_lock(self):
        other = connection.copy(alias="audit_contender")
        try:
            with worker_lock():
                with other.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
                    self.assertFalse(cursor.fetchone()[0])
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
                self.assertTrue(cursor.fetchone()[0])
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])
        finally:
            other.close()

    def test_once_command_processes_one_job_and_leaves_no_worker(self):
        job = self.create_job()
        with patch("tiendanube.providers.TiendanubeClient.catalog", side_effect=self.response):
            call_command("audit_worker", once=True, stdout=StringIO())
        job.refresh_from_db()
        self.assertEqual(job.status, "succeeded")
        with worker_lock():
            pass

    def test_missing_database_lock_support_is_explicit(self):
        with patch.object(connection, "vendor", "sqlite"), self.assertRaises(WorkerBusy):
            with worker_lock():
                self.fail("SQLite must not pretend to protect concurrent workers")

    def test_session_loss_is_not_caught_as_a_recoverable_job_error(self):
        job = self.create_job()
        with worker_lock() as guard, patch.object(guard, "check", side_effect=DatabaseError("lost")):
            with self.assertRaises(DatabaseError):
                run_job(guard, job)

    def test_oversized_provider_page_is_rejected_before_persistence(self):
        job = self.create_job()
        def excessive(resource, page, language):
            data = self.response(resource, page, language)
            data["items"] *= 31
            return data
        self.execute(job, excessive)
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.pages.count(), 0)

    def test_deleted_project_during_request_is_not_recreated(self):
        job = self.create_job()
        def deleting(resource, page, language):
            Project.objects.filter(pk=self.project.pk).delete()
            return self.response(resource, page, language)
        with worker_lock() as guard, patch("tiendanube.providers.TiendanubeClient.catalog", side_effect=deleting):
            run_job(guard, claim_next(guard))
        self.assertFalse(AuditJob.objects.filter(pk=job.pk).exists())


@skipUnless(settings.DB_ENGINE == "postgresql", "Prueba de concurrencia real PostgreSQL")
class AuditConcurrentAdmissionTests(TransactionTestCase):
    def setUp(self):
        AuditFixture.setUpTestData.__func__(type(self))

    def test_simultaneous_submissions_from_two_sessions_create_only_one_job(self):
        barrier = Barrier(2)
        def submit():
            try:
                actor = get_user_model().objects.get(pk=self.admin.pk)
                barrier.wait(timeout=5)
                job, created = enqueue(actor, self.project.pk, 4)
                return str(job.pk), created
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(sum(created for _, created in results), 1)
        self.assertEqual(AuditJob.objects.count(), 1)
