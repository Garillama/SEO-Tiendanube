import hashlib
import secrets

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .access import can_manage
from .models import Activity, Invitation, Membership, Organization, ProjectAccess


@transaction.atomic
def change_member(actor, organization, member_id, *, role=None, remove=False):
    Organization.objects.select_for_update().get(pk=organization.pk)
    if not can_manage(actor, organization):
        raise PermissionDenied
    member = get_object_or_404(Membership, pk=member_id, organization=organization)
    if member.role == Membership.Role.ADMIN and member.user.is_active and (remove or role != Membership.Role.ADMIN):
        if Membership.objects.filter(organization=organization, role=Membership.Role.ADMIN, user__is_active=True).count() <= 1:
            raise ValidationError("La organización debe conservar al menos un administrador.")
    if remove:
        member.delete()
    else:
        if role not in Membership.Role.values:
            raise ValidationError("Rol no válido.")
        member.role = role
        member.save(update_fields=["role"])
    Activity.objects.create(organization=organization, actor=actor, action="membership.changed")


@transaction.atomic
def assign_project(actor, project, member, role):
    Organization.objects.select_for_update().get(pk=project.organization_id)
    if not can_manage(actor, project.organization):
        raise PermissionDenied
    if member.organization_id != project.organization_id or role not in ProjectAccess.Role.values:
        raise ValidationError("La asignación no pertenece a esta organización.")
    access, _ = ProjectAccess.objects.update_or_create(project=project, membership=member, defaults={"role": role})
    Activity.objects.create(organization=project.organization, actor=actor, action="project.access_assigned")
    return access


@transaction.atomic
def issue_invitation(actor, organization, username):
    Organization.objects.select_for_update().get(pk=organization.pk)
    if not can_manage(actor, organization):
        raise PermissionDenied
    recipient = get_user_model().objects.filter(username=username, is_active=True).first()
    if recipient is None:
        raise ValidationError("El operador debe preparar primero la cuenta de esa persona.")
    token = secrets.token_urlsafe(32)
    Invitation.objects.create(organization=organization, recipient=recipient, token_digest=hashlib.sha256(token.encode()).hexdigest())
    Activity.objects.create(organization=organization, actor=actor, action="invitation.issued")
    return token


@transaction.atomic
def accept_invitation(user, token):
    invitation = get_object_or_404(Invitation.objects.select_for_update(), token_digest=hashlib.sha256(token.encode()).hexdigest(), recipient=user)
    if invitation.accepted or invitation.revoked or invitation.expires_at <= timezone.now():
        raise ValidationError("La invitación caducó, fue revocada o ya se utilizó.")
    Membership.objects.get_or_create(organization=invitation.organization, user=user)
    invitation.accepted = True
    invitation.save(update_fields=["accepted"])
    Activity.objects.create(organization=invitation.organization, actor=user, action="invitation.accepted")
    return invitation.organization
