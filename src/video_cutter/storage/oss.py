"""Optional Aliyun OSS storage backend."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import timedelta

from video_cutter.storage.base import StorageBackend, StoredObject

logger = logging.getLogger("video_cutter.storage.oss")


@dataclass(frozen=True)
class OSSConfig:
    """Aliyun OSS connection configuration."""

    region: str
    bucket_name: str
    endpoint: str | None = None
    directory: str = ""
    url_expire_hours: int = 168

    def __post_init__(self) -> None:
        if not self.region:
            raise ValueError("OSS_REGION is required when using Aliyun OSS storage.")
        if not self.bucket_name:
            raise ValueError("OSS_BUCKET_NAME is required when using Aliyun OSS storage.")


class AliyunOSSStorage(StorageBackend):
    """Uploads split video segments to Aliyun OSS and generates presigned URLs."""

    def __init__(self, config: OSSConfig) -> None:
        try:
            import alibabacloud_oss_v2 as oss
        except ImportError as exc:
            raise ImportError(
                "Aliyun OSS support requires the optional dependency 'alibabacloud-oss-v2'. "
                'Install it with: pip install "video-cutter[oss]" or uv sync --extra oss'
            ) from exc

        self._oss = oss
        self.config = config

        credentials_provider = oss.credentials.EnvironmentVariableCredentialsProvider()
        cfg = oss.config.load_default()
        cfg.credentials_provider = credentials_provider
        cfg.region = config.region
        if config.endpoint:
            cfg.endpoint = config.endpoint

        self.client = oss.Client(cfg)
        logger.info(
            "Initialized Aliyun OSS client (region=%s, bucket=%s)",
            config.region,
            config.bucket_name,
        )

    @property
    def name(self) -> str:
        return "oss"

    def _build_key(self, relative_key: str) -> str:
        clean_key = relative_key.lstrip("/")
        prefix = self.config.directory.strip("/")
        return f"{prefix}/{clean_key}" if prefix else clean_key

    def upload_file(self, local_file_path: str, oss_key: str) -> bool:
        if not os.path.exists(local_file_path):
            logger.error("Local file does not exist: %s", local_file_path)
            return False

        result = self.client.put_object_from_file(
            self._oss.PutObjectRequest(
                bucket=self.config.bucket_name,
                key=oss_key,
            ),
            local_file_path,
        )
        if result.status_code == 200:
            logger.info(
                "Uploaded %s -> oss://%s/%s", local_file_path, self.config.bucket_name, oss_key
            )
            return True

        logger.error("Failed to upload %s (status_code=%s)", oss_key, result.status_code)
        return False

    def get_presigned_url(self, oss_key: str, expire_hours: int | None = None) -> str:
        hours = expire_hours if expire_hours is not None else self.config.url_expire_hours
        pre_result = self.client.presign(
            self._oss.GetObjectRequest(
                bucket=self.config.bucket_name,
                key=oss_key,
            ),
            expires=timedelta(hours=hours),
        )
        return pre_result.url or ""

    def save(self, local_file_path: str, relative_key: str) -> StoredObject:
        oss_key = self._build_key(relative_key)
        if not self.upload_file(local_file_path, oss_key):
            raise RuntimeError(f"Failed to upload file to Aliyun OSS: {oss_key}")
        url = self.get_presigned_url(oss_key)
        return StoredObject(path=oss_key, url=url, is_remote=True)
