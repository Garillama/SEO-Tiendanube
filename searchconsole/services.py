import hashlib
import json
import secrets
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from audits.models import ACTIVE, AuditJob, QueueState
from audits.services import writable_project
from workspace.access import can_manage, project_for
from workspace.models import Activity, Project
from .models import OAuthAttempt, SearchConnection, SearchImport, SearchInspection
from .providers import GoogleClient, SCOPE, SearchError, authorization_url, configuration


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def manager(actor, project_id):
    actor = get_object_or_404(get_user_model(), pk=actor.pk, is_active=True)
    return actor, project_for(actor, project_id, manage=True)


def cipher():
    try:
        return Fernet(settings.GOOGLE_SEARCH_ENCRYPTION_KEY.encode())
    except (TypeError, ValueError):
        raise SearchError('configuration') from None


@sensitive_variables()
def unseal(connection):
    try:
        return json.loads(cipher().decrypt(connection.sealed_credentials.encode()))
    except (InvalidToken, ValueError, UnicodeError):
        raise SearchError('configuration') from None


@sensitive_variables()
def seal(value):
    return cipher().encrypt(json.dumps(value).encode()).decode()


def property_matches(site, domain):
    if not domain or not isinstance(site, str):
        return False
    if site.startswith('sc-domain:'):
        return site == 'sc-domain:' + domain
    try:
        parsed = urlsplit(site)
        return parsed.scheme in {'http', 'https'} and parsed.hostname == domain and parsed.path == '/' and not (
            parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.port)
    except ValueError:
        return False


def allowed_properties(entries, domain):
    return [row for row in entries if property_matches(row['siteUrl'], domain)]


@sensitive_variables()
def normalized_tokens(data, previous=None):
    previous = previous or {}
    token, refresh = data.get('access_token'), data.get('refresh_token', previous.get('refresh_token'))
    scope = data.get('scope', previous.get('scope', ''))
    lifetime = data.get('expires_in')
    if not isinstance(scope, str) or SCOPE not in scope.split():
        raise SearchError('scope')
    if not all(isinstance(value, str) and 0 < len(value) <= 8192 and not any(character.isspace() for character in value) for value in (token, refresh)):
        raise SearchError('authorization')
    token_type = data.get('token_type')
    if type(lifetime) is not int or not 60 <= lifetime <= 86400 or not isinstance(token_type, str) or token_type.lower() != 'bearer':
        raise SearchError('unavailable')
    refresh_expires_at = previous.get('refresh_expires_at')
    if 'refresh_token_expires_in' in data:
        seconds = data['refresh_token_expires_in']
        if type(seconds) is not int or not 0 < seconds <= 10 * 366 * 86400:
            raise SearchError('unavailable')
        refresh_expires_at = timezone.now().timestamp() + seconds
    return {'access_token': token, 'refresh_token': refresh, 'scope': scope,
            'expires_at': timezone.now().timestamp() + lifetime, 'refresh_expires_at': refresh_expires_at,
            'client_id': settings.GOOGLE_SEARCH_CLIENT_ID}


@sensitive_variables()
@transaction.atomic
def begin(actor, project_id, session_key):
    configuration()
    cipher()
    actor, project = manager(actor, project_id)
    if not project.domain:
        raise ValidationError('Configura primero el dominio del proyecto.')
    Project.objects.select_for_update().get(pk=project.pk)
    OAuthAttempt.objects.filter(project=project, actor=actor, used_at=None).update(used_at=timezone.now())
    state = secrets.token_urlsafe(32)
    OAuthAttempt.objects.create(project=project, actor=actor, domain=project.domain,
        state_digest=digest(state), session_digest=digest(session_key), expires_at=timezone.now() + timedelta(minutes=10))
    return authorization_url(state)


@sensitive_variables()
def consume(actor, state, session_key):
    if not isinstance(state, str) or not 32 <= len(state) <= 100 or not session_key:
        raise SearchError('state')
    with transaction.atomic():
        attempt = OAuthAttempt.objects.select_for_update().filter(state_digest=digest(state), actor=actor,
            session_digest=digest(session_key), used_at=None, expires_at__gt=timezone.now()).first()
        if attempt is None:
            raise SearchError('state')
        attempt.used_at = timezone.now()
        attempt.save(update_fields=['used_at'])
    # Consumption stays committed even when subsequent checks or provider requests fail.
    _, project = manager(actor, attempt.project_id)
    if project.domain != attempt.domain:
        raise SearchError('state')
    return attempt


@sensitive_variables()
def complete(actor, attempt, code):
    if not isinstance(code, str) or not 1 <= len(code) <= 4096:
        raise SearchError('authorization')
    client = GoogleClient()
    credentials = normalized_tokens(client.exchange(code))
    entries = client.sites(credentials['access_token'])
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=attempt.project_id)
        actor, project = manager(actor, project.pk)
        if project.domain != attempt.domain or not OAuthAttempt.objects.filter(pk=attempt.pk, used_at=attempt.used_at).exists():
            raise SearchError('state')
        # A later authorization or disconnect supersedes a response that is still in flight.
        if OAuthAttempt.objects.filter(project=project, pk__gt=attempt.pk).exists():
            raise SearchError('state')
        SearchConnection.objects.filter(project=project).delete()
        connection = SearchConnection.objects.create(project=project, authorized_by=actor,
            sealed_credentials=seal(credentials), properties=allowed_properties(entries, project.domain))
        Activity.objects.create(organization=project.organization, actor=actor, action='search.connected')
    return connection


