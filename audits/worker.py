"""Single PostgreSQL session owns execution. No queue work runs in HTTP requests."""
from contextlib import contextmanager
import time

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.http import Http404
from django.utils import timezone

from tiendanube.models import StoreConnection
from tiendanube.providers import ProviderError
from tiendanube.services import catalog_client
from workspace.models import Activity
from .models import AuditJob, AuditPage
from .services import writable_project

LOCK_KEY = 73472681082
MAX_SECONDS = 300
SAFE_FIELDS = ("id", "name", "handle", "visibility", "seo_title", "seo_description")


class WorkerBusy(Exception):
    pass


class StopJob(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class SessionGuard:
    def __init__(self):
        self.session = connection.connection

    def check(self):
        if connection.connection is not self.session or self.session.closed:
            raise DatabaseError("Worker database session ended")


@contextmanager
def worker_lock():
    if connection.vendor != "postgresql":
        raise WorkerBusy("El trabajador requiere PostgreSQL; SQLite solo sirve como prototipo del panel.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
        if not cursor.fetchone()[0]:
            raise WorkerBusy("Ya hay un trabajador activo en esta base de datos.")
    guard = SessionGuard()
    try:
        yield guard
    finally:
        # Never reconnect after losing ownership. Session termination releases the lock.
        if connection.connection is guard.session and not guard.session.closed:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])
            except DatabaseError:
                pass


def recover_interrupted(guard):
    guard.check()
    # With exclusive ownership, no previous worker can still own a running job.
    for job in AuditJob.objects.filter(status=AuditJob.Status.RUNNING).iterator():
        finish(guard, job.pk, AuditJob.Status.FAILED,
            "La ejecución se interrumpió. Los resultados parciales se conservan; inicia otro trabajo para repetir la lectura.")


def claim_next(guard):
    guard.check()
    with transaction.atomic():
        job = AuditJob.objects.select_for_update().filter(status=AuditJob.Status.QUEUED).order_by("created_at", "id").first()
        if job is None:
            return None
        job.status = AuditJob.Status.RUNNING
        job.started_at = job.heartbeat_at = timezone.now()
        job.save(update_fields=["status", "started_at", "heartbeat_at"])
        return job


def check_job(job, deadline, stop):
    if job.cancel_requested:
        raise StopJob(AuditJob.Status.CANCELLED, "Cancelado. Se conservan las páginas que ya se habían guardado.")
    if stop():
        raise StopJob(AuditJob.Status.FAILED, "El trabajador se detuvo. Se conservan los resultados parciales.")
    if time.monotonic() >= deadline:
        raise StopJob(AuditJob.Status.FAILED, "Se alcanzó el límite de tiempo de 5 minutos. Se conservan los resultados parciales.")
    if not job.created_by_id:
        raise PermissionDenied
    actor = get_user_model().objects.get(pk=job.created_by_id)
    _, project = writable_project(actor, job.project_id)
    if job.kind == AuditJob.Kind.SOURCE:
        from tiendanube.source_services import check
        check(job)
        return actor
    if job.kind == AuditJob.Kind.THEME:
        from tiendanube.cli_services import check
        check(job)
        return actor
    if job.kind in {AuditJob.Kind.CRAWL, AuditJob.Kind.QUALITY}:
        if project.domain != job.domain:
            raise PermissionDenied
        return actor
    if job.kind == AuditJob.Kind.ANALYTICS:
        from analytics.services import check
        check(job)
        return actor
    if job.kind == AuditJob.Kind.REPORT:
        from reporting.services import SOURCE_KINDS
        if not AuditJob.objects.filter(pk=job.source_job_id, project=project, kind__in=SOURCE_KINDS).exclude(status__in=("queued", "running")).exists():
            raise PermissionDenied
        baseline = job.report.baseline
        if baseline and (baseline.project_id != project.pk or baseline.active):
            raise PermissionDenied
        return actor
    if job.kind in {AuditJob.Kind.SEARCH, AuditJob.Kind.INSPECT}:
        from searchconsole.services import property_matches
        from searchconsole.worker import check_connection
        if project.domain != job.domain or not property_matches(job.search_snapshot.property_url, project.domain):
            raise PermissionDenied
        check_connection(job)
        return actor
    if job.kind == AuditJob.Kind.DIAGNOSIS:
        if project.domain != job.domain or not job.source_job_id or not AuditJob.objects.filter(pk=job.source_job_id, project=project,
                kind=AuditJob.Kind.CRAWL, domain=job.domain).exclude(status__in=("queued", "running")).exists():
            raise PermissionDenied
        return actor
    if project.domain != job.domain or not job.source_connection_id or not StoreConnection.objects.filter(
        pk=job.source_connection_id, project=project, connected_at=job.source_connected_at,
        checked_domain=job.domain, grant__organization=project.organization,
    ).exists():
        raise PermissionDenied
    return actor


