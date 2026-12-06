from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from audits.models import ACTIVE, AuditJob, QueueState
from audits.services import writable_project
from workspace.access import operator, project_for
from workspace.models import Activity
from . import cli
from .models import CliConnection, ThemeDownload
from .services import hostname
from .providers import ProviderError


def matching_stores(project):
    try:
        return [store for store in cli.stores() if store['url'] and hostname(store['url']) == hostname(project.domain)]
    except ProviderError:
        raise cli.CliError('Configura un dominio válido en el proyecto.') from None


def connection_for(project):
    return CliConnection.objects.filter(project=project, organization=project.organization,
                                        checked_domain=project.domain).first()


def verify_identity(connection, project):
    if (connection is None or connection.organization_id != project.organization_id
            or connection.checked_domain != project.domain):
        raise PermissionDenied
    if not any(row['alias'] == connection.alias and row['store_id'] == connection.store_id
               for row in matching_stores(project)):
        raise cli.CliError('La credencial local cambió o ya no corresponde al dominio del proyecto. Vuelve a vincularla.')


def connect(actor, project_id, alias):
    if not operator(actor):
        raise PermissionDenied
    project = project_for(actor, project_id, manage=True)
    choices = [row for row in matching_stores(project) if row['alias'] == alias]
    if len(choices) != 1:
        raise ValidationError('Selecciona una tienda del CLI que corresponda al dominio del proyecto.')
    store = choices[0]
    cli.themes(alias)  # A successful API query proves the credential still works.
    with transaction.atomic():
        QueueState.objects.select_for_update().get(pk=1)
        actor = get_user_model().objects.get(pk=actor.pk)
        if not operator(actor):
            raise PermissionDenied
        current = project_for(actor, project.pk, manage=True)
        if current.domain != project.domain:
            raise ValidationError('El dominio cambió. Vuelve a consultar las tiendas.')
        if CliConnection.objects.filter(store_id=store['store_id']).exclude(organization=current.organization).exists():
            raise ValidationError('Esta tienda del CLI está vinculada a otra organización.')
        if AuditJob.objects.filter(project=current, status__in=ACTIVE).exists():
            raise ValidationError('Espera a que termine el trabajo activo antes de cambiar la conexión.')
        connection, _ = CliConnection.objects.update_or_create(project=current, defaults={
            'organization': current.organization, 'alias': alias, 'store_id': store['store_id'],
            'checked_domain': current.domain})
        Activity.objects.create(organization=current.organization, actor=actor, action='cli.connected')
        return connection


@transaction.atomic
def enqueue(actor, project_id, theme_id):
    QueueState.objects.select_for_update().get(pk=1)
    actor, project = writable_project(actor, project_id)
    connection = connection_for(project)
    if connection is None:
        raise ValidationError('Vincula primero una tienda mediante el CLI.')
    verify_identity(connection, project)
    selected = [row for row in cli.themes(connection.alias) if row['id'] == theme_id]
    if len(selected) != 1:
        raise ValidationError('La plantilla ya no está disponible en esta tienda.')
    from quality.services import admit
    existing = admit(project)
    if existing:
        raise ValidationError('Ya hay un trabajo activo en el proyecto. Espera a que termine.')
    job = AuditJob.objects.create(project=project, created_by=actor, kind=AuditJob.Kind.THEME,
        source_connected_at=connection.connected_at, domain=project.domain, max_pages=2)
    ThemeDownload.objects.create(job=job, connection=connection, theme_id=theme_id, theme_name=selected[0]['name'])
    Activity.objects.create(organization=project.organization, actor=actor, action='cli.download_queued')
    return job


def check(job):
    row = ThemeDownload.objects.select_related('connection', 'job__project').get(job_id=job.pk)
    connection = row.connection
    if (connection is None or connection.project_id != job.project_id
            or connection.organization_id != row.job.project.organization_id
            or connection.checked_domain != job.domain or row.job.project.domain != job.domain
            or connection.connected_at != job.source_connected_at):
        raise PermissionDenied
    return row


def run(guard, job, deadline, stop):
    from audits.worker import check_job, finish
    def checkpoint():
        guard.check()
        current = AuditJob.objects.select_related('project').get(pk=job.pk)
        check_job(current, deadline, stop)
        AuditJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now())
    checkpoint()
    row = check(job)
    verify_identity(row.connection, job.project)
    if not any(theme['id'] == row.theme_id for theme in cli.themes(row.connection.alias)):
        raise cli.CliError('La plantilla seleccionada ya no está disponible.')
    directory = cli.root() / str(job.pk)
    # Each job owns a new directory. Interrupted downloads never overwrite a previous snapshot.
    if directory.exists():
        raise cli.CliError('La carpeta de esta descarga ya existe. Inicia una descarga nueva.')
    files = cli.download(row.connection.alias, row.theme_id, directory, checkpoint)
    checkpoint()
    with transaction.atomic():
        current = AuditJob.objects.select_for_update().select_related('project').get(pk=job.pk)
        check_job(current, deadline, stop)
        ThemeDownload.objects.filter(job=current).update(manifest=files, complete=True)
        current.items_processed = len(files)
        current.pages_processed = 1
        current.summary = {'theme': {'id': row.theme_id, 'files': len(files), 'complete': True}}
        current.save(update_fields=['items_processed', 'pages_processed', 'summary'])
    finish(guard, job.pk, AuditJob.Status.SUCCEEDED, 'Copia local de la plantilla guardada. No se enviaron cambios a Tiendanube.')


def read_file(row, relative):
    if not row.complete or not any(item['path'] == relative for item in row.manifest) or not cli.visible_file(relative):
        raise cli.CliError('Este archivo no está disponible en la captura.')
    directory = cli.root() / str(row.job_id)
    path = directory / relative
    if not directory.is_dir() or directory.is_symlink() or not path.resolve().is_relative_to(directory):
        raise cli.CliError('La ruta del archivo no es válida.')
    for part in [path, *path.parents]:
        if part == directory.parent:
            break
        if part.is_symlink():
            raise cli.CliError('No se permiten enlaces simbólicos.')
    try:
        with path.open('rb') as source:
            content = source.read(512 * 1024 + 1)
        if len(content) > 512 * 1024 or b'\x00' in content:
            raise cli.CliError('El visor admite archivos de texto de hasta 512 KiB.')
        return content.decode('utf-8')
    except (OSError, UnicodeError):
        raise cli.CliError('El archivo no está disponible como texto UTF-8.') from None
