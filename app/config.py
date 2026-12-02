import os
import re
import secrets
import warnings
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

APP_ENV = os.getenv("DATAFLOW_ENV", "development").strip().lower()
if APP_ENV not in {"development", "test", "production"}:
    raise RuntimeError("DATAFLOW_ENV must be 'development', 'test', or 'production'.")


def _csv_env(name: str, default: str = "") -> list[str]:
    """Read a comma-separated environment value without empty entries."""
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _is_valid_host_pattern(value: str) -> bool:
    """Allow exact DNS/IP hosts and Starlette-style *.example.com patterns."""
    host = value[2:] if value.startswith("*.") else value
    if not host or "*" in host or "://" in host or "/" in host or "\\" in host:
        return False
    if len(host) > 253 or host.startswith(".") or host.endswith("."):
        return False
    labels = host.split(".")
    label_pattern = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
    return all(label_pattern.fullmatch(label) for label in labels)


ALLOWED_HOSTS = _csv_env("DATAFLOW_ALLOWED_HOSTS")
TRUSTED_PROXY_IPS = _csv_env("DATAFLOW_TRUSTED_PROXY_IPS", "127.0.0.1")

if APP_ENV == "production":
    if not ALLOWED_HOSTS:
        raise RuntimeError(
            "DATAFLOW_ALLOWED_HOSTS is required in production; list your public hostnames."
        )
    if any(not _is_valid_host_pattern(host) for host in ALLOWED_HOSTS):
        raise RuntimeError(
            "DATAFLOW_ALLOWED_HOSTS contains an invalid host. Use hostnames only, without scheme or path."
        )
    if "*" in ALLOWED_HOSTS:
        raise RuntimeError("Wildcard host '*' is not allowed in production.")
    if not TRUSTED_PROXY_IPS or "*" in TRUSTED_PROXY_IPS:
        raise RuntimeError(
            "DATAFLOW_TRUSTED_PROXY_IPS must list trusted proxy IPs; '*' is not allowed in production."
        )
SECRET_KEY = os.getenv("DATAFLOW_SECRET_KEY", "").strip()
if SECRET_KEY.upper().startswith("REPLACE_WITH_"):
    SECRET_KEY = ""
if not SECRET_KEY:
    if APP_ENV == "production":
        raise RuntimeError(
            "DATAFLOW_SECRET_KEY is required in production. Configure it in the environment."
        )
    SECRET_KEY = secrets.token_urlsafe(48)
    warnings.warn(
        "DATAFLOW_SECRET_KEY is not configured. A temporary key is being used; "
        "sessions will be invalidated when the application restarts. Set it in .env.",
        RuntimeWarning,
    )

if APP_ENV == "production" and len(SECRET_KEY) < 32:
    raise RuntimeError("DATAFLOW_SECRET_KEY must contain at least 32 characters in production.")

COOKIE_SECURE = os.getenv("DATAFLOW_COOKIE_SECURE", "false").strip().lower() in {
    "1", "true", "yes", "on"
}
if APP_ENV == "production" and not COOKIE_SECURE:
    raise RuntimeError("Set DATAFLOW_COOKIE_SECURE=true when serving DataFlow over HTTPS.")

SESSION_MAX_AGE_SECONDS = int(os.getenv("DATAFLOW_SESSION_MAX_AGE_SECONDS", "28800"))
if not 300 <= SESSION_MAX_AGE_SECONDS <= 604800:
    raise RuntimeError("DATAFLOW_SESSION_MAX_AGE_SECONDS must be between 300 and 604800.")

UPLOAD_DIR = Path(os.getenv("DATAFLOW_UPLOAD_DIR", str(BASE_DIR / "uploads"))).resolve()
EXPORT_DIR = Path(os.getenv("DATAFLOW_EXPORT_DIR", str(BASE_DIR / "exports"))).resolve()
DATABASE_PATH = Path(os.getenv("DATAFLOW_DATABASE_PATH", str(BASE_DIR / "excel_web.db"))).resolve()

MAX_UPLOAD_MB = int(os.getenv("DATAFLOW_MAX_UPLOAD_MB", "10"))
if not 1 <= MAX_UPLOAD_MB <= 50:
    raise RuntimeError("DATAFLOW_MAX_UPLOAD_MB must be between 1 and 50 MB.")
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
PREVIEW_ROWS = 100

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