def finish(guard, job_id, status, message=""):
    guard.check()
    with transaction.atomic():
        job = AuditJob.objects.select_for_update().filter(pk=job_id, status=AuditJob.Status.RUNNING).first()
        if job is None:
            return
        if job.cancel_requested:
            status, message = AuditJob.Status.CANCELLED, "Cancelado. Los resultados guardados se conservan."
        job.status, job.message = status, message
        job.finished_at = job.heartbeat_at = timezone.now()
        job.save(update_fields=["status", "message", "finished_at", "heartbeat_at"])
        Activity.objects.create(organization_id=job.project.organization_id, action="audit.finished")


def run_job(guard, job, *, stop=lambda: False):
    deadline = time.monotonic() + MAX_SECONDS
    positions = {"products": 1, "categories": 1}
    try:
        if job.kind == AuditJob.Kind.SOURCE:
            from tiendanube.source_services import run
            from tiendanube.cli import CliError
            from django.core.exceptions import ValidationError
            try:
                run(guard, job, deadline, stop)
            except (CliError, ValidationError) as problem:
                message = ' '.join(problem.messages) if isinstance(problem, ValidationError) else str(problem)
                finish(guard, job.pk, AuditJob.Status.FAILED, message)
            return
        if job.kind == AuditJob.Kind.THEME:
            from tiendanube.cli_services import run
            from tiendanube.cli import CliError
            try:
                run(guard, job, deadline, stop)
            except CliError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        if job.kind == AuditJob.Kind.QUALITY:
            from quality.services import run
            from quality.results import QualityError
            try:
                run(guard, job, deadline, stop)
            except QualityError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        if job.kind == AuditJob.Kind.ANALYTICS:
            from analytics.services import run
            from searchconsole.providers import SearchError
            try:
                run(guard, job, deadline, stop)
            except SearchError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        if job.kind == AuditJob.Kind.REPORT:
            from reporting.services import run_report
            from reporting.pdf import ReportError
            try:
                run_report(guard, job, deadline, stop)
            except ReportError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        if job.kind in {AuditJob.Kind.SEARCH, AuditJob.Kind.INSPECT}:
            from searchconsole.worker import run_import
            from searchconsole.providers import SearchError
            try:
                run_import(guard, job, deadline, stop)
            except SearchError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        if job.kind == AuditJob.Kind.DIAGNOSIS:
            from diagnostics.services import run_saved
            run_saved(guard, job, deadline, stop)
            return
        if job.kind == AuditJob.Kind.CRAWL:
            from .crawl_worker import run_crawl
            from crawler.process import CrawlError
            try:
                run_crawl(guard, job, deadline, stop)
            except CrawlError as problem:
                finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
            return
        while any(positions.values()):
            for resource in positions:
                if positions[resource] is None:
                    continue
                guard.check()
                current = AuditJob.objects.get(pk=job.pk)
                actor = check_job(current, deadline, stop)
                if current.pages_processed >= current.max_pages:
                    finish(guard, job.pk, AuditJob.Status.LIMITED, "Se alcanzó el límite configurado. La lectura del catálogo es parcial.")
                    return
                client, language = catalog_client(actor, current.project_id)
                result = client.catalog(resource, positions[resource], language)
                if len(result["items"]) > 30:
                    raise ProviderError("unavailable")
                guard.check()
                with transaction.atomic():
                    current = AuditJob.objects.select_for_update().get(pk=job.pk)
                    # Discard an in-flight response if authorization, source or cancellation changed.
                    check_job(current, deadline, stop)
                    items = [{key: item.get(key) for key in SAFE_FIELDS} for item in result["items"]]
                    AuditPage.objects.create(job=current, resource=resource, number=positions[resource],
                        items=items, total_reported=result["total"], language=result["language"])
                    current.pages_processed += 1
                    current.items_processed += len(items)
                    positions[resource] = result["next_page"]
                    previous = current.summary.get(resource, {}).get("items", 0)
                    current.summary[resource] = {"items": previous + len(items), "complete": positions[resource] is None}
                    current.heartbeat_at = timezone.now()
                    current.save(update_fields=["pages_processed", "items_processed", "summary", "heartbeat_at"])
        finish(guard, job.pk, AuditJob.Status.SUCCEEDED, "Se consultaron todas las páginas informadas por el proveedor durante esta lectura.")
    except StopJob as problem:
        finish(guard, job.pk, problem.status, problem.message)
    except ProviderError as problem:
        finish(guard, job.pk, AuditJob.Status.FAILED, str(problem))
    except (PermissionDenied, Http404, get_user_model().DoesNotExist):
        finish(guard, job.pk, AuditJob.Status.FAILED, "El proyecto, sus permisos o su conexión cambiaron. Revisa la configuración antes de repetir.")
    except AuditJob.DoesNotExist:
        return  # Project deletion also removes its jobs and results.
    except DatabaseError:
        raise  # Losing the database session must terminate the worker, never reconnect/replay.
    except Exception:
        # Never persist exception bodies, request headers, tokens or raw provider responses.
        finish(guard, job.pk, AuditJob.Status.FAILED, "Ocurrió un error interno. Se conservaron los resultados parciales; revisa la configuración antes de repetir.")
