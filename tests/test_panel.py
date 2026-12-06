from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from workspace.models import Membership, Organization, Project


class PanelFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create(username="panel-admin")
        cls.organization = Organization.objects.create(name="Panel organization")
        cls.foreign = Organization.objects.create(name="Foreign organization")
        Membership.objects.create(organization=cls.organization, user=cls.user, role="admin")
        Project.objects.create(organization=cls.organization, name="Perfumes")
        Project.objects.create(organization=cls.organization, name="Maquillaje")
        Project.objects.create(organization=cls.foreign, name="Foreign result")

    def test_full_page_filters_work_without_javascript(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("workspace"), {"q": "Perfumes"})
        self.assertContains(response, "<!doctype html>")
        self.assertContains(response, "Perfumes")
        self.assertNotContains(response, "Maquillaje")
        self.assertNotContains(response, "Foreign result")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_partial_and_history_responses_are_distinct(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("workspace"), {"q": "Perfumes"}, HTTP_HX_REQUEST="true")
        self.assertNotContains(response, "<!doctype html>")
        self.assertContains(response, "Perfumes")
        self.assertIn("HX-Request", response["Vary"])
        self.assertContains(response, 'id="project-total" hx-swap-oob="true"')
        restored = self.client.get(reverse("workspace"), HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true")
        self.assertContains(restored, "<!doctype html>")

    def test_foreign_organization_filter_cannot_expand_access(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("workspace"), {"organization": str(self.foreign.pk)})
        self.assertTrue(response.context["filter_form"].errors)
        self.assertEqual(response.context["projects"].paginator.count, 0)
        self.assertNotContains(response, "Foreign result")

    def test_partial_request_with_expired_session_redirects_the_whole_page(self):
        response = self.client.get(reverse("workspace"), HTTP_HX_REQUEST="true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["HX-Redirect"], "/login/?next=/app/")

    def test_sidebar_links_stay_in_current_project_and_keep_operator_tools_private(self):
        self.client.force_login(self.user)
        project = Project.objects.get(name="Perfumes")
        response = self.client.get(reverse("audit_jobs", args=[project.pk]))
        self.assertContains(response, 'aria-current="page"', count=1)
        self.assertContains(response, reverse("keywords", args=[project.pk]))
        self.assertContains(response, reverse("reports", args=[project.pk]))
        self.assertNotContains(response, reverse("store_grants"))
        self.assertNotContains(response, reverse("organization_create"))
        self.assertContains(response, 'aria-label="Principal"')
