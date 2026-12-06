from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from workspace.access import operator, project_for
from workspace.models import Activity, Organization
from .forms import ConnectForm, GrantForm
from .models import StoreGrant
from .providers import ClustokClient, ProviderError
from .services import assign_store, connect_store, disconnect_store


@login_required
@require_http_methods(["GET", "POST"])
def grants(request):
    if not operator(request.user):
        raise PermissionDenied
    stores = None
    error = None
    form = GrantForm(request.POST if request.method == "POST" and request.POST.get("action") == "assign" else None)
    if request.method == "POST":
        try:
            if request.POST.get("action") == "load":
                stores = ClustokClient().stores()
            elif request.POST.get("action") == "assign" and form.is_valid():
                assign_store(request.user, form.cleaned_data["organization"], form.cleaned_data["store_id"])
                messages.success(request, "Tienda asignada a la organización.")
                return redirect("store_grants")
        except (ProviderError, ValidationError) as problem:
            error = " ".join(problem.messages) if isinstance(problem, ValidationError) else str(problem)
    return render(request, "tiendanube/grants.html", {"stores": stores, "grants": StoreGrant.objects.select_related("organization"), "form": form, "error": error, "vault_configured": bool(settings.CLUSTOK_API_KEY)})


@login_required
@require_POST
@transaction.atomic
def revoke(request, grant_id):
    if not operator(request.user):
        raise PermissionDenied
    grant = get_object_or_404(StoreGrant, pk=grant_id)
    Organization.objects.select_for_update().get(pk=grant.organization_id)
    organization = grant.organization
    grant.delete()
    Activity.objects.create(organization=organization, actor=request.user, action="store.assignment_revoked")
    messages.success(request, "Asignación revocada y conexiones locales retiradas.")
    return redirect("store_grants")


@login_required
@require_POST
def connect(request, project_id):
    project = project_for(request.user, project_id, manage=True)
    form = ConnectForm(request.POST, organization=project.organization, app_slug=settings.CLUSTOK_APP_SLUG)
    if form.is_valid():
        try:
            connect_store(request.user, project.pk, form.cleaned_data["grant"].pk)
            messages.success(request, "Tienda conectada y acceso de lectura verificado.")
        except (ProviderError, ValidationError) as error:
            messages.error(request, " ".join(error.messages) if isinstance(error, ValidationError) else str(error))
    else:
        messages.error(request, "Selecciona una tienda asignada a esta organización.")
    return redirect("project", project_id=project.pk)


@login_required
@require_POST
def disconnect(request, project_id):
    disconnect_store(request.user, project_id)
    messages.success(request, "Conexión local retirada. La instalación de Clustok sigue autorizada en Tiendanube.")
    return redirect("project", project_id=project_id)
