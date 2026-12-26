from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET_PATTERN = re.compile(
    r"(Bearer\s+[A-Za-z0-9\-._~+/]+=*|AUTH_SECRET_KEY=[^\s,;]+|password['\"]?\s*[:=]\s*['\"]?[^'\"\s,;]+)",
    re.IGNORECASE,
)


def _redact(value: str) -> str:
    return _SECRET_PATTERN.sub("[REDACTED]", value)


class StructuredJsonFormatter(logging.Formatter):
    """Emit structured JSON log records with correlation request_id and secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_var.get("-"),
            "message": _redact(record.getMessage()),
        }
        for key in ("method", "path", "status_code", "duration_ms", "actor_id", "actor_role", "event"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = _redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> logging.Logger:
    root = logging.getLogger("loan_servicing")
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
        root.propagate = False
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root.setLevel(numeric_level)
    return root


def get_logger(name: str = "loan_servicing") -> logging.Logger:
    configure_logging()
    return logging.getLogger(name if name.startswith("loan_servicing") else f"loan_servicing.{name}")
