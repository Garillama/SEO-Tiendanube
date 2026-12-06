from unittest.mock import patch

from cryptography.fernet import Fernet
import httpx
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from tiendanube.models import StoreConnection, StoreGrant
from tiendanube.providers import ProviderError, TiendanubeClient
from workspace.models import Membership, Organization, Project


class CatalogProviderTests(SimpleTestCase):
    def provider_client(self, payload, headers=None):
        return TiendanubeClient("123", "private-token", transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload, headers=headers or {})))

    def test_localization_pagination_and_empty_fields_preserve_their_meaning(self):
        payload = [{"id": 1, "name": {"es": "Bronceador", "pt": "Bronzeador"}, "handle": {"es": "bronceador"}, "seo_title": {"es": ""}, "published": False}]
        result = self.provider_client(payload, {"Link": '<https://api.tiendanube.com/2025-03/123/products?page=3>; rel="next"', "x-total-count": "72"}).catalog("products", 1, "es")
        self.assertEqual(result["items"][0]["name"], "Bronceador")
        self.assertEqual(result["items"][0]["seo_title"], "")
        self.assertIsNone(result["items"][0]["seo_description"])
        self.assertEqual(result["items"][0]["visibility"], "No aparece en listados")
        self.assertEqual(result["next_page"], 3)
        self.assertEqual(result["total"], 72)

    def test_next_links_cannot_change_host_store_resource_or_loop(self):
        links = ["https://evil.example/2025-03/123/products?page=2", "https://api.tiendanube.com/2025-03/456/products?page=2", "https://api.tiendanube.com/2025-03/123/categories?page=2", "https://api.tiendanube.com/2025-03/123/products?page=1", "https://api.tiendanube.com/2025-03/123/products?page=2&page=3"]
        for link in links:
            with self.subTest(link=link):
                with self.assertRaises(ProviderError):
                    self.provider_client([], {"Link": f'<{link}>; rel="next"'}).catalog("products", 1, "es")

    def test_categories_can_be_read_with_unknown_totals_and_missing_seo_values(self):
        result = self.provider_client([{"id": 4, "name": {"es": "Rostro"}, "handle": {"es": "rostro"}}]).catalog("categories", 1, "es")
        self.assertEqual(result["items"][0]["name"], "Rostro")
        self.assertIsNone(result["total"])
        self.assertIsNone(result["next_page"])

    def test_invalid_rows_fail_instead_of_becoming_empty_catalogs(self):
        with self.assertRaises(ProviderError):
            self.provider_client([{"id": True, "name": {"es": "Invalid"}, "handle": {"es": "invalid"}}]).catalog("products", 1, "es")


KEY = Fernet.generate_key().decode()


@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class CatalogAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create(username="catalog-admin")
        cls.foreign_user = get_user_model().objects.create(username="catalog-other")
        cls.a = Organization.objects.create(name="Catalog A")
        cls.b = Organization.objects.create(name="Catalog B")
        Membership.objects.create(organization=cls.a, user=cls.user, role="admin")
        Membership.objects.create(organization=cls.b, user=cls.foreign_user, role="admin")
        cls.project = Project.objects.create(organization=cls.a, name="Catalog", domain="tienda.example")
        cls.grant = StoreGrant.objects.create(organization=cls.a, store_id="123", app_slug="clustok")
        StoreConnection.objects.create(project=cls.project, grant=cls.grant, store_name="Tienda", language="es", checked_domain="tienda.example", sealed_token=Fernet(KEY.encode()).encrypt(b"private-token").decode())

    def result(self):
        return {"items": [{"id": 1, "name": "<script>alert(1)</script>", "handle": "maquillaje", "seo_title": "", "seo_description": None, "visibility": "Visible"}], "page": 1, "next_page": 2, "previous_page": None, "total": 60, "language": "es"}

    def test_page_escapes_catalog_content_and_does_not_publish_tokens(self):
        self.client.force_login(self.user)
        with patch("tiendanube.providers.TiendanubeClient.catalog", return_value=self.result()):
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "private-token")
        self.assertContains(response, "Sin valor guardado")
        self.assertContains(response, "La API no devolvió este dato")
        self.assertContains(response, "60 elementos")

    def test_access_to_another_project_does_not_trigger_provider_requests(self):
        self.client.force_login(self.foreign_user)
        with patch("tiendanube.views.catalog_client") as provider:
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]))
            self.assertEqual(response.status_code, 404)
            provider.assert_not_called()

    def test_malformed_filters_do_not_trigger_provider_requests(self):
        self.client.force_login(self.user)
        for page in ["0", "100001", "invalid"]:
            with patch("tiendanube.views.catalog_client") as provider:
                response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]), {"page": page})
                self.assertTrue(response.context["form"].errors)
                provider.assert_not_called()

    def test_local_search_is_limited_to_the_fetched_page(self):
        self.client.force_login(self.user)
        with patch("tiendanube.providers.TiendanubeClient.catalog", return_value=self.result()):
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]), {"q": "nonexistent"}, HTTP_HX_REQUEST="true")
        self.assertEqual(response.context["items"], [])
        self.assertContains(response, "0 coincidencias de 1 elemento")
        self.assertContains(response, "60 elementos")
        self.assertNotContains(response, "<!doctype html>")

    def test_provider_errors_are_shown_without_false_zero_counts(self):
        self.client.force_login(self.user)
        with patch("tiendanube.providers.TiendanubeClient.catalog", side_effect=ProviderError("rate_limited")):
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]))
        self.assertContains(response, "límite de consultas")
        self.assertIsNone(response.context["result"])

    def test_inconsistent_connection_cannot_leak_another_organizations_store(self):
        self.client.force_login(self.user)
        foreign = StoreGrant.objects.create(organization=self.b, store_id="456", app_slug="clustok")
        StoreConnection.objects.filter(project=self.project).update(grant=foreign)
        with patch("tiendanube.providers.TiendanubeClient.catalog") as provider:
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]))
            self.assertEqual(response.status_code, 404)
            provider.assert_not_called()

    def test_partial_pagination_returns_the_form_for_the_current_page(self):
        self.client.force_login(self.user)
        data = self.result()
        data.update(page=2, next_page=None, previous_page=1)
        with patch("tiendanube.providers.TiendanubeClient.catalog", return_value=data):
            response = self.client.get(reverse("catalog", args=[self.project.pk, "products"]), {"page": "2"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, 'name="page"')
        self.assertEqual(response.context["form"]["page"].value(), "2")
