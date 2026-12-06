import httpx
from django.test import SimpleTestCase, override_settings

from tiendanube.providers import ClustokClient, ProviderError, TiendanubeClient


@override_settings(CLUSTOK_API_KEY="test-vault-key", CLUSTOK_APP_SLUG="prueba")
class ProviderContractTests(SimpleTestCase):
    def test_vault_list_does_not_return_tokens_and_uses_the_selected_app(self):
        def handler(request):
            self.assertEqual(str(request.url), "https://nubeproxy.app.codefy.com.mx/tokens")
            self.assertEqual(request.headers["x-api-key"], "test-vault-key")
            return httpx.Response(200, json=[{"store_id": "123", "app_slug": "prueba", "access_token": "private-token", "scope": "read_products"}])
        client = ClustokClient(transport=httpx.MockTransport(handler))
        self.assertEqual(client.stores(), [{"store_id": "123", "scope": "read_products"}])
        self.assertEqual(client.token("123"), "private-token")

    def test_store_identity_is_verified_and_private_fields_are_removed(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer private-token")
            self.assertEqual(request.url.path, "/2025-03/123/store")
            return httpx.Response(200, json={"id": 123, "name": {"es": "Tienda"}, "domains": ["tienda.example"], "original_domain": "tienda.mitiendanube.com", "main_language": "es", "email": "private@example.com"})
        client = TiendanubeClient("123", "private-token", transport=httpx.MockTransport(handler))
        self.assertNotIn("email", client.store())
        wrong = TiendanubeClient("456", "private-token", transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"id": 123})))
        with self.assertRaises(ProviderError):
            wrong.store()

    def test_redirects_and_upstream_errors_are_not_retried_or_leaked(self):
        for status, code in [(302, "unavailable"), (401, "unauthorized"), (403, "forbidden"), (429, "rate_limited"), (500, "unavailable")]:
            with self.subTest(status=status):
                calls = []
                def handler(request):
                    calls.append(request)
                    return httpx.Response(status, text="private-token", headers={"Location": "https://attacker.example"})
                client = TiendanubeClient("123", "private-token", transport=httpx.MockTransport(handler))
                with self.assertRaises(ProviderError) as result:
                    client.store()
                self.assertEqual(result.exception.code, code)
                self.assertNotIn("private-token", str(result.exception))
                self.assertEqual(len(calls), 1)

    def test_missing_or_ambiguous_credentials_fail_closed(self):
        row = {"store_id": "123", "app_slug": "prueba", "access_token": "private-token", "scope": "read_products"}
        for entries in [[], [row, row]]:
            client = ClustokClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=entries)))
            with self.assertRaises(ProviderError):
                client.token("123")

    def test_oversized_json_is_rejected(self):
        client = TiendanubeClient("123", "private-token", transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * (4 * 1024 * 1024 + 1))))
        with self.assertRaises(ProviderError):
            client.store()
