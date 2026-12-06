from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect,render,get_object_or_404
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from audits.services import writable_project,can_run
from workspace.access import project_for,can_manage
from searchconsole.forms import ImportForm
from searchconsole.providers import SearchError
from .models import AnalyticsConnection,AnalyticsImport
from .providers import configuration,METRIC_LABELS
from . import services

@login_required
@require_http_methods(['GET','POST'])
def index(request,project_id):
    project=project_for(request.user,project_id);form=ImportForm(request.POST if request.method=='POST' else None)
    if request.method=='POST':
        writable_project(request.user,project_id)
        if form.is_valid():
            try:
                job,_=services.enqueue(request.user,project_id,form.cleaned_data['start_date'],form.cleaned_data['end_date'])
                return redirect('audit_job',project_id=project.pk,job_id=job.pk)
            except (SearchError,ValidationError) as error: form.add_error(None,str(error) if isinstance(error,SearchError) else error)
    try: configuration();services.cipher();configured=True
    except SearchError: configured=False
    return render(request,'analytics/index.html',{'project':project,'form':form,'configured':configured,'manage':can_manage(request.user,project.organization),'can_run':can_run(request.user,project),
        'connection':AnalyticsConnection.objects.filter(project=project).first(),'imports':AnalyticsImport.objects.filter(job__project=project).select_related('job').defer('datasets').order_by('-job__created_at')[:30]})

@login_required
@require_POST
def connect(request,project_id):
    services.manager(request.user,project_id)
    if not request.session.session_key: request.session.create()
    try: return redirect(services.begin(request.user,project_id,request.session.session_key))
    except (SearchError,ValidationError) as error:
        messages.error(request,str(error) if isinstance(error,SearchError) else ' '.join(error.messages));return redirect('analytics',project_id=project_id)

@require_GET
def callback(request):
    if not request.user.is_authenticated: return redirect('login')
    try:
        if len(request.GET.getlist('state'))!=1 or any(len(request.GET.getlist(key))>1 for key in ('code','error')): raise ValueError
        attempt=services.consume(request.user,request.GET.get('state'),request.session.session_key)
    except Exception: return HttpResponse('La conexión venció o no corresponde a esta sesión. Iníciala desde el proyecto.',status=400)
    try:
        if request.GET.get('error') or not request.GET.get('code'): raise SearchError('denied')
        services.complete(request.user,attempt,request.GET['code']);messages.success(request,'Cuenta de Analytics conectada. Selecciona una propiedad y comprueba su dominio.')
    except SearchError as error: messages.error(request,str(error))
    except Exception: messages.error(request,'No se pudo completar la conexión de Analytics. Vuelve a iniciarla desde el proyecto.')
    return redirect('analytics',project_id=attempt.project_id)

@login_required
@require_POST
def select(request,project_id):
    services.manager(request.user,project_id)
    try: services.select(request.user,project_id,request.POST.get('property',''));messages.success(request,'Propiedad y flujo web comprobados para este dominio.')
    except SearchError as error: messages.error(request,str(error))
    return redirect('analytics',project_id=project_id)

@login_required
@require_POST
def disconnect(request,project_id):
    services.disconnect(request.user,project_id);messages.success(request,'Credenciales locales retiradas. Se conserva el historial; el consentimiento global se retira desde Google.')
    return redirect('analytics',project_id=project_id)

@login_required
@require_GET
def report(request,project_id,job_id):
    project=project_for(request.user,project_id)
    snapshot=get_object_or_404(AnalyticsImport.objects.select_related('job'),job_id=job_id,job__project=project)
    tables=[{'label':{'summary':'Resumen orgánico','landing':'Páginas de entrada','events':'Eventos orgánicos','commerce':'Comercio orgánico'}[name],'data':value,'metric_labels':[METRIC_LABELS.get(key,key) for key in value['metrics']],'shown':value['rows'][:50]} for name,value in snapshot.datasets.items()]
    return render(request,'analytics/report.html',{'project':project,'snapshot':snapshot,'tables':tables})
