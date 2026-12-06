from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_GET

from audits.models import ACTIVE, AuditJob, QueueState
from audits.services import can_run
from workspace.access import operator, project_for
from workspace.models import Activity
from . import cli, cli_services
from .models import CliConnection, ThemeDownload


@login_required
@require_http_methods(['GET', 'POST'])
def index(request, project_id):
    project = project_for(request.user, project_id)
    available_stores, themes, error = None, None, None
    connection = cli_services.connection_for(project)
    may_run = can_run(request.user, project)
    cli_version = None
    try:
        if request.method == 'POST':
            action = request.POST.get('action')
            if action in {'stores', 'connect', 'disconnect'} and not operator(request.user):
                raise PermissionDenied
            if action == 'check':
                if not may_run:
                    raise PermissionDenied
                cli_version = cli.version()
            elif action == 'stores':
                available_stores = cli_services.matching_stores(project)
            elif action == 'connect':
                cli_services.connect(request.user, project.pk, request.POST.get('alias', ''))
                messages.success(request, 'Tienda vinculada mediante el CLI. Las credenciales permanecen en el CLI local.')
                return redirect('theme_cli', project_id=project.pk)
            elif action == 'disconnect':
                with transaction.atomic():
                    QueueState.objects.select_for_update().get(pk=1)
                    if AuditJob.objects.filter(project=project, status__in=ACTIVE).exists():
                        raise ValidationError('Espera a que termine o cancela el trabajo activo.')
                    CliConnection.objects.filter(project=project).delete()
                    Activity.objects.create(organization=project.organization, actor=request.user, action='cli.disconnected')
                messages.success(request, 'Vínculo retirado. La credencial del CLI se conserva.')
                return redirect('theme_cli', project_id=project.pk)
            elif action in {'themes', 'download'}:
                if not may_run:
                    raise PermissionDenied
                if action == 'download':
                    job = cli_services.enqueue(request.user, project.pk, request.POST.get('theme_id', ''))
                    return redirect('audit_job', project_id=project.pk, job_id=job.pk)
                cli_services.verify_identity(connection, project)
                themes = cli.themes(connection.alias)
            else:
                raise ValidationError('Selecciona una acción disponible.')
    except (cli.CliError, ValidationError) as problem:
        error = ' '.join(problem.messages) if isinstance(problem, ValidationError) else str(problem)
    return render(request, 'tiendanube/cli.html', {
        'project': project, 'cli_version': cli_version, 'connection': connection,
        'available_stores': available_stores, 'themes': themes, 'error': error,
        'is_operator': operator(request.user), 'may_run': may_run,
        'downloads': ThemeDownload.objects.filter(job__project=project).defer('manifest').select_related('job').order_by('-job__created_at')[:30],
    })


@login_required
@require_GET
def snapshot(request, project_id, job_id):
    project = project_for(request.user, project_id)
    row = get_object_or_404(ThemeDownload.objects.select_related('job'), job_id=job_id, job__project=project)
    error, content = None, None
    relative = request.GET.get('file', '')
    query = request.GET.get('q', '')[:200]
    if relative:
        try:
            content = cli_services.read_file(row, relative)
        except cli.CliError as problem:
            error = str(problem)
    files = [item for item in row.manifest if query.casefold() in item['path'].casefold()]
    page = Paginator(files, 100).get_page(request.GET.get('page', 1))
    return render(request, 'tiendanube/snapshot.html', {'project': project, 'download': row,
        'files': page, 'query': query, 'relative': relative, 'content': content, 'error': error})
