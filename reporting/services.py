import hashlib
import json
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from audits.models import ACTIVE, AuditJob, QueueState
from audits.services import writable_project
from workspace.models import Activity
from .models import Report

SOURCE_KINDS = {'catalog','crawl','diagnosis','search','inspect','analytics','quality'}


@transaction.atomic
def enqueue(actor, project_id, source_id, baseline_id=None):
    QueueState.objects.select_for_update().get(pk=1)
    actor,project=writable_project(actor,project_id)
    source=get_object_or_404(AuditJob,pk=source_id,project=project,kind__in=SOURCE_KINDS)
    if source.active:
        raise ValidationError('Selecciona una lectura que ya haya terminado.')
    baseline=None
    if baseline_id:
        baseline=get_object_or_404(AuditJob,pk=baseline_id,project=project,kind__in=SOURCE_KINDS)
        if baseline.active or baseline.pk==source.pk:
            raise ValidationError('La comparación necesita otra lectura terminada del mismo proyecto.')
    existing=AuditJob.objects.filter(project=project,status__in=ACTIVE).first()
    if existing:
        return existing,False
    active=AuditJob.objects.filter(status__in=ACTIVE)
    if active.count()>=100 or active.filter(project__organization=project.organization).count()>=20:
        raise ValidationError('La cola está llena. Espera a que termine otro trabajo.')
    job=AuditJob.objects.create(project=project,created_by=actor,kind=AuditJob.Kind.REPORT,source_job=source,
        source_connected_at=source.source_connected_at,domain=source.domain,max_pages=2)
    Report.objects.create(job=job,baseline=baseline)
    Activity.objects.create(organization=project.organization,actor=actor,action='report.queued')
    return job,True


def digest(content):
    return hashlib.sha256(content).hexdigest()


def snapshot_hash(data):
    return digest(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())


def run_report(guard,job,deadline,stop):
    from audits.worker import check_job,finish
    from .snapshot import build
    from .documents import render
    from .pdf import export
    def checkpoint():
        guard.check()
        check_job(AuditJob.objects.get(pk=job.pk),deadline,stop)
    checkpoint()
    current=AuditJob.objects.select_related('source_job__project','report__baseline').get(pk=job.pk)
    data=build(current.source_job,current.report.baseline)
    fingerprint=snapshot_hash(data)
    generated_at=timezone.now()
    html=render(data,fingerprint,generated_at)
    if len(html)>1500*1024:
        raise ValidationError('La selección supera el tamaño de un reporte. Usa una muestra menor.')
    checkpoint()
    with transaction.atomic():
        current=AuditJob.objects.select_for_update().get(pk=job.pk)
        checkpoint()
        report=current.report
        report.snapshot,report.content_hash,report.html,report.html_hash=data,fingerprint,html,digest(html)
        report.generated_at=generated_at
        report.save(update_fields=['snapshot','content_hash','html','html_hash','generated_at'])
        current.pages_processed=1
        current.summary={'report':{'html_ready':True,'pdf_ready':False,'source':str(current.source_job_id),'version':report.template_version}}
        current.heartbeat_at=timezone.now()
        current.save(update_fields=['pages_processed','summary','heartbeat_at'])
    pdf,metadata=export(html,checkpoint)
    checkpoint()
    with transaction.atomic():
        current=AuditJob.objects.select_for_update().get(pk=job.pk)
        checkpoint()
        report=current.report
        report.pdf,report.pdf_hash,report.renderer=pdf,digest(pdf),metadata
        report.save(update_fields=['pdf','pdf_hash','renderer'])
        current.pages_processed=2
        current.items_processed=1
        current.summary['report']['pdf_ready']=True
        current.heartbeat_at=timezone.now()
        current.save(update_fields=['pages_processed','items_processed','summary','heartbeat_at'])
    finish(guard,job.pk,AuditJob.Status.SUCCEEDED,'Reporte HTML y PDF guardados a partir de la evidencia seleccionada. No se consultaron tiendas ni proveedores externos.')
