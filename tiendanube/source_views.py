from collections import defaultdict
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from audits.services import can_run, writable_project
from workspace.access import project_for
from . import cli, source_services as services
from .models import CodeProposal, SourceMatch, SourceReview, ThemeDownload
from .source_forms import ProposalForm, RevisionForm, SourceForm


def error_text(problem):
    return ' '.join(problem.messages) if isinstance(problem, ValidationError) else str(problem)


@login_required
@require_http_methods(['GET', 'POST'])
def index(request, project_id):
    project = project_for(request.user, project_id)
    initial = {}
    if request.GET.get('audit'):
        initial['audit'] = request.GET['audit']
    if request.GET.get('download'):
        try:
            download_job = UUID(request.GET['download'])
        except ValueError:
            download_job = None
        row = ThemeDownload.objects.filter(job_id=download_job, job__project=project).defer('manifest').first() if download_job else None
        if row:
            initial['download'] = row.pk
    form = SourceForm(request.POST if request.method == 'POST' else None, project=project, initial=initial)
    if request.method == 'POST':
        writable_project(request.user, project.pk)
        if form.is_valid():
            try:
                job = services.enqueue(request.user, project.pk, form.cleaned_data['audit'].pk, form.cleaned_data['download'].pk)
                return redirect('audit_job', project_id=project.pk, job_id=job.pk)
            except ValidationError as problem:
                form.add_error(None, problem)
    return render(request, 'tiendanube/source_index.html', {'project': project, 'form': form,
        'may_run': can_run(request.user, project),
        'reviews': SourceReview.objects.filter(job__project=project).select_related('job', 'download').defer('download__manifest').order_by('-job__created_at')[:30],
        'proposals': CodeProposal.objects.filter(match__review__job__project=project).select_related('match').defer('original', 'proposed', 'explanation').order_by('-created_at')[:30]})


@login_required
@require_GET
def detail(request, project_id, job_id):
    project = project_for(request.user, project_id)
    review = get_object_or_404(SourceReview.objects.select_related('job__source_job', 'download__job').defer('download__manifest'), job_id=job_id, job__project=project)
    findings = services.findings_for(review.job.source_job).filter(pk__in=review.summary.get('finding_ids', []))
    page = Paginator(findings, 25).get_page(request.GET.get('page'))
    matches = defaultdict(list)
    for row in review.matches.filter(finding_id__in=[item.pk for item in page]).order_by('path'):
        matches[row.finding_id].append(row)
    return render(request, 'tiendanube/source_review.html', {'project': project, 'review': review,
        'job': review.job, 'page': page, 'rows': [{'finding': item, 'matches': matches[item.pk]} for item in page],
        'may_run': can_run(request.user, project) and review.summary.get('complete')})


@login_required
@require_http_methods(['GET', 'POST'])
def prepare(request, project_id, match_id):
    actor, project = writable_project(request.user, project_id)
    match = get_object_or_404(SourceMatch.objects.select_related('finding__diagnostic__record', 'review__job').defer(
        'finding__diagnostic__record__body', 'finding__diagnostic__facts'), pk=match_id, review__job__project=project)
    content, error = None, None
    try:
        content = services.current_content(match, project)
    except (cli.CliError, ValidationError) as problem:
        error = error_text(problem)
    form = ProposalForm(request.POST if request.method == 'POST' else None,
                        initial={'proposed': content, 'explanation': match.finding.recommendation})
    if request.method == 'POST' and content is not None and form.is_valid():
        try:
            row = services.create_proposal(actor, project.pk, match.pk, **form.cleaned_data)
            return redirect('code_proposal', project_id=project.pk, proposal_id=row.pk)
        except (cli.CliError, ValidationError) as problem:
            form.add_error(None, error_text(problem))
    return render(request, 'tiendanube/source_prepare.html', {'project': project, 'match': match,
        'form': form, 'error': error, 'content': content})


@login_required
@require_http_methods(['GET', 'POST'])
def proposal(request, project_id, proposal_id):
    project = project_for(request.user, project_id)
    row = get_object_or_404(CodeProposal.objects.select_related('match__finding__diagnostic__record', 'match__review__job', 'created_by', 'reviewed_by').defer(
        'match__finding__diagnostic__record__body', 'match__finding__diagnostic__facts'),
                           pk=proposal_id, match__review__job__project=project)
    stale, error = False, None
    try:
        services.current_content(row.match, project)
    except (cli.CliError, ValidationError) as problem:
        stale, error = True, error_text(problem)
    action = request.POST.get('action')
    form = ProposalForm(request.POST if request.method == 'POST' and action == 'save' else None,
                        initial={'proposed': row.proposed, 'explanation': row.explanation})
    revision = RevisionForm(request.POST if request.method == 'POST' else None,
                            initial={'revision_hash': row.revision_hash}, auto_id=False)
    if request.method == 'POST':
        writable_project(request.user, project.pk)
        if not stale and revision.is_valid() and (action != 'save' or form.is_valid()):
            try:
                services.revise_proposal(request.user, project.pk, row.pk, revision.cleaned_data['revision_hash'], action,
                    **(form.cleaned_data if action == 'save' else {}))
                messages.success(request, 'Revisión guardada. El archivo de la plantilla permanece sin cambios.')
                return redirect('code_proposal', project_id=project.pk, proposal_id=row.pk)
            except (cli.CliError, ValidationError) as problem:
                error = error_text(problem)
        elif not error:
            error = 'Revisa los datos de la propuesta y vuelve a intentarlo.'
    return render(request, 'tiendanube/code_proposal.html', {'project': project, 'proposal': row,
        'form': form, 'revision': revision, 'patch': services.diff(row), 'error': error,
        'may_run': can_run(request.user, project) and not stale})
