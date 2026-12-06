from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.test import TestCase, override_settings
from django.urls import reverse

from tiendanube.models import StoreConnection, StoreGrant
from tiendanube.providers import ProviderError
from tiendanube.services import assign_store, catalog_client, connect_store
from workspace.models import Membership, Organization, Project, ProjectAccess

KEY = Fernet.generate_key().decode()


@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY, CLUSTOK_APP_SLUG="prueba")
class ConnectionPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.operator = users.objects.create(username="store-operator", is_superuser=True, is_staff=True)
        cls.admin = users.objects.create(username="store-admin")
        cls.reader = users.objects.create(username="store-reader")
        cls.a = Organization.objects.create(name="Stores A")
        cls.b = Organization.objects.create(name="Stores B")
        Membership.objects.create(user=cls.admin, organization=cls.a, role="admin")
        member = Membership.objects.create(user=cls.reader, organization=cls.a)
        cls.project = Project.objects.create(organization=cls.a, name="Store project", domain="tienda.example")
        ProjectAccess.objects.create(project=cls.project, membership=member)
        cls.grant = StoreGrant.objects.create(organization=cls.a, store_id="123", app_slug="prueba")
        cls.foreign = StoreGrant.objects.create(organization=cls.b, store_id="456", app_slug="prueba")

    def provider_mocks(self):
        vault = patch("tiendanube.services.ClustokClient")
        api = patch("tiendanube.services.TiendanubeClient")
        vault_mock = vault.start()
        api_mock = api.start()
        self.addCleanup(vault.stop)
        self.addCleanup(api.stop)
        vault_mock.return_value.token.return_value = "private-token"
        api_mock.return_value.store.return_value = {"id": 123, "name": {"es": "Tienda"}, "domains": ["tienda.example"], "original_domain": "tienda.mitiendanube.com", "main_language": "es"}
        return vault_mock, api_mock

    def test_connection_is_encrypted_and_not_exposed_in_the_page(self):
        self.provider_mocks()
        connection = connect_store(self.admin, self.project.pk, self.grant.pk)
        self.assertNotEqual(connection.sealed_token, "private-token")
        self.assertEqual(Fernet(KEY.encode()).decrypt(connection.sealed_token.encode()), b"private-token")
        self.client.force_login(self.reader)
        response = self.client.get(reverse("project", args=[self.project.pk]))
        self.assertContains(response, "Tienda")
        self.assertNotContains(response, "private-token")
        self.assertNotContains(response, connection.sealed_token)

    def test_reader_and_foreign_store_are_rejected_before_any_provider_call(self):
        vault, _ = self.provider_mocks()
        with self.assertRaises(PermissionDenied):
            connect_store(self.reader, self.project.pk, self.grant.pk)
        with self.assertRaises(Http404):
            connect_store(self.admin, self.project.pk, self.foreign.pk)
        vault.assert_not_called()

    def test_wrong_domain_or_failed_catalog_access_preserves_existing_connection(self):
        _, api = self.provider_mocks()
        old = connect_store(self.admin, self.project.pk, self.grant.pk).sealed_token
        api.return_value.store.return_value["domains"] = ["other.example"]
        with self.assertRaises(ValidationError):
            connect_store(self.admin, self.project.pk, self.grant.pk)
        self.assertEqual(StoreConnection.objects.get(project=self.project).sealed_token, old)
        api.return_value.store.return_value["domains"] = ["tienda.example"]
        api.return_value.check_catalog.side_effect = ProviderError("forbidden")
        with self.assertRaises(ProviderError):
            connect_store(self.admin, self.project.pk, self.grant.pk)
        self.assertEqual(StoreConnection.objects.get(project=self.project).sealed_token, old)

    def test_revocation_during_verification_stops_the_connection_commit(self):
        _, api = self.provider_mocks()
        api.return_value.check_catalog.side_effect = lambda: Membership.objects.filter(user=self.admin).update(role="member")
        with self.assertRaises(Http404):
            connect_store(self.admin, self.project.pk, self.grant.pk)
        self.assertFalse(StoreConnection.objects.exists())

    def test_only_operator_can_list_or_assign_global_vault_stores(self):
        with patch("tiendanube.views.ClustokClient") as vault:
            self.client.force_login(self.admin)
            response = self.client.post(reverse("store_grants"), {"action": "load"})
            self.assertEqual(response.status_code, 403)
            vault.assert_not_called()
        with self.assertRaises(PermissionDenied):
            assign_store(self.admin, self.a, "123")
        self.provider_mocks()
        with self.assertRaises(ValidationError):
            assign_store(self.operator, self.b, "123")

    def test_revoking_an_assignment_removes_its_saved_connections(self):
        self.provider_mocks()
        connect_store(self.admin, self.project.pk, self.grant.pk)
        self.client.force_login(self.operator)
        self.client.post(reverse("store_revoke", args=[self.grant.pk]))
        self.assertFalse(StoreConnection.objects.exists())
        self.assertFalse(StoreGrant.objects.filter(pk=self.grant.pk).exists())

    def test_changed_project_domain_invalidates_catalog_access(self):
        self.provider_mocks()
        connect_store(self.admin, self.project.pk, self.grant.pk)
        self.project.domain = "other.example"
        self.project.save(update_fields=["domain"])
        with self.assertRaises(Http404):
            catalog_client(self.admin, self.project.pk)

    @override_settings(TIENDANUBE_ENCRYPTION_KEY="")
    def test_missing_encryption_key_stops_before_reading_the_vault(self):
        vault, _ = self.provider_mocks()
        with self.assertRaises(ProviderError):
            connect_store(self.admin, self.project.pk, self.grant.pk)
        vault.assert_not_called()
