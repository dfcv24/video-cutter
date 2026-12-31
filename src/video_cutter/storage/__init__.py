"""Storage backends for persisting split video segments."""

from __future__ import annotations

from video_cutter.config import Settings
from video_cutter.storage.base import StorageBackend, StoredObject
from video_cutter.storage.local import LocalStorage
from video_cutter.storage.oss import AliyunOSSStorage, OSSConfig


def create_storage_backend(settings: Settings) -> StorageBackend:
    """Instantiate the configured storage backend from Settings."""
    backend = settings.storage_backend.lower()
    if backend == "local":
        return LocalStorage(
            output_dir=settings.local_output_dir,
            base_url=settings.local_base_url,
        )
    if backend == "oss":
        oss_config = OSSConfig(
            region=settings.oss_region or "",
            bucket_name=settings.oss_bucket_name or "",
            endpoint=settings.oss_endpoint,
            directory=settings.oss_directory,
            url_expire_hours=settings.oss_url_expire_hours,
        )
        return AliyunOSSStorage(oss_config)

    raise ValueError(
        f"Unsupported STORAGE_BACKEND: '{settings.storage_backend}'. Use 'local' or 'oss'."
    )


__all__ = [
    "AliyunOSSStorage",
    "LocalStorage",
    "OSSConfig",
    "StorageBackend",
    "StoredObject",
    "create_storage_backend",
]
