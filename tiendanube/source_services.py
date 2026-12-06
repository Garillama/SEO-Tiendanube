"""Local source correlation and human-reviewable proposals; no remote writes."""
import difflib
import json

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from audits.models import ACTIVE, AuditJob, Finding, QueueState
from audits.services import writable_project
from workspace.models import Activity
from . import cli, cli_services, source_engine as engine
from .models import CodeProposal, SourceMatch, SourceReview, ThemeDownload

MAX_EDIT = 128 * 1024


def findings_for(audit):
    return Finding.objects.filter(diagnostic__job=audit).select_related('diagnostic__record').defer(
        'diagnostic__record__body', 'diagnostic__record__metadata', 'diagnostic__record__links',
        'diagnostic__facts').order_by('priority', 'id')


def audit_hash(audit):
    return engine.digest(json.dumps({'domain': audit.domain, 'count': findings_for(audit).count(),
        'findings': [(row.pk, engine.finding_hash(row)) for row in findings_for(audit)[:engine.MAX_FINDINGS]]}, sort_keys=True))


def validate_sources(project, audit, download):
    if (audit is None or audit.project_id != project.pk or audit.domain != project.domain
            or audit.kind not in {AuditJob.Kind.CRAWL, AuditJob.Kind.DIAGNOSIS}
            or audit.status not in {AuditJob.Status.SUCCEEDED, AuditJob.Status.LIMITED}
            or not audit.summary.get('diagnostic', {}).get('complete')
            or download.job.project_id != project.pk or download.job.domain != project.domain
            or download.job.kind != AuditJob.Kind.THEME
            or not download.complete or download.job.status != AuditJob.Status.SUCCEEDED):
        raise ValidationError('Selecciona una auditoría terminada y una copia completa del mismo proyecto y dominio.')


@transaction.atomic
def enqueue(actor, project_id, audit_id, download_id):
    QueueState.objects.select_for_update().get(pk=1)
    actor, project = writable_project(actor, project_id)
    audit = get_object_or_404(AuditJob, pk=audit_id, project=project)
    download = get_object_or_404(ThemeDownload.objects.select_related('job'), pk=download_id, job__project=project)
    validate_sources(project, audit, download)
    if not findings_for(audit).exists():
        raise ValidationError('Esta auditoría no tiene hallazgos para relacionar.')
    from quality.services import admit
    if admit(project):
        raise ValidationError('Ya hay un trabajo activo. Espera a que termine o cancélalo.')
    job = AuditJob.objects.create(project=project, created_by=actor, domain=project.domain,
        kind=AuditJob.Kind.SOURCE, source_job=audit, source_connected_at=download.job.created_at, max_pages=2)
    SourceReview.objects.create(job=job, download=download, input_hash=audit_hash(audit))
    Activity.objects.create(organization=project.organization, actor=actor, action='source.queued')
    return job


def check(job):
    row = SourceReview.objects.select_related('job__project', 'job__source_job', 'download__job').defer(
        'download__manifest').get(job_id=job.pk)
    validate_sources(row.job.project, row.job.source_job, row.download)
    if row.job.domain != row.job.project.domain:
        raise PermissionDenied
    return row


def run(guard, job, deadline, stop):
    from audits.worker import check_job, finish
    def checkpoint():
        guard.check()
        current = AuditJob.objects.get(pk=job.pk)
        check_job(current, deadline, stop)
        AuditJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now())
    checkpoint()
    review = check(job)
    audit = review.job.source_job
    if review.input_hash != audit_hash(audit):
        raise ValidationError('La evidencia cambió desde que se pidió la relación. Inicia una nueva.')
    files, total_bytes, skipped = [], 0, 0
    manifest = review.download.manifest
    partial = len(manifest) > engine.MAX_FILES
    for item in manifest[:engine.MAX_FILES]:
        checkpoint()
        if len(item['path']) > 1024:
            skipped += 1
            continue
        try:
            text = cli_services.read_file(review.download, item['path'])
        except cli.CliError:
            skipped += 1
            continue
        size = len(text.encode('utf-8'))
        if total_bytes + size > engine.MAX_BYTES:
            partial = True
            break
        total_bytes += size
        files.append(engine.index_file(item['path'], text))
    rows = list(findings_for(audit)[:engine.MAX_FINDINGS])
    total_findings = findings_for(audit).count()
    matched = 0
    for finding in rows:
        checkpoint()
        matches = engine.candidates(finding, files)
        if matches:
            matched += 1
        with transaction.atomic():
            current = AuditJob.objects.select_for_update().get(pk=job.pk)
            check_job(current, deadline, stop)
            for candidate in matches:
                SourceMatch.objects.create(review=review, finding=finding,
                    finding_hash=engine.finding_hash(finding), **candidate)
            current.items_processed += 1
            current.save(update_fields=['items_processed'])
    checkpoint()
    if review.input_hash != audit_hash(audit):
        raise ValidationError('La evidencia cambió durante el análisis. Las coincidencias no están listas para revisión.')
    partial = partial or skipped > 0 or total_findings > len(rows)
    summary = {'complete': True, 'version': engine.VERSION, 'files_scanned': len(files),
        'files_available': len(manifest), 'bytes_scanned': total_bytes, 'skipped': skipped,
        'findings_checked': len(rows), 'findings_available': total_findings,
        'matched_findings': matched, 'finding_ids': [item.pk for item in rows], 'partial': partial,
        'causality_verified': False, 'render_verified': False}
    with transaction.atomic():
        current = AuditJob.objects.select_for_update().get(pk=job.pk)
        check_job(current, deadline, stop)
        SourceReview.objects.filter(pk=review.pk).update(summary=summary)
        current.summary = {'source': summary}
        current.pages_processed = 1
        current.save(update_fields=['summary', 'pages_processed'])
    finish(guard, job.pk, AuditJob.Status.LIMITED if partial else AuditJob.Status.SUCCEEDED,
        'Pistas de código guardadas. Requieren comprobar inclusiones y renderizado; no demuestran qué plantilla produjo la página.')


