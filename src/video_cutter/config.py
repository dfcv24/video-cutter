"""Centralized environment configuration for video-cutter."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    return int(value.strip())


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_mode: str = "dev"
    log_level: str = "INFO"
    log_dir: str | None = None

    storage_backend: str = "local"
    local_output_dir: str = "./output"
    local_base_url: str | None = None
    temp_dir: str | None = None

    video_cut_concurrency: int = 2
    max_ffmpeg_processes: int = 8
    download_timeout: int = 300
    max_download_size_mb: int = 2048

    api_key: str | None = None
    allow_local_paths: bool = False
    allow_private_network: bool = False

    oss_region: str | None = None
    oss_bucket_name: str | None = None
    oss_endpoint: str | None = None
    oss_directory: str = ""
    oss_cut_directory: str = "cut_videos"
    oss_url_expire_hours: int = 168

    @classmethod
    def from_env(cls, *, load_env_file: bool = True) -> Settings:
        """Build Settings from the current process environment."""
        if load_env_file:
            load_dotenv()

        app_mode = os.getenv("APP_MODE", "dev").strip().lower() or "dev"
        default_log_level = "DEBUG" if app_mode == "dev" else "INFO"

        return cls(
            app_mode=app_mode,
            log_level=os.getenv("LOG_LEVEL", default_log_level).strip().upper(),
            log_dir=os.getenv("LOG_DIR") or None,
            storage_backend=os.getenv("STORAGE_BACKEND", "local").strip().lower() or "local",
            local_output_dir=os.getenv("LOCAL_OUTPUT_DIR", "./output").strip() or "./output",
            local_base_url=os.getenv("LOCAL_BASE_URL") or None,
            temp_dir=os.getenv("TEMP_DIR") or None,
            video_cut_concurrency=max(1, _parse_int(os.getenv("VIDEO_CUT_CONCURRENCY"), 2)),
            max_ffmpeg_processes=max(1, _parse_int(os.getenv("MAX_FFMPEG_PROCESSES"), 8)),
            download_timeout=max(5, _parse_int(os.getenv("DOWNLOAD_TIMEOUT"), 300)),
            max_download_size_mb=max(1, _parse_int(os.getenv("MAX_DOWNLOAD_SIZE_MB"), 2048)),
            api_key=os.getenv("API_KEY") or None,
            allow_local_paths=_parse_bool(os.getenv("ALLOW_LOCAL_PATHS"), default=False),
            allow_private_network=_parse_bool(os.getenv("ALLOW_PRIVATE_NETWORK"), default=False),
            oss_region=os.getenv("OSS_REGION") or None,
            oss_bucket_name=os.getenv("OSS_BUCKET_NAME") or None,
            oss_endpoint=os.getenv("OSS_ENDPOINT") or None,
            oss_directory=os.getenv("OSS_DIRECTORY", "").strip("/"),
            oss_cut_directory=os.getenv("OSS_CUT_DIRECTORY", "cut_videos").strip("/")
            or "cut_videos",
            oss_url_expire_hours=max(1, _parse_int(os.getenv("OSS_URL_EXPIRE_HOURS"), 168)),
        )
