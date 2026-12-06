import hashlib
import json
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from audits.models import ACTIVE, AuditJob, QueueState, WebQuality
from audits.services import writable_project
from workspace.models import Activity
from .results import MAX_REPORT, QualityError, project_result, target


def admit(project):
    existing = AuditJob.objects.filter(project=project, status__in=ACTIVE).first()
    if existing:
        return existing
    active = AuditJob.objects.filter(status__in=ACTIVE)
    if active.count() >= 100 or active.filter(project__organization=project.organization).count() >= 20:
        raise ValidationError('La cola está llena. Espera a que termine otro trabajo.')
    return None


@transaction.atomic
def enqueue(actor, project_id, url, strategy):
    QueueState.objects.select_for_update().get(pk=1)
    actor, project = writable_project(actor, project_id)
    url = target(url, project.domain)
    if strategy not in {'mobile', 'desktop'}:
        raise QualityError()
    existing = admit(project)
    if existing:
        return existing, False
    job = AuditJob.objects.create(project=project, created_by=actor, kind=AuditJob.Kind.QUALITY,
                                  domain=project.domain, source_connected_at=timezone.now(), max_pages=2)
    WebQuality.objects.create(job=job, requested_url=url, strategy=strategy, source='pagespeed')
    Activity.objects.create(organization=project.organization, actor=actor, action='quality.queued')
    return job, True


@transaction.atomic
def import_report(actor, project_id, raw):
    QueueState.objects.select_for_update().get(pk=1)
    actor, project = writable_project(actor, project_id)
    if not isinstance(raw, bytes) or len(raw) > MAX_REPORT:
        raise QualityError()
    try:
        payload = json.loads(raw)
        lhr = payload.get('lighthouseResult', payload)
        requested = lhr['requestedUrl']
    except (ValueError, UnicodeError, KeyError, TypeError, AttributeError, RecursionError):
        raise QualityError() from None
    result = project_result(payload, requested, project.domain)
    existing = admit(project)
    if existing:
        raise ValidationError('El proyecto tiene un trabajo activo. Espera a que termine antes de importar otro reporte.')
    result['input_sha256'] = hashlib.sha256(raw).hexdigest()
    job = AuditJob.objects.create(project=project, created_by=actor, kind=AuditJob.Kind.QUALITY, domain=project.domain,
                source_connected_at=timezone.now(), max_pages=2, status=AuditJob.Status.SUCCEEDED,
                pages_processed=1, items_processed=len(result['issues']), finished_at=timezone.now(),
                summary={'quality': {'complete': True, 'source': 'import'}},
                message='Reporte aportado por el usuario; no se ejecutó una prueba nueva ni se verificó su autenticidad.')
    WebQuality.objects.create(job=job, requested_url=result['requested_url'], strategy=result['strategy'],
                              source='import', result=result, collected_at=timezone.now())
    Activity.objects.create(organization=project.organization, actor=actor, action='quality.imported')
    return job


def run(guard, job, deadline, stop):
    from audits.worker import check_job, finish
    from .providers import pagespeed
    def checkpoint():
        guard.check()
        current = AuditJob.objects.get(pk=job.pk)
        check_job(current, deadline, stop)
        return current
    current = checkpoint()
    row = current.web_quality
    url = target(row.requested_url, current.domain)
    payload = pagespeed(url, row.strategy, checkpoint)
    result = project_result(payload, url, current.domain, row.strategy)
    checkpoint()
    with transaction.atomic():
        current = AuditJob.objects.select_for_update().get(pk=job.pk)
        check_job(current, deadline, stop)
        saved = WebQuality.objects.filter(job=current, requested_url=url, strategy=row.strategy, source='pagespeed').update(result=result, collected_at=timezone.now())
        if saved != 1:
            raise QualityError()
        current.pages_processed = 1
        current.items_processed = len(result['issues'])
        current.summary = {'quality': {'complete': True, 'source': 'pagespeed'}}
        current.heartbeat_at = timezone.now()
        current.save(update_fields=['pages_processed', 'items_processed', 'summary', 'heartbeat_at'])
    finish(guard, job.pk, AuditJob.Status.SUCCEEDED, 'Auditoría de una URL guardada. Las puntuaciones describen esta prueba y no garantizan indexación ni posiciones.')