def authorized_connection(project, *, connection_id=None):
    query = SearchConnection.objects.filter(project=project)
    if connection_id:
        query = query.filter(pk=connection_id)
    connection = get_object_or_404(query)
    owner = connection.authorized_by
    if not owner or not owner.is_active or not can_manage(owner, project.organization):
        raise SearchError('authorization')
    return connection


@sensitive_variables()
def access_token(connection_id):
    # Serialize refresh/rotation without overwriting a more recent credential.
    with transaction.atomic():
        connection = SearchConnection.objects.select_for_update().get(pk=connection_id)
        credentials = unseal(connection)
        if credentials.get('client_id') != settings.GOOGLE_SEARCH_CLIENT_ID:
            raise SearchError('authorization')
        now = timezone.now().timestamp()
        if credentials.get('refresh_expires_at') and credentials['refresh_expires_at'] <= now:
            raise SearchError('authorization')
        if credentials['expires_at'] <= now + 60:
            credentials = normalized_tokens(GoogleClient().refresh(credentials['refresh_token']), credentials)
            connection.sealed_credentials = seal(credentials)
            connection.save(update_fields=['sealed_credentials'])
        return credentials['access_token']


@sensitive_variables()
def refresh_properties(actor, project_id, selected=None):
    _, project = manager(actor, project_id)
    connection = authorized_connection(project)
    entries = GoogleClient().sites(access_token(connection.pk))
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=project_id)
        _, project = manager(actor, project_id)
        connection = authorized_connection(project, connection_id=connection.pk)
        rows = allowed_properties(entries, project.domain)
        allowed = {row['siteUrl'] for row in rows}
        if selected is not None and selected not in allowed:
            raise ValidationError('Selecciona una propiedad autorizada que corresponda exactamente al dominio del proyecto.')
        connection.properties = rows
        connection.properties_checked_at = timezone.now()
        connection.selected_property = selected if selected is not None else (connection.selected_property if connection.selected_property in allowed else '')
        connection.save(update_fields=['properties', 'properties_checked_at', 'selected_property'])
    return connection


@transaction.atomic
def disconnect(actor, project_id):
    actor, project = manager(actor, project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    OAuthAttempt.objects.filter(project=project).delete()
    SearchConnection.objects.filter(project=project).delete()
    Activity.objects.create(organization=project.organization, actor=actor, action='search.disconnected')


def validate_dates(start, end):
    today = datetime.now(ZoneInfo('America/Los_Angeles')).date()
    if type(start) is not date or type(end) is not date or start > end or end >= today or (end-start).days >= 90 or start < today-timedelta(days=480):
        raise ValidationError('Elige hasta 90 días, anteriores a hoy y dentro de los últimos 480 días. Google puede conservar menos datos para la propiedad.')


@transaction.atomic
def enqueue(actor, project_id, start=None, end=None, *, inspection_url=None):
    if inspection_url is None:
        validate_dates(start, end)
    QueueState.objects.select_for_update().get(pk=1)
    actor, project = writable_project(actor, project_id)
    connection = authorized_connection(project)
    if not connection.selected_property or not property_matches(connection.selected_property, project.domain):
        raise ValidationError('El administrador debe seleccionar una propiedad de Search Console para este dominio.')
    if inspection_url is not None:
        try:
            parsed = urlsplit(inspection_url)
            valid = isinstance(inspection_url, str) and len(inspection_url) <= 2048 and parsed.scheme in {'http', 'https'} and parsed.hostname == project.domain
            valid = valid and not (parsed.username or parsed.password or parsed.port or parsed.fragment)
            valid = valid and (connection.selected_property.startswith('sc-domain:') or inspection_url.startswith(connection.selected_property))
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValidationError('La URL debe pertenecer al dominio del proyecto y al alcance de la propiedad seleccionada.')
    existing = AuditJob.objects.filter(project=project, status__in=ACTIVE).first()
    if existing:
        return existing, False
    active = AuditJob.objects.filter(status__in=ACTIVE)
    if active.count() >= 100 or active.filter(project__organization=project.organization).count() >= 20:
        raise ValidationError('La cola está llena. Espera a que termine otro trabajo.')
    job = AuditJob.objects.create(project=project, created_by=actor,
        kind=AuditJob.Kind.INSPECT if inspection_url is not None else AuditJob.Kind.SEARCH,
        source_search_connection=connection, source_connected_at=connection.connected_at, domain=project.domain,
        max_pages=2 if inspection_url is not None else 4)
    if inspection_url is not None:
        SearchInspection.objects.create(job=job, property_url=connection.selected_property, inspection_url=inspection_url)
    else:
        SearchImport.objects.create(job=job, property_url=connection.selected_property, start_date=start, end_date=end)
    Activity.objects.create(organization=project.organization, actor=actor, action='search.queued')
    return job, True