def current_content(match, project):
    review = SourceReview.objects.select_related('job__source_job', 'download__job').get(pk=match.review_id)
    validate_sources(project, review.job.source_job, review.download)
    if not review.summary.get('complete') or review.job.status not in {AuditJob.Status.SUCCEEDED, AuditJob.Status.LIMITED}:
        raise ValidationError('La relación de código todavía no está completa.')
    finding = Finding.objects.select_related('diagnostic__record').defer('diagnostic__record__body',
        'diagnostic__record__metadata', 'diagnostic__record__links', 'diagnostic__facts').get(pk=match.finding_id)
    if finding.diagnostic.job_id != review.job.source_job_id or engine.finding_hash(finding) != match.finding_hash:
        raise ValidationError('El hallazgo cambió. Genera una nueva relación antes de proponer cambios.')
    content = cli_services.read_file(review.download, match.path)
    if engine.digest(content) != match.file_hash:
        raise ValidationError('El archivo cambió respecto a la copia analizada. Genera una nueva relación.')
    if len(content.encode('utf-8')) > MAX_EDIT or content.count('\n') > 5000:
        raise ValidationError('El editor de propuestas admite archivos de hasta 128 KiB y 5000 líneas.')
    return content


def proposal_hash(match, content, explanation):
    return engine.digest(json.dumps({'match': match.pk, 'file': match.file_hash, 'finding': match.finding_hash,
        'proposed': engine.digest(content), 'explanation': explanation}, sort_keys=True, ensure_ascii=False))


def validated_content(original, proposed, explanation):
    if not isinstance(proposed, str) or not isinstance(explanation, str):
        raise ValidationError('Revisa el contenido de la propuesta.')
    # Browsers serialize textarea line breaks as CRLF. Preserve the original convention.
    proposed = proposed.replace('\r\n', '\n')
    if '\r\n' in original:
        proposed = proposed.replace('\n', '\r\n')
    explanation = explanation.strip()
    if not proposed.strip() or proposed == original:
        raise ValidationError('Introduce una modificación concreta; no se guardan propuestas sin cambios.')
    if len(proposed.encode('utf-8')) > MAX_EDIT or proposed.count('\n') > 5000 or '\x00' in proposed:
        raise ValidationError('La propuesta supera el límite de texto o contiene un carácter no permitido.')
    if not explanation or len(explanation) > 4000:
        raise ValidationError('Explica la corrección en un máximo de 4000 caracteres.')
    return proposed, explanation


@transaction.atomic
def create_proposal(actor, project_id, match_id, proposed, explanation):
    actor, project = writable_project(actor, project_id)
    QueueState.objects.select_for_update().get(pk=1)
    match = get_object_or_404(SourceMatch.objects.select_related('review__job'), pk=match_id, review__job__project=project)
    if CodeProposal.objects.filter(match__review__job__project=project).count() >= 100:
        raise ValidationError('Este proyecto alcanzó el límite local de 100 propuestas guardadas.')
    original = current_content(match, project)
    proposed, explanation = validated_content(original, proposed, explanation)
    result = CodeProposal.objects.create(match=match, original=original, proposed=proposed,
        explanation=explanation, revision_hash=proposal_hash(match, proposed, explanation), created_by=actor)
    Activity.objects.create(organization=project.organization, actor=actor, action='source.proposal_created')
    return result


@transaction.atomic
def revise_proposal(actor, project_id, proposal_id, expected_hash, action, *, proposed='', explanation=''):
    actor, project = writable_project(actor, project_id)
    row = get_object_or_404(CodeProposal.objects.select_for_update(of=('self',)).select_related('match'),
                           pk=proposal_id, match__review__job__project=project)
    if row.revision_hash != expected_hash or row.revision_hash != proposal_hash(row.match, row.proposed, row.explanation):
        raise ValidationError('La propuesta cambió. Actualiza la página antes de revisarla.')
    original = current_content(row.match, project)
    if original != row.original:
        raise ValidationError('La propuesta ya no corresponde al archivo original.')
    if action == 'save':
        row.proposed, row.explanation = validated_content(original, proposed, explanation)
        row.revision_hash = proposal_hash(row.match, row.proposed, row.explanation)
        row.status, row.reviewed_by, row.reviewed_at = CodeProposal.Status.REVIEW, None, None
    elif action in {'approve', 'reject'}:
        if action == 'approve' and row.status != CodeProposal.Status.REVIEW:
            raise ValidationError('Esta revisión ya fue resuelta.')
        row.status = CodeProposal.Status.APPROVED if action == 'approve' else CodeProposal.Status.REJECTED
        row.reviewed_by, row.reviewed_at = actor, timezone.now()
    else:
        raise ValidationError('Acción de revisión no válida.')
    row.save()
    Activity.objects.create(organization=project.organization, actor=actor, action='source.proposal_' + action)
    return row


def diff(row):
    result, size = [], 0
    for line in difflib.unified_diff(row.original.splitlines(), row.proposed.splitlines(),
            fromfile='original/' + row.match.path, tofile='propuesta/' + row.match.path, lineterm=''):
        size += len(line)
        if size > 200_000:
            result.append('… Vista de diferencias truncada. Consulta el contenido completo de la propuesta.')
            break
        result.append(line)
    return '\n'.join(result)
