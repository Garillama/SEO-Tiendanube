from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_GET
from django.utils.cache import patch_vary_headers
from urllib.parse import urlencode

from workspace.access import operator, project_for
from workspace.models import Activity, Organization
from .forms import CatalogFilterForm, ConnectForm, GrantForm
from .models import StoreGrant
from .providers import ClustokClient, ProviderError
from .services import assign_store, catalog_client, connect_store, disconnect_store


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


@login_required
@require_GET
def catalog(request, project_id, resource):
    project = project_for(request.user, project_id)
    if resource not in {"products", "categories"}:
        from django.http import Http404
        raise Http404
    form = CatalogFilterForm({"page": request.GET.get("page", "1"), "q": request.GET.get("q", "")})
    result = None
    error = None
    items = []
    query = ""
    if form.is_valid():
        try:
            client, language = catalog_client(request.user, project.pk)
            result = client.catalog(resource, form.cleaned_data["page"], language)
            query = form.cleaned_data["q"]
            needle = query.casefold()
            items = [item for item in result["items"] if not needle or needle in item["name"].casefold() or needle in item["handle"].casefold()]
        except ProviderError as problem:
            error = str(problem)
    partial = request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"
    response = render(request, "tiendanube/catalog_results.html" if partial else "tiendanube/catalog.html", {
        "project": project, "resource": resource, "form": form, "result": result,
        "items": items, "error": error, "search_query": urlencode({"q": query}),
        "title": "Productos" if resource == "products" else "Categorías",
    })
    patch_vary_headers(response, ["HX-Request", "HX-History-Restore-Request"])
    return response
