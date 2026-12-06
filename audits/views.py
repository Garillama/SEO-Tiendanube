from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_http_methods, require_GET, require_POST

from workspace.access import project_for
from .forms import AuditForm
from .models import AuditJob
from .services import can_run, cancel, enqueue


@login_required
@require_http_methods(["GET", "POST"])
def jobs(request, project_id):
    project = project_for(request.user, project_id)
    form = AuditForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        # Permission is checked even when submitted parameters are malformed.
        from .services import writable_project
        writable_project(request.user, project.pk)
        if form.is_valid():
            try:
                job, created = enqueue(request.user, project.pk, form.cleaned_data["max_pages"], kind=form.cleaned_data["kind"])
                messages.success(request, "Trabajo añadido a la cola." if created else "El proyecto ya tiene un trabajo activo. Abre su estado para consultarlo.")
                return redirect("audit_job", project_id=project.pk, job_id=job.pk)
            except ValidationError as problem:
                form.add_error(None, problem)
    page = Paginator(AuditJob.objects.filter(project=project), 20).get_page(request.GET.get("page"))
    return render(request, "audits/jobs.html", {"project": project, "jobs": page, "form": form, "can_run": can_run(request.user, project)})


@login_required
@require_GET
def detail(request, project_id, job_id):
    project = project_for(request.user, project_id)
    job = get_object_or_404(AuditJob, pk=job_id, project=project)
    partial = request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"
    response = render(request, "audits/status.html" if partial else "audits/job.html", {
        "project": project, "job": job, "can_run": can_run(request.user, project),
        "pages": [] if partial else job.pages.all(),
        "crawl_records": [] if partial else job.crawl_records.all(),
    })
    patch_vary_headers(response, ["HX-Request", "HX-History-Restore-Request"])
    return response


@login_required
@require_POST
def request_cancel(request, project_id, job_id):
    job = cancel(request.user, project_id, job_id)
    messages.success(request, "Cancelación solicitada. Si hay una consulta en curso, el trabajador la comprobará antes de guardar la respuesta." if job.active else "El trabajo ya está detenido.")
    return redirect("audit_job", project_id=project_id, job_id=job.pk)
