from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404,HttpResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_GET,require_http_methods
from audits.models import AuditJob
from audits.services import can_run,writable_project
from workspace.access import project_for, can_manage
from .forms import ReportForm
from .models import Report
from .services import digest,enqueue

CSP="default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"


@login_required
@require_http_methods(['GET','POST'])
def index(request,project_id):
    project=project_for(request.user,project_id)
    form=ReportForm(request.POST if request.method=='POST' else None,project=project)
    if request.method=='POST':
        writable_project(request.user,project_id)
        if form.is_valid():
            try:
                job,created=enqueue(request.user,project_id,form.cleaned_data['source'].pk,form.cleaned_data['baseline'].pk if form.cleaned_data['baseline'] else None)
                messages.success(request,'Reporte añadido a la cola.' if created else 'El proyecto ya tiene un trabajo activo.')
                return redirect('audit_job',project_id=project.pk,job_id=job.pk)
            except ValidationError as error:
                form.add_error(None,error)
    reports=Report.objects.filter(job__project=project).select_related('job').defer('html','pdf','snapshot').order_by('-job__created_at')
    return render(request,'reporting/index.html',{'project':project,'form':form,'can_run':can_run(request.user,project),
        'reports':Paginator(reports,20).get_page(request.GET.get('page'))})


@login_required
@require_GET
def detail(request,project_id,job_id):
    project=project_for(request.user,project_id)
    report=get_object_or_404(Report.objects.select_related('job').defer('html','pdf','snapshot'),job_id=job_id,job__project=project)
    return render(request,'reporting/detail.html',{'project':project,'report':report,'manage':can_manage(request.user,project.organization)})


@login_required
@require_GET
def artifact(request,project_id,job_id,format):
    project=project_for(request.user,project_id)
    if format not in {'html','pdf','preview'}:
        raise Http404
    reports=Report.objects.select_related('job').defer('snapshot','html' if format=='pdf' else 'pdf')
    report=get_object_or_404(reports,job_id=job_id,job__project=project)
    content=bytes(report.pdf if format=='pdf' else report.html)
    expected=report.pdf_hash if format=='pdf' else report.html_hash
    if not content or digest(content)!=expected:
        raise Http404
    response=HttpResponse(content,content_type='application/pdf' if format=='pdf' else 'text/html; charset=utf-8')
    extension='pdf' if format=='pdf' else 'html'
    if format!='preview':
        response['Content-Disposition']=f'attachment; filename="codefy-reporte-{report.job_id}.{extension}"'
    response['Content-Security-Policy']=CSP
    response['X-Content-Type-Options']='nosniff'
    response['Referrer-Policy']='no-referrer'
    return response
