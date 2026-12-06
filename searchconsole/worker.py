from django.db import transaction
from django.utils import timezone
from audits.models import AuditJob
from audits.worker import check_job, finish
from .providers import GoogleClient, SearchError
from .services import access_token, authorized_connection


def check_connection(job):
    connection = authorized_connection(job.project, connection_id=job.source_search_connection_id)
    if not job.source_search_connection_id or connection.connected_at != job.source_connected_at or connection.selected_property != job.search_snapshot.property_url:
        raise SearchError('authorization')
    return connection


def run_import(guard, job, deadline, stop):
    guard.check()
    check_job(AuditJob.objects.get(pk=job.pk), deadline, stop)
    connection = check_connection(job)
    token = access_token(connection.pk)
    client = GoogleClient()
    sites = client.sites(token)
    guard.check()
    current = AuditJob.objects.get(pk=job.pk)
    check_job(current, deadline, stop)
    check_connection(current)
    if job.search_snapshot.property_url not in {site['siteUrl'] for site in sites}:
        raise SearchError('forbidden')
    inspection = job.kind == AuditJob.Kind.INSPECT
    batches = [('result', None)] if inspection else [('totals', None), ('daily', 'date'), ('queries', 'query'), ('pages', 'page')]
    for name, dimension in batches:
        guard.check()
        current = AuditJob.objects.get(pk=job.pk)
        check_job(current, deadline, stop)
        check_connection(current)
        snapshot = current.search_snapshot
        data = client.inspect_url(token, snapshot.property_url, snapshot.inspection_url) if inspection else client.analytics(token, snapshot.property_url, snapshot.start_date, snapshot.end_date, dimension)
        data['collected_at'] = timezone.now().isoformat()
        guard.check()
        with transaction.atomic():
            current = AuditJob.objects.select_for_update().get(pk=job.pk)
            check_job(current, deadline, stop)
            check_connection(current)
            snapshot = current.search_snapshot
            if inspection:
                snapshot.result = data
                snapshot.save(update_fields=['result'])
            else:
                snapshot.datasets[name] = data
                snapshot.save(update_fields=['datasets'])
            current.pages_processed += 1
            current.items_processed += 1 if inspection else len(data['rows'])
            current.summary = {'search': {'datasets': ['inspection'] if inspection else list(snapshot.datasets), 'property': snapshot.property_url,
                'data_state': 'final', 'search_type': 'web', 'limited_by_provider': True}}
            if inspection:
                current.summary = {'inspection': {'property': snapshot.property_url, 'url': snapshot.inspection_url, 'scope': 'google_indexed_version'}}
            current.heartbeat_at = timezone.now()
            current.save(update_fields=['pages_processed', 'items_processed', 'summary', 'heartbeat_at'])
    message = 'Se guardó el estado conocido por Google. No se hizo una prueba en vivo ni se solicitó indexación.' if inspection else 'Importación guardada. Las tablas contienen hasta 1,000 filas por dimensión; la API puede omitir otras filas.'
    finish(guard, job.pk, AuditJob.Status.SUCCEEDED, message)
