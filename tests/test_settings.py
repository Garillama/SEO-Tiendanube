import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ConfigurationSafetyTests(unittest.TestCase):
    def load_settings(self, overrides):
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("DJANGO_", "POSTGRES_", "DB_ENGINE"))
        }
        environment.update(overrides)
        return subprocess.run(
            [sys.executable, "-c", "import config.settings"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_missing_secret_stops_startup(self):
        result = self.load_settings({})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", result.stderr)

    def test_unknown_backend_does_not_silently_use_sqlite(self):
        result = self.load_settings({
            "DJANGO_SECRET_KEY": "test-only-key-" * 8,
            "DB_ENGINE": "unknown",
        })
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DB_ENGINE debe ser", result.stderr)

    def test_postgresql_without_project_credentials_stops_startup(self):
        result = self.load_settings({
            "DJANGO_SECRET_KEY": "test-only-key-" * 8,
            "DB_ENGINE": "postgresql",
        })
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("POSTGRES_DB y POSTGRES_USER", result.stderr)

    def test_postgresql_rejects_using_application_database_for_tests(self):
        result = self.load_settings({
            "DJANGO_SECRET_KEY": "test-only-key-" * 8,
            "DB_ENGINE": "postgresql",
            "POSTGRES_DB": "seo_tiendanube",
            "POSTGRES_USER": "seo_tiendanube_app",
            "POSTGRES_TEST_DB": "seo_tiendanube",
        })
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("distinta de la base de aplicación", result.stderr)
