from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.shortcuts import get_object_or_404

from .models import Membership, Organization, Project


def operator(user):
    return user.is_authenticated and user.is_active and user.is_superuser


def organizations_for(user):
    if not user.is_authenticated or not user.is_active:
        return Organization.objects.none()
    if operator(user):
        return Organization.objects.all()
    return Organization.objects.filter(memberships__user=user).distinct()


def organization_for(user, organization_id, *, manage=False):
    organization = get_object_or_404(organizations_for(user), pk=organization_id)
    if manage and not can_manage(user, organization):
        raise PermissionDenied
    return organization


def can_manage(user, organization):
    return operator(user) or (user.is_authenticated and user.is_active and Membership.objects.filter(
        organization=organization, user=user, role=Membership.Role.ADMIN,
    ).exists())


def projects_for(user, *, archived=False):
    queryset = Project.objects.filter(archived=archived)
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if operator(user):
        return queryset
    return queryset.filter(
        Q(organization__memberships__user=user, organization__memberships__role=Membership.Role.ADMIN)
        | Q(accesses__membership__user=user, accesses__membership__organization=F("organization"))
    ).distinct()


def project_for(user, project_id, *, manage=False, archived=False):
    project = get_object_or_404(projects_for(user, archived=archived).select_related("organization"), pk=project_id)
    if manage and not can_manage(user, project.organization):
        raise PermissionDenied
    return project
