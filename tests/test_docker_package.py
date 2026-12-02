"""Static consistency checks for the DataFlow Docker deployment package."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DockerPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        cls.compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        cls.caddy = (ROOT / "Caddyfile.production").read_text(encoding="utf-8")
        cls.local_env = (ROOT / ".env.docker.local.example").read_text(encoding="utf-8")
        cls.production_env = (ROOT / ".env.docker.production.example").read_text(encoding="utf-8")
        cls.dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")

    def test_python_image_matches_project_runtime(self):
        self.assertRegex(self.dockerfile, r"FROM\s+python:3\.14(?:\.\d+)?-slim")

    def test_container_runs_as_non_root(self):
        self.assertRegex(self.dockerfile, r"(?m)^USER\s+10001:10001\s*$")

    def test_non_root_home_directory_is_created(self):
        self.assertIn("--create-home --home-dir /home/dataflow", self.dockerfile)

    def test_application_data_is_persisted_outside_container_layer(self):
        self.assertIn("dataflow_data:/data", self.compose)
        self.assertIn("DATAFLOW_DATABASE_PATH: /data/excel_web.db", self.compose)
        self.assertIn("DATAFLOW_UPLOAD_DIR: /data/uploads", self.compose)
        self.assertIn("DATAFLOW_EXPORT_DIR: /data/exports", self.compose)

    def test_backend_is_only_published_on_loopback(self):
        self.assertIn('"127.0.0.1:8000:8000"', self.compose)

    def test_caddy_is_opt_in_production_profile(self):
        self.assertRegex(self.compose, r"caddy:\s+image:\s+caddy:")
        self.assertRegex(self.compose, r"profiles:\s+- production")
        self.assertIn('"80:80"', self.compose)
        self.assertIn('"443:443"', self.compose)

    def test_proxy_ip_is_consistent(self):
        proxy_ip = "172.31.250.10"
        self.assertIn(proxy_ip, self.dockerfile)
        self.assertIn(proxy_ip, self.compose)
        self.assertIn(f"DATAFLOW_TRUSTED_PROXY_IPS={proxy_ip}", self.local_env)
        self.assertIn(f"DATAFLOW_TRUSTED_PROXY_IPS={proxy_ip}", self.production_env)

    def test_local_and_production_cookie_modes_are_separate(self):
        self.assertIn("DATAFLOW_ENV=development", self.local_env)
        self.assertIn("DATAFLOW_COOKIE_SECURE=false", self.local_env)
        self.assertIn("DATAFLOW_ENV=production", self.production_env)
        self.assertIn("DATAFLOW_COOKIE_SECURE=true", self.production_env)

    def test_secret_and_database_files_are_excluded_from_build_context(self):
        self.assertIn(".env.*", self.dockerignore)
        self.assertIn("*.db", self.dockerignore)
        self.assertIn("dataflow_data", self.dockerignore)

    def test_migration_script_refuses_to_overwrite_existing_database(self):
        script = (ROOT / "docker_migrate_existing_data.bat").read_text(encoding="utf-8")
        self.assertIn("if [ -f /data/excel_web.db ]", script)
        self.assertIn("chown -R 10001:10001 /data", script)
        self.assertIn("/project/uploads", script)

    def test_caddy_proxy_targets_compose_service(self):
        self.assertRegex(self.caddy, r"(?m)^dataflow\.example\.com\s*\{")
        self.assertIn("reverse_proxy web:8000", self.caddy)


if __name__ == "__main__":
    unittest.main(verbosity=2)
