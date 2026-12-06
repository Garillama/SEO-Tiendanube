from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from audits.models import WebQuality
from audits.services import can_run, writable_project
from workspace.access import project_for
from .forms import LighthouseImportForm, QualityForm
from .results import MAX_REPORT, QualityError
from .services import enqueue, import_report


@login_required
@require_http_methods(['GET', 'POST'])
def index(request, project_id):
    project = project_for(request.user, project_id)
    imported = request.method == 'POST' and request.POST.get('action') == 'import'
    form = QualityForm(request.POST if request.method == 'POST' and not imported else None, project=project)
    upload = LighthouseImportForm(request.POST if imported else None, request.FILES if imported else None)
    if request.method == 'POST':
        writable_project(request.user, project.pk)
        selected = upload if imported else form
        if selected.is_valid():
            try:
                if imported:
                    job = import_report(request.user, project.pk, upload.cleaned_data['report'].read(MAX_REPORT + 1))
                    return redirect('quality_report', project_id=project.pk, job_id=job.pk)
                job, created = enqueue(request.user, project.pk, form.cleaned_data['url'], form.cleaned_data['strategy'])
                messages.success(request, 'Auditoría añadida a la cola.' if created else 'El proyecto ya tiene un trabajo activo.')
                return redirect('audit_job', project_id=project.pk, job_id=job.pk)
            except (ValidationError, QualityError) as problem:
                selected.add_error(None, problem)
    history = WebQuality.objects.filter(job__project=project).select_related('job').defer('result').order_by('-job__created_at')
    return render(request, 'quality/index.html', {'project': project, 'form': form, 'upload_form': upload,
                  'can_run': can_run(request.user, project), 'history': Paginator(history, 20).get_page(request.GET.get('page'))})


@login_required
@require_GET
def report(request, project_id, job_id):
    project = project_for(request.user, project_id)
    row = get_object_or_404(WebQuality.objects.select_related('job'), job_id=job_id, job__project=project)
    return render(request, 'quality/report.html', {'project': project, 'quality': row, 'data': row.result, 'job': row.job})
