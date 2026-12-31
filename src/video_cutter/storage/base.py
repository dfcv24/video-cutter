"""Storage backend abstraction for video segments."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StoredObject:
    """Metadata for a persisted segment file."""

    path: str
    url: str | None = None
    is_remote: bool = False


class StorageBackend(ABC):
    """Abstract base class for segment storage backends."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short identifier for this backend (e.g. 'local', 'oss')."""

    @abstractmethod
    def save(self, local_file_path: str, relative_key: str) -> StoredObject:
        """Persist a local file and return its stored location / URL."""
