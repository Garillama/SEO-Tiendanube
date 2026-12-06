import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


class LocalPreparationTests(unittest.TestCase):
    def prepare_copy(self, root):
        scripts = root / "scripts"
        scripts.mkdir()
        script = scripts / "setup_local.py"
        shutil.copyfile(ROOT / "scripts" / "setup_local.py", script)
        return script

    def run_preparation(self, script):
        return subprocess.run(
            [sys.executable, str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )

    def test_generates_a_private_configuration_without_printing_its_key(self):
        with tempfile.TemporaryDirectory(prefix="seo base ") as directory:
            root = Path(directory)
            result = self.run_preparation(self.prepare_copy(root))
            config = root / ".env"
            values = dict(line.split("=", 1) for line in config.read_text().splitlines())
            self.assertGreaterEqual(len(values["DJANGO_SECRET_KEY"]), 50)
            self.assertNotIn(values["DJANGO_SECRET_KEY"], result.stdout + result.stderr)
            self.assertNotEqual(values["TIENDANUBE_ENCRYPTION_KEY"], values["GOOGLE_SEARCH_ENCRYPTION_KEY"])
            self.assertEqual(len({values[name] for name in ("TIENDANUBE_ENCRYPTION_KEY", "GOOGLE_SEARCH_ENCRYPTION_KEY", "GOOGLE_ANALYTICS_ENCRYPTION_KEY")}),3)
            for name in ("TIENDANUBE_ENCRYPTION_KEY", "GOOGLE_SEARCH_ENCRYPTION_KEY", "GOOGLE_ANALYTICS_ENCRYPTION_KEY"):
                self.assertNotIn(values[name], result.stdout + result.stderr)
            self.assertEqual(values["DB_ENGINE"], "sqlite")
            self.assertTrue((root / "var").is_dir())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE((root / "var").stat().st_mode), 0o700)

    def test_repeating_preparation_preserves_existing_configuration(self):
        with tempfile.TemporaryDirectory(prefix="seo base ") as directory:
            root = Path(directory)
            script = self.prepare_copy(root)
            self.run_preparation(script)
            config = root / ".env"
            original = config.read_bytes() + b"# Configuracion conservada\n"
            config.write_bytes(original)
            self.run_preparation(script)
            self.assertEqual(config.read_bytes(), original)
