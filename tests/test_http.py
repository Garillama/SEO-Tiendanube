from django.test import SimpleTestCase, override_settings


@override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"])
class ApplicationBoundaryTests(SimpleTestCase):
    def test_liveness_does_not_require_database_access(self):
        # SimpleTestCase rejects database access: health must remain liveness only.
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_admin_requires_authentication(self):
        response = self.client.get("/admin/")
        self.assertRedirects(
            response,
            "/admin/login/?next=/admin/",
            fetch_redirect_response=False,
        )

    def test_requests_to_an_unconfigured_host_are_rejected(self):
        response = self.client.get("/", HTTP_HOST="untrusted.example")
        self.assertEqual(response.status_code, 400)
