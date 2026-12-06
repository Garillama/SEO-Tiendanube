import hashlib
from urllib.parse import urlencode
from django.core.paginator import Paginator
from django.utils.cache import patch_vary_headers

from django.db import transaction
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django import forms
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .access import can_manage, operator, organization_for, organizations_for, project_for, projects_for
from .forms import InvitationForm, MembershipForm, OrganizationForm, ProjectAccessForm, ProjectForm, ProjectFilterForm
from .models import Activity, Invitation, Membership, ProjectAccess
from django.conf import settings
from tiendanube.forms import ConnectForm
from tiendanube.models import StoreConnection
from .services import accept_invitation, assign_project, change_member, issue_invitation


@login_required
def index(request):
    organizations = organizations_for(request.user)
    form = ProjectFilterForm(request.GET, organizations=organizations)
    projects = projects_for(request.user).select_related("organization")
    filters = {}
    if form.is_valid():
        query = form.cleaned_data["q"]
        organization = form.cleaned_data["organization"]
        if query:
            projects = projects.filter(name__icontains=query)
            filters["q"] = query
        if organization:
            projects = projects.filter(organization=organization)
            filters["organization"] = str(organization.pk)
    else:
        projects = projects.none()
    page = Paginator(projects, 24).get_page(request.GET.get("page"))
    partial = request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"
    response = render(request, "workspace/project_results.html" if partial else "workspace/index.html", {
        "organizations": organizations, "projects": page, "filter_form": form,
        "search_query": urlencode(filters), "is_partial": partial,
    })
    patch_vary_headers(response, ["HX-Request", "HX-History-Restore-Request"])
    return response


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def organization_create(request):
    if not operator(request.user):
        raise PermissionDenied
    form = OrganizationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        organization = form.save()
        Membership.objects.create(organization=organization, user=request.user, role=Membership.Role.ADMIN)
        return redirect("organization", organization_id=organization.pk)
    return render(request, "workspace/form.html", {"form": form, "title": "Crear organización"})


@login_required
def organization_detail(request, organization_id):
    organization = organization_for(request.user, organization_id)
    manage = can_manage(request.user, organization)
    return render(request, "workspace/organization.html", {
        "organization": organization, "manage": manage,
        "projects": projects_for(request.user).filter(organization=organization),
        "archived_projects": projects_for(request.user, archived=True).filter(organization=organization) if manage else [],
        "members": organization.memberships.select_related("user") if manage else [],
        "invitations": organization.invitations.filter(accepted=False, revoked=False).select_related("recipient") if manage else [],
        "invitation_form": InvitationForm(),
    })


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def project_edit(request, organization_id, project_id=None):
    organization = organization_for(request.user, organization_id, manage=True)
    project = project_for(request.user, project_id, manage=True) if project_id else None
    if project and project.organization_id != organization.pk:
        raise PermissionDenied
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.organization = organization
        item.save()
        Activity.objects.create(organization=organization, actor=request.user, action="project.saved")
        return redirect("project", project_id=item.pk)
    return render(request, "workspace/form.html", {"form": form, "title": "Editar proyecto" if project else "Crear proyecto"})


@login_required
def project_detail(request, project_id):
    project = project_for(request.user, project_id)
    manage = can_manage(request.user, project.organization)
    return render(request, "workspace/project.html", {
        "connection": StoreConnection.objects.select_related("grant").filter(project=project, grant__organization=project.organization, checked_domain=project.domain).first(),
        "connect_form": ConnectForm(organization=project.organization, app_slug=settings.CLUSTOK_APP_SLUG),
        "project": project, "manage": manage,
        "access_form": ProjectAccessForm(organization=project.organization),
        "accesses": project.accesses.select_related("membership__user") if manage else [],
    })


@login_required
@require_POST
@transaction.atomic
def project_state(request, project_id, action):
    if action not in {"archive", "restore", "delete"}:
        raise PermissionDenied
    project = project_for(request.user, project_id, manage=True, archived=action != "archive")
    organization_id = project.organization_id
    if action == "delete":
        if request.POST.get("confirm") != "yes":
            messages.error(request, "Confirma la eliminación definitiva.")
            return redirect("organization", organization_id=organization_id)
        project.delete()
    else:
        project.archived = action == "archive"
        project.save(update_fields=["archived"])
    Activity.objects.create(organization_id=organization_id, actor=request.user, action=f"project.{action}")
    return redirect("organization", organization_id=organization_id)


@login_required
@require_POST
def project_access(request, project_id):
    project = project_for(request.user, project_id, manage=True)
    if request.POST.get("action") == "remove":
        try:
            access_id = forms.IntegerField(min_value=1).clean(request.POST.get("access_id"))
        except ValidationError:
            return HttpResponseBadRequest("Asignación no válida.")
        get_object_or_404(ProjectAccess, pk=access_id, project=project).delete()
        Activity.objects.create(organization=project.organization, actor=request.user, action="project.access_removed")
    else:
        form = ProjectAccessForm(request.POST, organization=project.organization)
        if not form.is_valid():
            messages.error(request, "Revisa la persona y el acceso seleccionado.")
        else:
            assign_project(request.user, project, form.cleaned_data["membership"], form.cleaned_data["role"])
    return redirect("project", project_id=project.pk)


@login_required
@require_POST
def member_change(request, organization_id, member_id):
    organization = organization_for(request.user, organization_id, manage=True)
    form = MembershipForm(request.POST)
    try:
        if request.POST.get("action") == "remove":
            change_member(request.user, organization, member_id, remove=True)
        elif form.is_valid():
            change_member(request.user, organization, member_id, role=form.cleaned_data["role"])
        else:
            raise ValidationError("Rol no válido.")
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return redirect("organization", organization_id=organization.pk)


@login_required
@require_POST
def invitation_issue(request, organization_id):
    organization = organization_for(request.user, organization_id, manage=True)
    form = InvitationForm(request.POST)
    if form.is_valid():
        try:
            token = issue_invitation(request.user, organization, form.cleaned_data["username"])
            return render(request, "workspace/invitation_link.html", {"invitation_path": reverse("invitation_accept", args=[token]), "organization": organization})
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
    else:
        messages.error(request, "Indica un usuario válido.")
    return redirect("organization", organization_id=organization.pk)


@login_required
@require_POST
def invitation_revoke(request, organization_id, invitation_id):
    organization = organization_for(request.user, organization_id, manage=True)
    invitation = get_object_or_404(Invitation, pk=invitation_id, organization=organization)
    invitation.revoked = True
    invitation.save(update_fields=["revoked"])
    Activity.objects.create(organization=organization, actor=request.user, action="invitation.revoked")
    return redirect("organization", organization_id=organization.pk)


@login_required
@require_http_methods(["GET", "POST"])
def invitation_accept(request, token):
    invitation = get_object_or_404(Invitation.objects.select_related("organization"), token_digest=hashlib.sha256(token.encode()).hexdigest(), recipient=request.user)
    if request.method == "POST":
        try:
            organization = accept_invitation(request.user, token)
            return redirect("organization", organization_id=organization.pk)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
    return render(request, "workspace/invitation_accept.html", {"invitation": invitation})
