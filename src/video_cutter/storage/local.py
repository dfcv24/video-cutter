"""Local filesystem storage backend."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from video_cutter.storage.base import StorageBackend, StoredObject


class LocalStorage(StorageBackend):
    """Stores split video segments in a local output directory."""

    def __init__(self, output_dir: str = "./output", base_url: str | None = None) -> None:
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.base_url = base_url.rstrip("/") if base_url else None

    @property
    def name(self) -> str:
        return "local"

    def save(self, local_file_path: str, relative_key: str) -> StoredObject:
        # Prevent path traversal outside output_dir
        clean_key = relative_key.lstrip("/").replace("\\", "/")
        destination = (self.output_dir / clean_key).resolve()
        try:
            destination.relative_to(self.output_dir)
        except ValueError as exc:
            raise ValueError(
                f"Invalid relative key escaping output directory: {relative_key}"
            ) from exc

        destination.parent.mkdir(parents=True, exist_ok=True)

        src = Path(local_file_path).resolve()
        if src != destination:
            shutil.copy2(src, destination)

        url = f"{self.base_url}/{clean_key}" if self.base_url else None
        return StoredObject(
            path=os.fspath(destination),
            url=url,
            is_remote=False,
        )
