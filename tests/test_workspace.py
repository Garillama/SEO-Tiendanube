from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from workspace.models import Invitation, Membership, Organization, Project, ProjectAccess
from workspace.services import accept_invitation, change_member, issue_invitation


class WorkspacePermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.admin = users.objects.create(username="admin-a")
        cls.other = users.objects.create(username="admin-b")
        cls.reader = users.objects.create(username="reader")
        cls.invited = users.objects.create(username="invited")
        cls.staff = users.objects.create(username="staff", is_staff=True)
        cls.operator = users.objects.create(username="operator", is_staff=True, is_superuser=True)
        cls.a = Organization.objects.create(name="Organization A")
        cls.b = Organization.objects.create(name="Organization B")
        Membership.objects.create(organization=cls.a, user=cls.admin, role="admin")
        Membership.objects.create(organization=cls.b, user=cls.other, role="admin")
        cls.member = Membership.objects.create(organization=cls.a, user=cls.reader)
        cls.p = Project.objects.create(organization=cls.a, name="Assigned project")
        cls.q = Project.objects.create(organization=cls.a, name="Unassigned project")
        cls.r = Project.objects.create(organization=cls.b, name="Foreign project")
        ProjectAccess.objects.create(project=cls.p, membership=cls.member)

    def test_anonymous_users_must_sign_in(self):
        response = self.client.get(reverse("workspace"))
        self.assertRedirects(response, "/login/?next=/app/", fetch_redirect_response=False)

    def test_reader_sees_only_assigned_projects_and_cannot_manage(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("workspace"))
        self.assertContains(response, self.p.name)
        self.assertNotContains(response, self.q.name)
        self.assertNotContains(response, self.r.name)
        self.assertEqual(self.client.get(reverse("project", args=[self.q.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("project", args=[self.r.pk])).status_code, 404)
        response = self.client.post(reverse("project_state", args=[self.p.pk, "archive"]))
        self.assertEqual(response.status_code, 403)
        self.p.refresh_from_db()
        self.assertFalse(self.p.archived)

    def test_organization_admin_cannot_access_another_organization(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("organization", args=[self.b.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("project", args=[self.r.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("project_create", args=[self.b.pk]), {"name": "Invalid"}).status_code, 404)

    def test_staff_status_is_not_operator_access(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("project", args=[self.p.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("organization_create")).status_code, 403)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_operator_can_create_an_organization(self):
        self.client.force_login(self.operator)
        self.assertEqual(self.client.post(reverse("organization_create"), {"name": "Codefy"}).status_code, 302)
        self.assertTrue(Membership.objects.filter(organization__name="Codefy", user=self.operator, role="admin").exists())

    def test_revoking_membership_removes_project_access(self):
        change_member(self.admin, self.a, self.member.pk, remove=True)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("project", args=[self.p.pk])).status_code, 404)
        self.assertFalse(ProjectAccess.objects.filter(membership_id=self.member.pk).exists())

    def test_cannot_remove_or_demote_the_last_administrator(self):
        admin_member = Membership.objects.get(user=self.admin)
        with self.assertRaises(ValidationError):
            change_member(self.admin, self.a, admin_member.pk, role="member")
        with self.assertRaises(ValidationError):
            change_member(self.admin, self.a, admin_member.pk, remove=True)
        admin_member.refresh_from_db()
        self.assertEqual(admin_member.role, "admin")

    def test_tampered_project_assignment_cannot_cross_organizations(self):
        # Even an invalid row inserted outside the service cannot confer access.
        ProjectAccess.objects.create(project=self.r, membership=self.member)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("project", args=[self.r.pk])).status_code, 404)
        self.client.force_login(self.admin)
        foreign_member = Membership.objects.get(user=self.other)
        self.client.post(reverse("project_access", args=[self.p.pk]), {"membership": foreign_member.pk, "role": "editor"})
        self.assertFalse(ProjectAccess.objects.filter(project=self.p, membership=foreign_member).exists())

    def test_archiving_hides_project_and_deleting_requires_confirmation(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("project_state", args=[self.p.pk, "archive"]))
        self.assertEqual(self.client.get(reverse("project", args=[self.p.pk])).status_code, 404)
        self.client.post(reverse("project_state", args=[self.p.pk, "delete"]))
        self.assertTrue(Project.objects.filter(pk=self.p.pk).exists())
        self.client.post(reverse("project_state", args=[self.p.pk, "restore"]))
        self.assertEqual(self.client.get(reverse("project", args=[self.p.pk])).status_code, 200)
        self.client.post(reverse("project_state", args=[self.p.pk, "archive"]))
        self.client.post(reverse("project_state", args=[self.p.pk, "delete"]), {"confirm": "yes"})
        self.assertFalse(Project.objects.filter(pk=self.p.pk).exists())

    def test_invitation_is_recipient_bound_single_use_and_revocable(self):
        token = issue_invitation(self.admin, self.a, self.invited.username)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("invitation_accept", args=[token])).status_code, 404)
        accept_invitation(self.invited, token)
        with self.assertRaises(ValidationError):
            accept_invitation(self.invited, token)
        self.assertEqual(Membership.objects.filter(user=self.invited, organization=self.a).count(), 1)
        token = issue_invitation(self.admin, self.a, self.invited.username)
        Invitation.objects.filter(recipient=self.invited, accepted=False).update(revoked=True)
        with self.assertRaises(ValidationError):
            accept_invitation(self.invited, token)

    def test_authenticated_mutations_still_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        response = client.post(reverse("project_state", args=[self.p.pk, "archive"]))
        self.assertEqual(response.status_code, 403)

    def test_invalid_domain_is_a_form_error_not_a_server_error(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("project_create", args=[self.a.pk]), {"name": "Invalid domain", "domain": "https://example.com:invalid"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.filter(name="Invalid domain").exists())
