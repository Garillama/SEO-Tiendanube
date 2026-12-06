from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from tiendanube.models import StoreConnection
from workspace.access import can_manage, project_for
from workspace.models import Activity, ProjectAccess
from .models import ACTIVE, AuditJob, QueueState


def can_run(user, project):
    return can_manage(user, project.organization) or (
        user.is_authenticated and user.is_active and ProjectAccess.objects.filter(
            project=project, membership__organization=project.organization,
            membership__user=user, role=ProjectAccess.Role.EDITOR,
        ).exists()
    )


def writable_project(actor, project_id):
    # Never rely on a stale request/worker User instance after permission changes.
    current = get_object_or_404(get_user_model(), pk=actor.pk, is_active=True)
    project = project_for(current, project_id)
    if not can_run(current, project):
        raise PermissionDenied
    return current, project


@transaction.atomic
def enqueue(actor, project_id, max_pages, kind=AuditJob.Kind.CATALOG):
    if type(max_pages) is not int or not 2 <= max_pages <= 20:
        raise ValidationError("Elige entre 2 y 20 páginas.")
    if kind not in {AuditJob.Kind.CATALOG, AuditJob.Kind.CRAWL}:
        raise ValidationError("Tipo de trabajo no válido.")
    # Seeded by a data migration, never implicitly created by untrusted requests.
    QueueState.objects.select_for_update().get(pk=1)
    current, project = writable_project(actor, project_id)
    if kind == AuditJob.Kind.CRAWL:
        from crawler.policy import UnsafeURL, domain_name
        try:
            if domain_name(project.domain) != project.domain:
                raise UnsafeURL()
        except UnsafeURL:
            raise ValidationError("Configura un dominio público válido antes de rastrear el proyecto.") from None
    connections = StoreConnection.objects.filter(project=project,
        grant__organization=project.organization, checked_domain=project.domain)
    connection = get_object_or_404(connections) if kind == AuditJob.Kind.CATALOG else connections.first()
    existing = AuditJob.objects.filter(project=project, status__in=ACTIVE).first()
    if existing:
        return existing, False
    active = AuditJob.objects.filter(status__in=ACTIVE)
    if active.count() >= 100 or active.filter(project__organization=project.organization).count() >= 20:
        raise ValidationError("La cola está llena. Espera a que termine o cancela otro trabajo.")
    job = AuditJob.objects.create(project=project, created_by=current, source_connection=connection,
        source_connected_at=connection.connected_at if connection else timezone.now(), domain=project.domain, max_pages=max_pages, kind=kind)
    Activity.objects.create(organization=project.organization, actor=current, action="audit.queued")
    return job, True


@transaction.atomic
def enqueue_diagnosis(actor, project_id, source_id):
    QueueState.objects.select_for_update().get(pk=1)
    current, project = writable_project(actor, project_id)
    source = get_object_or_404(AuditJob, pk=source_id, project=project, kind=AuditJob.Kind.CRAWL)
    if source.active or not source.crawl_records.exists():
        raise ValidationError("Elige un rastreo terminado que tenga capturas guardadas.")
    existing = AuditJob.objects.filter(project=project, status__in=ACTIVE).first()
    if existing:
        return existing, False
    active = AuditJob.objects.filter(status__in=ACTIVE)
    if active.count() >= 100 or active.filter(project__organization=project.organization).count() >= 20:
        raise ValidationError("La cola está llena. Espera a que termine o cancela otro trabajo.")
    job = AuditJob.objects.create(project=project, created_by=current, kind=AuditJob.Kind.DIAGNOSIS,
        source_job=source, source_connection=source.source_connection, source_connected_at=source.source_connected_at,
        domain=source.domain, max_pages=max(2, min(20, source.crawl_records.count())))
    Activity.objects.create(organization=project.organization, actor=current, action="diagnostic.queued")
    return job, True


@transaction.atomic
def cancel(actor, project_id, job_id):
    current, project = writable_project(actor, project_id)
    job = get_object_or_404(AuditJob.objects.select_for_update(), pk=job_id, project=project)
    if job.active and not job.cancel_requested:
        job.cancel_requested = True
        if job.status == AuditJob.Status.QUEUED:
            job.status = AuditJob.Status.CANCELLED
            job.finished_at = timezone.now()
            job.message = "Cancelado antes de comenzar."
        job.save(update_fields=["cancel_requested", "status", "finished_at", "message"])
        Activity.objects.create(organization=project.organization, actor=current, action="audit.cancel_requested")
    return job
