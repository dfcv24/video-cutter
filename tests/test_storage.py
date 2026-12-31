"""Tests for storage backends and factory."""

from __future__ import annotations

from pathlib import Path

import pytest

from video_cutter.config import Settings
from video_cutter.storage import LocalStorage, OSSConfig, create_storage_backend


def test_local_storage_save_and_path_traversal(tmp_path: Path) -> None:
    src_file = tmp_path / "clip.mp4"
    src_file.write_bytes(b"fake-mp4-data")

    storage = LocalStorage(output_dir=str(tmp_path / "out"), base_url="http://files.local/")
    stored = storage.save(str(src_file), "task1/segment_000.mp4")

    assert Path(stored.path).exists()
    assert Path(stored.path).read_bytes() == b"fake-mp4-data"
    assert stored.url == "http://files.local/task1/segment_000.mp4"
    assert stored.is_remote is False

    with pytest.raises(ValueError, match="Invalid relative key"):
        storage.save(str(src_file), "../../etc/passwd")


def test_oss_config_requires_explicit_bucket_and_region() -> None:
    with pytest.raises(ValueError, match="OSS_REGION"):
        OSSConfig(region="", bucket_name="my-bucket")

    with pytest.raises(ValueError, match="OSS_BUCKET_NAME"):
        OSSConfig(region="cn-hangzhou", bucket_name="")


def test_create_storage_backend(tmp_path: Path) -> None:
    settings = Settings(storage_backend="local", local_output_dir=str(tmp_path / "out"))
    backend = create_storage_backend(settings)
    assert isinstance(backend, LocalStorage)

    with pytest.raises(ValueError, match="Unsupported STORAGE_BACKEND"):
        create_storage_backend(Settings(storage_backend="unknown"))
