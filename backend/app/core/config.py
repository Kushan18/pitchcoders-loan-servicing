from __future__ import annotations

import math
import os
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Set, Type

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Load .env once without overriding explicit process environment variables.
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

DEFAULT_CORS_ORIGINS: List[str] = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]

PLACEHOLDER_SECRETS = {
    "replace-with-strong-random-development-secret",
    "change-me",
    "changeme",
    "secret",
    "dev-secret",
    "test-secret",
    "password",
}

MIN_PRODUCTION_SECRET_LENGTH = 32
MIN_PRODUCTION_SECRET_UNIQUE_CHARS = 12
MIN_PRODUCTION_SECRET_ENTROPY_BITS = 3.2


def _shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((cnt / length) * math.log2(cnt / length) for cnt in counts.values())


def validate_production_secret(secret: str, *, exc_type: Type[Exception] = ValueError) -> str:
    """Validate AUTH_SECRET_KEY strength in production without ever leaking the secret value."""
    cleaned = (secret or "").strip()
    if not cleaned:
        raise exc_type("AUTH_SECRET_KEY must be configured in production")
    if cleaned.lower() in PLACEHOLDER_SECRETS:
        raise exc_type("AUTH_SECRET_KEY must not use a placeholder value in production")
    if len(cleaned) < MIN_PRODUCTION_SECRET_LENGTH:
        raise exc_type(
            f"AUTH_SECRET_KEY must be at least {MIN_PRODUCTION_SECRET_LENGTH} characters in production"
        )
    if len(set(cleaned)) < MIN_PRODUCTION_SECRET_UNIQUE_CHARS:
        raise exc_type(
            "AUTH_SECRET_KEY has insufficient character diversity for production"
        )
    if _shannon_entropy(cleaned) < MIN_PRODUCTION_SECRET_ENTROPY_BITS:
        raise exc_type(
            "AUTH_SECRET_KEY has insufficient entropy for production"
        )
    return cleaned


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: str | None, default: int, minimum: int = 1) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, value)


def get_app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower() or "development"


def get_cors_origins() -> List[str]:
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def get_trusted_proxy_ips() -> Set[str]:
    raw = os.getenv("TRUSTED_PROXY_IPS", "").strip()
    if not raw:
        return set()
    return {item.strip() for item in raw.split(",") if item.strip()}


def get_workflow_db_path() -> Path:
    configured = os.getenv("WORKFLOW_DB_PATH", "").strip()
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    return (PROJECT_ROOT / "backend" / "data" / "workflow" / "loan_servicing.db").resolve()


def get_document_storage_dir() -> Path:
    configured = os.getenv("DOCUMENT_STORAGE_DIR", "").strip()
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    return (PROJECT_ROOT / "backend" / "data" / "uploads").resolve()


def get_settings() -> Dict[str, Any]:
    """Load and validate current runtime settings from environment variables."""
    app_env = get_app_env()
    base_url = os.getenv("FREEllmAPI_BASE_URL", os.getenv("FREELLMAPI_BASE_URL", "http://127.0.0.1:31415")).strip()
    model = os.getenv("FREEllmAPI_MODEL", os.getenv("FREELLMAPI_MODEL", "claude-sonnet-4")).strip()
    api_key = os.getenv("FREEllmAPI_API_KEY", os.getenv("FREELLMAPI_API_KEY", "")).strip()
    chroma_db_path = os.getenv("CHROMA_DB_PATH", "./chroma_db").strip() or "./chroma_db"
    database_url = os.getenv("DATABASE_URL", "").strip()
    auth_secret_key = os.getenv("AUTH_SECRET_KEY", "").strip()

    if not base_url.startswith(("http://", "https://")):
        raise ValueError("FREEllmAPI_BASE_URL must be a valid HTTP(S) URL")

    if app_env == "production":
        validate_production_secret(auth_secret_key, exc_type=ValueError)

    return {
        "app_env": app_env,
        "auth_secret_key": auth_secret_key,
        "auth_access_token_ttl_seconds": _parse_int(os.getenv("AUTH_ACCESS_TOKEN_TTL_SECONDS"), 3600, minimum=60),
        "auth_refresh_token_ttl_seconds": _parse_int(os.getenv("AUTH_REFRESH_TOKEN_TTL_SECONDS"), 604800, minimum=300),
        "login_rate_limit_max_attempts": _parse_int(os.getenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS"), 10, minimum=1),
        "login_rate_limit_ip_max_attempts": _parse_int(os.getenv("LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS"), 30, minimum=1),
        "login_rate_limit_window_seconds": _parse_int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS"), 300, minimum=30),
        "api_rate_limit_per_minute": _parse_int(os.getenv("API_RATE_LIMIT_PER_MINUTE"), 300, minimum=10),
        "trusted_proxy_ips": sorted(get_trusted_proxy_ips()),
        "freellmapi_base_url": base_url,
        "freellmapi_model": model,
        "freellmapi_api_key": api_key,
        "enable_llm_summary": _parse_bool(os.getenv("ENABLE_LLM_SUMMARY"), default=False),
        "chroma_db_path": chroma_db_path,
        "workflow_db_path": str(get_workflow_db_path()),
        "database_url": database_url,
        "document_storage_provider": os.getenv("DOCUMENT_STORAGE_PROVIDER", "local").strip().lower() or "local",
        "document_storage_dir": str(get_document_storage_dir()),
        "max_upload_size_bytes": _parse_int(os.getenv("MAX_UPLOAD_SIZE_BYTES"), 10 * 1024 * 1024, minimum=1024),
        "cors_origins": get_cors_origins(),
        "docs_enabled": _parse_bool(os.getenv("DOCS_ENABLED"), default=(app_env != "production")),
        "log_level": os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
    }


def FREEllmAPI_BASE_URL() -> str:
    return get_settings()["freellmapi_base_url"]


def FREEllmAPI_MODEL() -> str:
    return get_settings()["freellmapi_model"]


def FREEllmAPI_CHROMA_DB_PATH() -> str:
    return get_settings()["chroma_db_path"]
