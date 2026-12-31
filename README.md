# video-cutter

[![CI](https://github.com/dfcv24/video-cutter/actions/workflows/ci.yml/badge.svg)](https://github.com/dfcv24/video-cutter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](https://www.python.org/)

**English** | [简体中文](README_CN.md)

A lightweight, ready-to-use **scene-based video splitting tool and microservice** powered by OpenCV two-stage shot boundary detection (MSE + HSV Hellinger distance) and FFmpeg streaming encoding. Available as a **CLI**, a **Python SDK**, and a **FastAPI synchronous / webhook-async HTTP microservice**.

---

## Features

- **Two-Stage Adaptive Scene Detection**: Computes global frame-to-frame `float32` grayscale MSE statistics to derive adaptive thresholds, then confirms scene cuts via HSV color histogram Hellinger distance to suppress camera jitter and minor motion.
- **Audio & Exact FPS Preservation**: Streams frames into FFmpeg (`libx264`) using the source video's floating-point frame rate and muxes frame-aligned AAC audio tracks to prevent audio/video drift on long videos.
- **Flexible Segment Length Control**: Supports `min_segment_frames` to merge overly short fragments and `max_segment_frames` to evenly subdivide long continuous shots without discarding frames, plus a high-cut-rate fallback safeguard.
- **Pluggable Storage Backends**: Works out of the box with zero cloud dependencies (`LocalStorage`). Aliyun OSS is provided as an optional extra (`video-cutter[oss]`), and custom backends (AWS S3, MinIO, Cloudflare R2, etc.) can be added by subclassing `StorageBackend`.
- **Production-Ready HTTP Microservice**: Supports synchronous and async webhook endpoints with concurrency semaphores, SSRF & local-path protection, optional API key authentication, graceful shutdown, and per-task `task_id` log propagation.

---

## Processing Pipeline

```mermaid
flowchart LR
    A["Input Video<br/>Local File / HTTP(S) URL"] --> B["Single Streaming Download<br/>(Direct Read for Local Files)"]
    B --> C["Pass 1: Frame-by-Frame<br/>float32 MSE Statistics"]
    C --> D["Pass 2: Adaptive Threshold<br/>+ HSV Hellinger Confirmation"]
    D --> E["Segment Post-Processing<br/>Min-Frame Merge / Max-Frame Split / Rate Guard"]
    E --> F["Pass 3: Batched FFmpeg Encode<br/>+ Audio Track Muxing"]
    F --> G["StorageBackend Output<br/>LocalStorage / AliyunOSSStorage"]
```

---

## Requirements

- **Python**: `>= 3.10`
- **FFmpeg**: `ffmpeg` installed and available in `PATH` (with `libx264` and `aac` encoders)

```bash
# macOS
brew install ffmpeg

# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y ffmpeg
```

---

## Installation

We recommend [uv](https://docs.astral.sh/uv/), though standard `pip` is fully supported.

```bash
# Clone the repository
git clone https://github.com/dfcv24/video-cutter.git
cd video-cutter

# Install core dependencies (local storage works out of the box)
uv sync

# Optional: include Aliyun OSS storage support
uv sync --extra oss

# Development & test dependencies (pytest, ruff)
uv sync --group dev
```

Or install with `pip`:

```bash
pip install .
# With optional Aliyun OSS support
pip install ".[oss]"
```

---

## Quick Start

### 1. CLI

```bash
# Split a local video into ./clips
uv run video-cutter cut path/to/input.mp4 -o ./clips

# Customize segment bounds and output structured JSON
uv run video-cutter cut path/to/input.mp4 \
  -o ./clips \
  --min-frames 15 \
  --max-frames 900 \
  --color-threshold 0.4 \
  --json

# Start the HTTP microservice
uv run video-cutter serve --host 0.0.0.0 --port 8501 --workers 1
```

### 2. Python SDK

```python
from video_cutter import cut_video

result = cut_video(
    "path/to/input.mp4",
    min_segment_frames=12,
    max_segment_frames=900,
    output_dir="./clips",
)

print(f"Generated {result['segment_count']} segment(s)")
for seg in result["segments"]:
    print(seg["index"], seg["start_frame"], seg["end_frame"], seg["local_path"])
```

### 3. HTTP Microservice

Copy the environment template and adjust as needed:

```bash
cp .env.example .env
```

Start the server:

```bash
# Via CLI
uv run video-cutter serve --host 0.0.0.0 --port 8501

# Or via the helper script (supports prod / dev)
./start.sh prod
```

Example requests:

```bash
# Health check
curl http://127.0.0.1:8501/health

# Synchronous split (waits until finished and returns segments directly)
curl -X POST http://127.0.0.1:8501/api/cut-sync \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "job-001",
    "video_url": "https://example.com/demo.mp4",
    "min_segment_frames": 12,
    "max_segment_frames": 900
  }'

# Asynchronous split (returns immediately and POSTs results to callback_url)
curl -X POST http://127.0.0.1:8501/api/cut \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "job-002",
    "video_url": "https://example.com/demo.mp4",
    "callback_url": "https://your-service.example.com/webhook/video-cut"
  }'
```

> **Compatibility & Auth**: `video_url` also accepts the legacy field alias `oss_url`. When `API_KEY` is configured, include `X-API-Key: <API_KEY>` or `Authorization: Bearer <API_KEY>` in request headers.

### 4. Docker

```bash
# Run with default local storage
docker compose up --build -d

# Build an image with optional Aliyun OSS support enabled
docker build --build-arg INSTALL_EXTRAS="--extra oss" -t video-cutter:oss .
```

---

## Configuration

All settings can be configured via environment variables or `.env` (see [`.env.example`](.env.example)):

| Variable | Default | Description |
| --- | --- | --- |
| `APP_MODE` | `dev` | Runtime mode (`dev` / `prod`) |
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG` / `INFO` / `WARNING` / `ERROR`) |
| `LOG_DIR` | *(empty)* | Optional directory for rotating log files; stderr-only when unset |
| `STORAGE_BACKEND` | `local` | Storage backend (`local` or `oss`) |
| `LOCAL_OUTPUT_DIR` | `./output` | Root output directory for `LocalStorage` |
| `LOCAL_BASE_URL` | *(empty)* | Optional public URL prefix for locally persisted clips |
| `VIDEO_CUT_CONCURRENCY` | `2` | Max concurrent video jobs per Uvicorn worker process |
| `MAX_FFMPEG_PROCESSES` | `8` | Max concurrent FFmpeg encoder subprocesses per video job |
| `DOWNLOAD_TIMEOUT` | `300` | Timeout in seconds when downloading remote video URLs |
| `MAX_DOWNLOAD_SIZE_MB` | `2048` | Maximum allowed remote video size in MB |
| `API_KEY` | *(empty)* | Optional API key for HTTP endpoints (disabled when empty) |
| `ALLOW_LOCAL_PATHS` | `false` | Allow local filesystem paths in HTTP requests (keep `false` in production) |
| `ALLOW_PRIVATE_NETWORK` | `false` | Allow private/loopback IPs in URLs (keep `false` to prevent SSRF) |
| `OSS_ACCESS_KEY_ID` | *(empty)* | Aliyun OSS AccessKey ID (required when `STORAGE_BACKEND=oss`) |
| `OSS_ACCESS_KEY_SECRET` | *(empty)* | Aliyun OSS AccessKey Secret (required when `STORAGE_BACKEND=oss`) |
| `OSS_REGION` | *(empty)* | Aliyun OSS region, e.g. `cn-hangzhou` |
| `OSS_BUCKET_NAME` | *(empty)* | Aliyun OSS bucket name |
| `OSS_ENDPOINT` | *(empty)* | Optional custom Aliyun OSS endpoint |
| `OSS_CUT_DIRECTORY` | `cut_videos` | Key prefix for stored video segments |
| `OSS_URL_EXPIRE_HOURS` | `168` | Presigned URL expiration in hours |

---

## Custom Storage Backends

Subclass [`StorageBackend`](src/video_cutter/storage/base.py) and implement `save` to integrate S3, MinIO, GCS, or any other storage provider:

```python
from video_cutter import cut_video
from video_cutter.storage.base import StorageBackend, StoredObject

class MyCustomStorage(StorageBackend):
    @property
    def name(self) -> str:
        return "custom"

    def save(self, local_file_path: str, relative_key: str) -> StoredObject:
        # Upload local_file_path and return its remote path and URL
        ...
        return StoredObject(path=relative_key, url="https://...", is_remote=True)

result = cut_video("input.mp4", storage=MyCustomStorage())
```

---

## Development & Testing

```bash
# Lint and format checks
uv run ruff check src tests
uv run ruff format --check src tests

# Run the full test suite (synthesizes test videos via FFmpeg automatically)
uv run pytest -v
```

---

## License & Third-Party Notices

- This project is licensed under the [MIT License](LICENSE).
- At runtime, `video-cutter` invokes a user-installed [FFmpeg](https://ffmpeg.org/) executable via subprocess. FFmpeg and its enabled codecs (such as `libx264`) are governed by their respective LGPL/GPL licenses; please ensure compliance when redistributing container images or commercial bundles.
