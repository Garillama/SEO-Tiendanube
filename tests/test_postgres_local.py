from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from scripts import postgres_local


class PostgreSQLLocalConfigurationTests(unittest.TestCase):
    def test_keeps_a_foreign_database_configuration_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "var/postgres"
            state.mkdir(parents=True)
            original = "DB_ENGINE=postgresql\nPOSTGRES_DB=another_application\n"
            env = root / ".env"
            env.write_text(original)
            with patch.object(postgres_local, "ROOT", root), patch.object(postgres_local, "STATE", state):
                with self.assertRaises(SystemExit):
                    postgres_local.configure_environment({"port": 5433, "app_password": "test-only"})
            self.assertEqual(env.read_text(), original)
            self.assertFalse((state / "env.before-postgres").exists())

    def test_preserves_unrelated_settings_and_keeps_a_private_recovery_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "var/postgres"
            state.mkdir(parents=True)
            original = "DJANGO_SECRET_KEY=test-only-existing-key\nDB_ENGINE=sqlite\nCUSTOM_SETTING=keep\n"
            env = root / ".env"
            env.write_text(original)
            config = {"port": 5433, "app_password": "test-only-database-password"}
            with patch.object(postgres_local, "ROOT", root), patch.object(postgres_local, "STATE", state):
                postgres_local.configure_environment(config)
                first = env.read_text()
                postgres_local.configure_environment(config)
            values = dict(line.split("=", 1) for line in env.read_text().splitlines())
            self.assertEqual(values["DJANGO_SECRET_KEY"], "test-only-existing-key")
            self.assertEqual(values["CUSTOM_SETTING"], "keep")
            self.assertEqual(values["DB_ENGINE"], "postgresql")
            self.assertEqual(values["POSTGRES_DB"], postgres_local.DATABASE)
            self.assertEqual(first, env.read_text())
            backup = state / "env.before-postgres"
            self.assertEqual(backup.read_text(), original)
            self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(env.stat().st_mode), 0o600)
