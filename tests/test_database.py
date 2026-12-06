import unittest

from django.conf import settings
from django.db import connection
from django.test import TestCase


@unittest.skipUnless(settings.DB_ENGINE == "postgresql", "Requiere el perfil PostgreSQL")
class PostgreSQLProfileTests(TestCase):
    def test_uses_a_separate_database_and_an_unprivileged_role(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0]
            cursor.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
                "FROM pg_roles WHERE rolname = current_user"
            )
            privileges = cursor.fetchone()
        self.assertEqual(connection.vendor, "postgresql")
        self.assertEqual(database, settings.DATABASES["default"]["TEST"]["NAME"])
        self.assertFalse(any(privileges))

    def test_preserves_localized_seo_text_through_the_database_adapter(self):
        text = "Recuperación, frío y calor · México & España 🌎"
        with connection.cursor() as cursor:
            cursor.execute("SELECT %s::text, current_setting('server_encoding')", [text])
            value, encoding = cursor.fetchone()
        self.assertEqual(value, text)
        self.assertEqual(encoding, "UTF8")
