from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Dict, Optional, Protocol, Tuple

from backend.app.core.config import get_document_storage_dir, get_settings

ALLOWED_EXTENSIONS: Dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

ALLOWED_MIME_TYPES = set(ALLOWED_EXTENSIONS.values())

_MAGIC_SIGNATURES: Dict[str, Tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
}

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails security or policy validation."""


class DocumentStorageProvider(Protocol):
    """Storage abstraction enabling future Azure Blob / S3 / GCS providers."""

    provider_name: str

    def save(self, *, customer_id: str, stored_filename: str, content: bytes) -> str: ...

    def read(self, storage_key: str) -> bytes: ...

    def exists(self, storage_key: str) -> bool: ...


def sanitize_original_filename(filename: str) -> str:
    """Strip directory traversal components and unsafe characters from user-supplied filename."""
    if not isinstance(filename, str) or not filename.strip():
        raise DocumentValidationError("Filename is required")
    base = Path(filename.replace("\\", "/")).name.strip()
    if not base or base in {".", ".."}:
        raise DocumentValidationError("Invalid filename")
    cleaned = _SAFE_NAME_RE.sub("_", base)
    if len(cleaned) > 128:
        stem = Path(cleaned).stem[:110]
        suffix = Path(cleaned).suffix[:16]
        cleaned = f"{stem}{suffix}"
    return cleaned


def validate_document_upload(
    *,
    filename: str,
    content_type: Optional[str],
    content: bytes,
    max_size_bytes: Optional[int] = None,
) -> Tuple[str, str, str, str]:
    """Validate extension, MIME type, magic bytes, and size limit.

    Returns (sanitized_original_filename, extension, canonical_content_type, sha256_hex).
    """
    settings = get_settings()
    size_limit = max_size_bytes or settings["max_upload_size_bytes"]

    safe_name = sanitize_original_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '{ext or 'none'}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    canonical_mime = ALLOWED_EXTENSIONS[ext]
    if content_type:
        norm_mime = content_type.split(";")[0].strip().lower()
        if norm_mime and norm_mime != "application/octet-stream" and norm_mime != canonical_mime:
            # Allow image/jpg alias mapped to image/jpeg
            if not (canonical_mime == "image/jpeg" and norm_mime == "image/jpg"):
                raise DocumentValidationError(
                    f"Content-Type '{norm_mime}' does not match file extension '{ext}'"
                )

    if not isinstance(content, (bytes, bytearray)) or len(content) == 0:
        raise DocumentValidationError("Uploaded file is empty")
    if len(content) > size_limit:
        raise DocumentValidationError(
            f"File exceeds maximum allowed size of {size_limit // (1024 * 1024)} MB"
        )

    signatures = _MAGIC_SIGNATURES[canonical_mime]
    if not any(bytes(content[:16]).startswith(sig) for sig in signatures):
        raise DocumentValidationError(
            f"File content signature does not match declared type '{canonical_mime}'"
        )

    sha256_hex = hashlib.sha256(content).hexdigest()
    return safe_name, ext, canonical_mime, sha256_hex


def generate_stored_filename(extension: str) -> str:
    return f"{uuid.uuid4().hex}{extension.lower()}"


class LocalDiskDocumentStorage:
    """Secure local disk implementation with strict path traversal prevention."""

    provider_name = "local"

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = (Path(base_dir) if base_dir else get_document_storage_dir()).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, storage_key: str) -> Path:
        target = (self.base_dir / storage_key).resolve()
        try:
            target.relative_to(self.base_dir)
        except ValueError as exc:
            raise DocumentValidationError("Invalid storage path detected") from exc
        return target

    def save(self, *, customer_id: str, stored_filename: str, content: bytes) -> str:
        safe_cust = re.sub(r"[^A-Za-z0-9_-]+", "_", customer_id.strip()) or "unknown"
        storage_key = f"{safe_cust}/{stored_filename}"
        dest = self._safe_resolve(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return storage_key

    def read(self, storage_key: str) -> bytes:
        target = self._safe_resolve(storage_key)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Stored document object not found: {storage_key}")
        return target.read_bytes()

    def exists(self, storage_key: str) -> bool:
        try:
            target = self._safe_resolve(storage_key)
            return target.exists() and target.is_file()
        except DocumentValidationError:
            return False


def get_document_storage() -> DocumentStorageProvider:
    """Factory returning configured document storage provider (local disk by default)."""
    settings = get_settings()
    provider = settings["document_storage_provider"]
    if provider == "local":
        return LocalDiskDocumentStorage()
    raise RuntimeError(
        f"Document storage provider '{provider}' requires external cloud adapter configuration."
    )
