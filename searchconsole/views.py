from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from audits.models import AuditJob
from audits.services import can_run, writable_project
from workspace.access import can_manage, project_for
from .forms import ImportForm, InspectionForm
from .models import SearchConnection, SearchImport, SearchInspection
from .providers import SearchError, configuration
from . import services


@login_required
@require_http_methods(['GET', 'POST'])
def overview(request, project_id):
    project = project_for(request.user, project_id)
    form = ImportForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        writable_project(request.user, project_id)
        if form.is_valid():
            try:
                job, created = services.enqueue(request.user, project_id, **{'start': form.cleaned_data['start_date'], 'end': form.cleaned_data['end_date']})
                messages.success(request, 'Importación añadida a la cola.' if created else 'El proyecto ya tiene un trabajo activo.')
                return redirect('audit_job', project_id=project.pk, job_id=job.pk)
            except (SearchError, ValidationError) as error:
                form.add_error(None, str(error) if isinstance(error, SearchError) else error)
    try:
        configuration()
        services.cipher()
        configured = True
    except SearchError:
        configured = False
    connection = SearchConnection.objects.filter(project=project).first()
    return render(request, 'searchconsole/overview.html', {'project': project, 'connection': connection,
        'configured': configured, 'manage': can_manage(request.user, project.organization), 'can_run': can_run(request.user, project),
        'form': form, 'inspection_form': InspectionForm(), 'inspections': SearchInspection.objects.filter(job__project=project).select_related('job').order_by('-job__created_at')[:20], 'history': Paginator(SearchImport.objects.filter(job__project=project).select_related('job').order_by('-job__created_at'), 20).get_page(request.GET.get('page'))})


@login_required
@require_POST
def start(request, project_id):
    # Check permissions before creating session state or contacting Google.
    services.manager(request.user, project_id)
    if not request.session.session_key:
        request.session.create()
    try:
        return redirect(services.begin(request.user, project_id, request.session.session_key))
    except (SearchError, ValidationError) as error:
        messages.error(request, str(error) if isinstance(error, SearchError) else ' '.join(error.messages))
        return redirect('search_console', project_id=project_id)


@require_GET
@sensitive_variables()
def callback(request):
    # Never put the OAuth code into a login ?next= URL or render it into a page.
    if not request.user.is_authenticated:
        return redirect('login')
    try:
        if any(len(request.GET.getlist(key)) != 1 for key in ('state',)) or any(len(request.GET.getlist(key)) > 1 for key in ('code', 'error')):
            raise SearchError('state')
        attempt = services.consume(request.user, request.GET.get('state'), request.session.session_key)
    except (SearchError, Http404, PermissionDenied):
        return HttpResponse('La conexión venció o no corresponde a esta sesión. Iníciala de nuevo desde el proyecto.', status=400)
    except Exception:
        return HttpResponse('No se pudo completar la conexión. Vuelve a iniciarla desde el proyecto.', status=400)
    try:
        if request.GET.get('error') or not request.GET.get('code'):
            raise SearchError('denied')
        services.complete(request.user, attempt, request.GET['code'])
        messages.success(request, 'Cuenta conectada. Selecciona una propiedad autorizada para este proyecto.')
    except (SearchError, ValidationError) as error:
        messages.error(request, str(error) if isinstance(error, SearchError) else 'No se pudo completar la conexión.')
    except Exception:
        # Callback URLs carry single-use codes: never expose a debug page or a provider exception.
        messages.error(request, 'No se pudo completar la conexión. Vuelve a iniciarla desde el proyecto.')
    return redirect('search_console', project_id=attempt.project_id)


@login_required
@require_POST
def properties(request, project_id):
    services.manager(request.user, project_id)
    try:
        services.refresh_properties(request.user, project_id, request.POST.get('property') if request.POST.get('action') == 'select' else None)
        messages.success(request, 'Propiedades y permisos actualizados.')
    except (SearchError, ValidationError) as error:
        messages.error(request, str(error) if isinstance(error, SearchError) else ' '.join(error.messages))
    return redirect('search_console', project_id=project_id)


@login_required
@require_POST
def disconnect(request, project_id):
    services.disconnect(request.user, project_id)
    messages.success(request, 'Conexión local eliminada. Se conserva el historial; puedes retirar también el permiso desde tu cuenta de Google.')
    return redirect('search_console', project_id=project_id)


@login_required
@require_GET
def report(request, project_id, job_id):
    project = project_for(request.user, project_id)
    snapshot = get_object_or_404(SearchImport.objects.select_related('job'), job_id=job_id, job__project=project)
    tables = []
    for key, label in [('daily', 'Por fecha'), ('queries', 'Consultas principales'), ('pages', 'Páginas principales')]:
        dataset = snapshot.datasets.get(key)
        if dataset is not None:
            tables.append({'key': key, 'label': label, 'dataset': dataset,
                'page': Paginator(dataset['rows'], 50).get_page(request.GET.get(key + '_page'))})
    return render(request, 'searchconsole/report.html', {'project': project, 'snapshot': snapshot,
        'job': snapshot.job, 'totals': snapshot.datasets.get('totals'), 'tables': tables})


