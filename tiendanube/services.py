from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from workspace.access import operator, project_for
from workspace.models import Activity, Organization
from .models import StoreConnection, StoreGrant
from .providers import ClustokClient, ProviderError, TiendanubeClient, store_id


def cipher():
    try:
        return Fernet(settings.TIENDANUBE_ENCRYPTION_KEY.encode())
    except (ValueError, TypeError):
        raise ProviderError("configuration") from None


def hostname(value):
    try:
        result = urlsplit(value if "://" in value else "https://" + value)
        if result.username or result.password or not result.hostname:
            raise ValueError
        return result.hostname.encode("idna").decode().lower()
    except (ValueError, UnicodeError):
        raise ProviderError("unavailable") from None


def assign_store(actor, organization, requested_store):
    if not operator(actor):
        raise PermissionDenied
    requested_store = store_id(requested_store)
    # Recheck authorization in the vault; a caller cannot invent a store ID.
    ClustokClient().token(requested_store)
    actor = get_user_model().objects.get(pk=actor.pk)
    if not operator(actor):
        raise PermissionDenied
    try:
        with transaction.atomic():
            grant, _ = StoreGrant.objects.get_or_create(
                store_id=requested_store, app_slug=settings.CLUSTOK_APP_SLUG,
                defaults={"organization": organization},
            )
            if grant.organization_id != organization.pk:
                raise ValidationError("La tienda ya está asignada a otra organización. Revoca esa asignación antes de moverla.")
            Activity.objects.create(organization=organization, actor=actor, action="store.assigned")
            return grant
    except IntegrityError:
        raise ValidationError("La asignación cambió. Actualiza la página y revisa la tienda.") from None


def connect_store(actor, project_id, grant_id):
    project = project_for(actor, project_id, manage=True)
    grant = get_object_or_404(StoreGrant, pk=grant_id, organization=project.organization, app_slug=settings.CLUSTOK_APP_SLUG)
    if not project.domain:
        raise ValidationError("Configura primero el dominio del proyecto para comprobar la tienda.")
    encryption = cipher()
    token = ClustokClient().token(grant.store_id)
    client = TiendanubeClient(grant.store_id, token)
    store = client.store()
    if hostname(project.domain) not in {hostname(value) for value in [*store["domains"], store["original_domain"]]}:
        raise ValidationError("El dominio del proyecto no coincide con los dominios de esa tienda.")
    client.check_catalog()
    with transaction.atomic():
        Organization.objects.select_for_update().get(pk=project.organization_id)
        current_actor = get_user_model().objects.get(pk=actor.pk)
        current = project_for(current_actor, project_id, manage=True)
        get_object_or_404(StoreGrant, pk=grant_id, organization=current.organization)
        if current.domain != project.domain:
            raise ValidationError("El dominio cambió durante la comprobación. Vuelve a conectar.")
        connection, _ = StoreConnection.objects.update_or_create(project=current, defaults={
            "grant": grant, "store_name": store["name"].get(store["main_language"]) or next(iter(store["name"].values()), grant.store_id),
            "language": store["main_language"], "checked_domain": current.domain, "sealed_token": encryption.encrypt(token.encode()).decode(),
        })
        Activity.objects.create(organization=current.organization, actor=current_actor, action="store.connected")
        return connection


@transaction.atomic
def disconnect_store(actor, project_id):
    project = project_for(actor, project_id, manage=True)
    StoreConnection.objects.filter(project=project).delete()
    Activity.objects.create(organization=project.organization, actor=actor, action="store.disconnected")


def catalog_client(actor, project_id):
    project = project_for(actor, project_id)
    connection = get_object_or_404(StoreConnection.objects.select_related("grant"), project=project, grant__organization=project.organization, checked_domain=project.domain)
    try:
        token = cipher().decrypt(connection.sealed_token.encode()).decode()
    except (InvalidToken, UnicodeError):
        raise ProviderError("configuration") from None
    return TiendanubeClient(connection.grant.store_id, token), connection.language
