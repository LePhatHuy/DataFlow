"""Production configuration validation tests; run with python -m unittest."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SOURCE_CONFIG = Path(__file__).resolve().parents[1] / "app" / "config.py"


class ProductionConfigTests(unittest.TestCase):
    def run_config(self, overrides: dict[str, str]) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory(prefix="dataflow_config_test_") as temporary:
            root = Path(temporary)
            app_dir = root / "app"
            app_dir.mkdir()
            (app_dir / "__init__.py").write_text("", encoding="utf-8")
            shutil.copy2(SOURCE_CONFIG, app_dir / "config.py")

            env = os.environ.copy()
            for key in (
                "DATAFLOW_ENV",
                "DATAFLOW_SECRET_KEY",
                "DATAFLOW_COOKIE_SECURE",
                "DATAFLOW_ALLOWED_HOSTS",
                "DATAFLOW_TRUSTED_PROXY_IPS",
                "DATAFLOW_UPLOAD_DIR",
                "DATAFLOW_EXPORT_DIR",
                "DATAFLOW_DATABASE_PATH",
            ):
                env.pop(key, None)
            env.update(overrides)
            env["PYTHONPATH"] = str(root)
            return subprocess.run(
                [sys.executable, "-c", "from app.config import APP_ENV; print(APP_ENV)"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

    def valid_production(self) -> dict[str, str]:
        return {
            "DATAFLOW_ENV": "production",
            "DATAFLOW_SECRET_KEY": "x" * 64,
            "DATAFLOW_COOKIE_SECURE": "true",
            "DATAFLOW_ALLOWED_HOSTS": "dataflow.example.com,www.dataflow.example.com",
            "DATAFLOW_TRUSTED_PROXY_IPS": "127.0.0.1",
        }

    def test_development_default_is_allowed(self) -> None:
        result = self.run_config({})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("development", result.stdout)

    def test_test_environment_is_allowed_for_integration_suite(self) -> None:
        result = self.run_config({
            "DATAFLOW_ENV": "test",
            "DATAFLOW_SECRET_KEY": "integration-test-secret-key-not-for-production-2026",
            "DATAFLOW_COOKIE_SECURE": "false",
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("test", result.stdout)

    def test_unknown_environment_is_rejected(self) -> None:
        result = self.run_config({"DATAFLOW_ENV": "prodution"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_ENV", result.stderr)

    def test_production_requires_secret(self) -> None:
        values = self.valid_production()
        values.pop("DATAFLOW_SECRET_KEY")
        result = self.run_config(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_SECRET_KEY", result.stderr)

    def test_production_requires_secure_cookie(self) -> None:
        values = self.valid_production()
        values["DATAFLOW_COOKIE_SECURE"] = "false"
        result = self.run_config(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_COOKIE_SECURE", result.stderr)

    def test_production_requires_allowed_hosts(self) -> None:
        values = self.valid_production()
        values.pop("DATAFLOW_ALLOWED_HOSTS")
        result = self.run_config(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_ALLOWED_HOSTS", result.stderr)

    def test_production_rejects_wildcard_host(self) -> None:
        values = self.valid_production()
        values["DATAFLOW_ALLOWED_HOSTS"] = "*"
        result = self.run_config(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_ALLOWED_HOSTS", result.stderr)

    def test_production_rejects_untrusted_proxy_wildcard(self) -> None:
        values = self.valid_production()
        values["DATAFLOW_TRUSTED_PROXY_IPS"] = "*"
        result = self.run_config(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATAFLOW_TRUSTED_PROXY_IPS", result.stderr)

    def test_valid_production_config_is_accepted(self) -> None:
        result = self.run_config(self.valid_production())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("production", result.stdout)


if __name__ == "__main__":
    unittest.main()