@login_required
@require_POST
def inspect(request, project_id):
    project = project_for(request.user, project_id)
    writable_project(request.user, project_id)
    form = InspectionForm(request.POST)
    if form.is_valid():
        try:
            job, created = services.enqueue(request.user, project_id, inspection_url=form.cleaned_data['inspection_url'])
            messages.success(request, 'Inspección añadida a la cola.' if created else 'El proyecto ya tiene un trabajo activo.')
            return redirect('audit_job', project_id=project.pk, job_id=job.pk)
        except (SearchError, ValidationError) as error:
            messages.error(request, str(error) if isinstance(error, SearchError) else ' '.join(error.messages))
    else:
        messages.error(request, 'Indica una URL válida dentro del dominio del proyecto.')
    return redirect('search_console', project_id=project_id)


@login_required
@require_GET
def inspection_report(request, project_id, job_id):
    project = project_for(request.user, project_id)
    snapshot = get_object_or_404(SearchInspection.objects.select_related('job'), job_id=job_id, job__project=project)
    labels = {'verdict': 'Veredicto de Google', 'coverageState': 'Estado de cobertura', 'robotsTxtState': 'Estado de robots.txt',
        'indexingState': 'Permiso de indexación observado', 'pageFetchState': 'Obtención de la página', 'lastCrawlTime': 'Último rastreo de Google',
        'googleCanonical': 'Canónica elegida por Google', 'userCanonical': 'Canónica declarada por el sitio', 'crawledAs': 'Rastreador', 'collected_at': 'Consulta guardada el'}
    return render(request, 'searchconsole/inspection.html', {'project': project, 'snapshot': snapshot,
        'fields': [(label, snapshot.result[key]) for key, label in labels.items() if key in snapshot.result]})


@login_required
@require_GET
def export(request, project_id, job_id):
    import csv
    project = project_for(request.user, project_id)
    snapshot = get_object_or_404(SearchImport.objects.select_related('job'), job_id=job_id, job__project=project)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="search-console-{snapshot.job_id}.csv"'
    response['X-Content-Type-Options'] = 'nosniff'
    response.write('\ufeff')
    writer = csv.writer(response)
    def cell(value):
        text = str(value)
        return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')) else text
    writer.writerow(['Propiedad', 'Desde', 'Hasta', 'Tipo de búsqueda', 'Estado de datos', 'Estado del trabajo', 'Dimensión', 'Clave', 'Clics', 'Impresiones', 'CTR (fracción)', 'Posición media', 'Fecha de consulta'])
    for name in ('totals', 'daily', 'queries', 'pages'):
        dataset = snapshot.datasets.get(name, {})
        for row in dataset.get('rows', []):
            writer.writerow([cell(snapshot.property_url), snapshot.start_date, snapshot.end_date, snapshot.search_type,
                snapshot.data_state, snapshot.job.status, name, cell(row['keys'][0] if row['keys'] else ''),
                row['clicks'], row['impressions'], row['ctr'], row['position'], dataset.get('collected_at', '')])
    return response


@login_required
@require_GET
def compare(request, project_id):
    project = project_for(request.user, project_id)
    choices = SearchImport.objects.filter(job__project=project, job__status=AuditJob.Status.SUCCEEDED).select_related('job').order_by('-job__created_at')
    error, left, right, metrics = None, None, None, []
    if request.GET.get('left') or request.GET.get('right'):
        try:
            left = get_object_or_404(choices, job_id=request.GET.get('left'))
            right = get_object_or_404(choices, job_id=request.GET.get('right'))
            same = (left.property_url, left.search_type, left.data_state) == (right.property_url, right.search_type, right.data_state)
            duration = left.end_date-left.start_date == right.end_date-right.start_date
            disjoint = left.end_date < right.start_date or right.end_date < left.start_date
            if not same or not duration or not disjoint:
                raise ValidationError('Elige períodos sin solapamiento, de igual duración y de la misma propiedad, tipo de búsqueda y estado de datos.')
            rows_a = left.datasets.get('totals', {}).get('rows', [])
            rows_b = right.datasets.get('totals', {}).get('rows', [])
            if not rows_a or not rows_b:
                raise ValidationError('Ambas importaciones deben tener un resumen con datos. La ausencia de filas no se sustituye con cero.')
            for key, label in [('clicks', 'Clics'), ('impressions', 'Impresiones'), ('ctr', 'CTR (%)'), ('position', 'Posición media')]:
                a, b = rows_a[0][key], rows_b[0][key]
                factor = 100 if key == 'ctr' else 1
                metrics.append({'label': label, 'a': a*factor, 'b': b*factor, 'delta': (b-a)*factor,
                    'relative': (b-a)/a*100 if a and key in {'clicks', 'impressions'} else None,
                    'unit': 'puntos porcentuales' if key == 'ctr' else 'posiciones' if key == 'position' else ''})
        except (ValidationError, ValueError) as problem:
            error = ' '.join(problem.messages) if isinstance(problem, ValidationError) else 'Selecciona importaciones válidas.'
    return render(request, 'searchconsole/compare.html', {'project': project, 'choices': choices[:200],
        'left': left, 'right': right, 'metrics': metrics, 'error': error})
