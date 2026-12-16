"""Private object-storage abstraction for uploaded financial import files."""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol

from app.core.config import Settings, get_settings
from app.models.financial_enums import StorageProvider

logger = logging.getLogger("app.storage")

_CHUNK_SIZE = 64 * 1024


class StorageError(RuntimeError):
    """Base error raised when private file storage fails."""


class StorageConfigurationError(StorageError):
    """Raised when the configured storage provider is invalid or incomplete."""


def validate_storage_key(storage_key: str) -> str:
    """Validate and normalize a relative POSIX storage key (no traversal)."""
    if not storage_key or "\x00" in storage_key or "\\" in storage_key:
        raise StorageError("Invalid storage key.")
    stripped = storage_key.strip("/")
    if not stripped or storage_key.startswith("/"):
        raise StorageError("Storage key must be a non-empty relative path.")
    posix = PurePosixPath(stripped)
    if any(part in ("", ".", "..") for part in posix.parts):
        raise StorageError("Storage key contains invalid path traversal segments.")
    return posix.as_posix()


class FileStorageBackend(Protocol):
    """Contract implemented by private import-file storage backends."""

    @property
    def provider(self) -> StorageProvider: ...

    def put_file(
        self,
        storage_key: str,
        stream: BinaryIO,
        *,
        content_type: str,
        expected_size: int,
    ) -> None: ...

    def delete_file(self, storage_key: str) -> None: ...

    def exists(self, storage_key: str) -> bool: ...

    def open_file(self, storage_key: str) -> BinaryIO: ...


class LocalFileStorage:
    """Private local-filesystem storage using atomic temp-file writes."""

    provider = StorageProvider.LOCAL

    def __init__(self, root_dir: str | Path) -> None:
        raw = str(root_dir).strip()
        if not raw:
            raise StorageConfigurationError("LOCAL_STORAGE_ROOT must not be empty.")
        self._root = Path(raw).resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _resolve_safe_path(self, storage_key: str) -> Path:
        normalized = validate_storage_key(storage_key)
        target = (self._root / normalized).resolve()
        if not target.is_relative_to(self._root) or target == self._root:
            raise StorageError("Resolved storage path escapes storage root.")
        return target

    def put_file(
        self,
        storage_key: str,
        stream: BinaryIO,
        *,
        content_type: str,
        expected_size: int,
    ) -> None:
        _ = content_type
        if expected_size <= 0:
            raise StorageError("Expected file size must be positive.")

        target = self._resolve_safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        stream.seek(0)

        tmp_path: Path | None = None
        written = 0
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=target.parent,
                prefix=".upload-",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                while True:
                    chunk = stream.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    tmp_file.write(chunk)
                    written += len(chunk)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())

            if written != expected_size:
                raise StorageError(
                    f"Written byte count ({written}) did not match expected size ({expected_size})."
                )
            os.replace(tmp_path, target)
            tmp_path = None
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    logger.warning("Failed to remove temporary upload file", exc_info=True)

    def delete_file(self, storage_key: str) -> None:
        target = self._resolve_safe_path(storage_key)
        try:
            target.unlink()
        except FileNotFoundError:
            return

    def exists(self, storage_key: str) -> bool:
        return self._resolve_safe_path(storage_key).is_file()

    def open_file(self, storage_key: str) -> BinaryIO:
        target = self._resolve_safe_path(storage_key)
        if not target.is_file():
            raise StorageError("Stored file not found.")
        return target.open("rb")


class GCSFileStorage:
    """Private Google Cloud Storage adapter (never falls back to local storage)."""

    provider = StorageProvider.GCS

    def __init__(
        self,
        bucket_name: str,
        *,
        key_prefix: str = "",
        client: object | None = None,
    ) -> None:
        cleaned_bucket = (bucket_name or "").strip()
        if not cleaned_bucket:
            raise StorageConfigurationError(
                "GCS_BUCKET_NAME must be configured when STORAGE_PROVIDER='gcs'."
            )
        cleaned_prefix = validate_storage_key(key_prefix) if key_prefix.strip("/") else ""
        self._bucket_name = cleaned_bucket
        self._key_prefix = cleaned_prefix

        if client is None:
            try:
                from google.cloud import storage as gcs_storage
            except ImportError as exc:
                raise StorageConfigurationError(
                    "google-cloud-storage package is required when STORAGE_PROVIDER='gcs'."
                ) from exc
            try:
                client = gcs_storage.Client()
            except Exception as exc:
                raise StorageConfigurationError(
                    "Failed to initialize Google Cloud Storage client."
                ) from exc

        self._client = client
        self._bucket = self._client.bucket(self._bucket_name)

    def _blob_name(self, storage_key: str) -> str:
        normalized = validate_storage_key(storage_key)
        return f"{self._key_prefix}/{normalized}" if self._key_prefix else normalized

    def put_file(
        self,
        storage_key: str,
        stream: BinaryIO,
        *,
        content_type: str,
        expected_size: int,
    ) -> None:
        if expected_size <= 0:
            raise StorageError("Expected file size must be positive.")
        blob = self._bucket.blob(self._blob_name(storage_key))
        stream.seek(0)
        try:
            blob.upload_from_file(
                stream,
                size=expected_size,
                content_type=content_type,
                if_generation_match=0,
            )
        except Exception as exc:
            raise StorageError("Failed to upload file to Google Cloud Storage.") from exc

    def delete_file(self, storage_key: str) -> None:
        blob = self._bucket.blob(self._blob_name(storage_key))
        try:
            blob.delete()
        except Exception as exc:
            if exc.__class__.__name__ == "NotFound":
                return
            raise StorageError("Failed to delete object from Google Cloud Storage.") from exc

    def exists(self, storage_key: str) -> bool:
        blob = self._bucket.blob(self._blob_name(storage_key))
        return bool(blob.exists())

    def open_file(self, storage_key: str) -> BinaryIO:
        blob = self._bucket.blob(self._blob_name(storage_key))
        return blob.open("rb")


def get_file_storage(settings: Settings | None = None) -> FileStorageBackend:
    """Instantiate the configured private file storage backend without silent fallback."""
    cfg = settings or get_settings()
    if cfg.STORAGE_PROVIDER == "local":
        return LocalFileStorage(cfg.LOCAL_STORAGE_ROOT)
    if cfg.STORAGE_PROVIDER == "gcs":
        if not cfg.GCS_BUCKET_NAME:
            raise StorageConfigurationError(
                "GCS_BUCKET_NAME is required when STORAGE_PROVIDER='gcs'."
            )
        return GCSFileStorage(cfg.GCS_BUCKET_NAME, key_prefix=cfg.GCS_KEY_PREFIX)
    raise StorageConfigurationError(f"Unsupported STORAGE_PROVIDER: {cfg.STORAGE_PROVIDER}")
