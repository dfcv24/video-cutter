# video-cutter

[![CI](https://github.com/dfcv24/video-cutter/actions/workflows/ci.yml/badge.svg)](https://github.com/dfcv24/video-cutter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](https://www.python.org/)

[English](README.md) | **简体中文**

轻量、开箱即用的**视频场景切分工具与微服务**，基于 OpenCV 双阶段镜头边界检测（MSE + HSV Hellinger 距离）与 FFmpeg 流式编码，支持 **CLI 命令行**、**Python API** 和 **FastAPI 异步/同步 HTTP 服务** 三种使用方式。

---

## 核心特性

- **双阶段自适应场景检测**：先统计全局帧间 MSE 分布并动态计算阈值，再结合 HSV 颜色直方图 Hellinger 距离二次确认镜头切换，兼顾检测速度与抗镜头抖动能力。
- **保留原始音频与精确帧率**：使用浮点数原始帧率流式编码（H.264 `libx264`）并按帧精确对齐裁切音轨（AAC），避免长视频音画漂移。
- **片段长度可控**：支持 `min_segment_frames` 合并过短碎片，以及 `max_segment_frames` 对超长连续场景自动均分，不丢弃任何画面内容；内置高频切分异常保护。
- **存储层解耦**：默认零云服务依赖（本地文件系统输出），阿里云 OSS 作为可选扩展按需安装，并可通过继承 `StorageBackend` 轻松对接 AWS S3 / MinIO / Cloudflare R2。
- **生产级 HTTP 微服务**：提供同步接口与 Webhook 异步回调接口，内置并发信号量控制、SSRF 与本地路径读取防护、可选 API Key 鉴权、优雅停机及 `task_id` 全链路日志追踪。

---

## 处理流程

```mermaid
flowchart LR
    A["输入视频<br/>本地文件 / HTTP(S) URL"] --> B["远端视频单次流式下载<br/>(本地文件直读)"]
    B --> C["Pass 1: 逐帧计算<br/>float32 MSE 统计分布"]
    C --> D["Pass 2: 自适应阈值<br/>+ HSV Hellinger 二次确认"]
    D --> E["片段规整<br/>最小帧合并 / 最大帧均分 / 高频保护"]
    E --> F["Pass 3: FFmpeg 分批流式编码<br/>+ 音轨精确混流"]
    F --> G["StorageBackend 输出<br/>LocalStorage / AliyunOSSStorage"]
```

---

## 环境要求

- **Python**: `>= 3.10`
- **FFmpeg**: 系统 `PATH` 中需安装 `ffmpeg`（需包含 `libx264` 和 `aac` 编码器）

```bash
# macOS
brew install ffmpeg

# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y ffmpeg
```

---

## 安装

推荐使用 [uv](https://docs.astral.sh/uv/) 管理依赖，也完全兼容 `pip`。

```bash
# 克隆仓库
git clone https://github.com/dfcv24/video-cutter.git
cd video-cutter

# 使用 uv 安装核心依赖（默认支持本地模式）
uv sync

# 如需启用阿里云 OSS 存储后端，安装可选扩展 oss
uv sync --extra oss

# 开发与测试环境（包含 pytest、ruff）
uv sync --group dev
```

使用 `pip` 安装：

```bash
pip install .
# 或包含阿里云 OSS 支持
pip install ".[oss]"
```

---

## 快速开始

### 1. CLI 命令行

```bash
# 切分本地视频，输出到 ./clips
uv run video-cutter cut path/to/input.mp4 -o ./clips

# 自定义最小/最大片段帧数，并以 JSON 格式输出结果
uv run video-cutter cut path/to/input.mp4 \
  -o ./clips \
  --min-frames 15 \
  --max-frames 900 \
  --color-threshold 0.4 \
  --json

# 启动 HTTP 微服务
uv run video-cutter serve --host 0.0.0.0 --port 8501 --workers 1
```

### 2. Python API

```python
from video_cutter import cut_video

result = cut_video(
    "path/to/input.mp4",
    min_segment_frames=12,
    max_segment_frames=900,
    output_dir="./clips",
)

print(f"共切分出 {result['segment_count']} 个片段")
for seg in result["segments"]:
    print(seg["index"], seg["start_frame"], seg["end_frame"], seg["local_path"])
```

### 3. HTTP 微服务

复制环境变量模板并按需修改：

```bash
cp .env.example .env
```

启动服务：

```bash
# 方式一：通过 CLI 启动
uv run video-cutter serve --host 0.0.0.0 --port 8501

# 方式二：通过启动脚本启动（支持 prod / dev）
./start.sh prod
```

调用示例：

```bash
# 健康检查
curl http://127.0.0.1:8501/health

# 同步切分（等待完成后直接返回结果）
curl -X POST http://127.0.0.1:8501/api/cut-sync \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "job-001",
    "video_url": "https://example.com/demo.mp4",
    "min_segment_frames": 12,
    "max_segment_frames": 900
  }'

# 异步切分（立即返回，完成后 POST 推送结果到 callback_url）
curl -X POST http://127.0.0.1:8501/api/cut \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "job-002",
    "video_url": "https://example.com/demo.mp4",
    "callback_url": "https://your-service.example.com/webhook/video-cut"
  }'
```

> **向后兼容**：请求体中的 `video_url` 同时兼容旧字段名 `oss_url`；如果配置了 `API_KEY`，请在请求头传入 `X-API-Key: <API_KEY>` 或 `Authorization: Bearer <API_KEY>`。

### 4. Docker 部署

```bash
# 默认本地存储模式
docker compose up --build -d

# 如需构建包含阿里云 OSS 扩展的镜像
docker build --build-arg INSTALL_EXTRAS="--extra oss" -t video-cutter:oss .
```

---

## 配置说明

所有环境变量均可在 `.env` 中配置（完整模板见 [`.env.example`](.env.example)）：

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_MODE` | `dev` | 运行模式（`dev` / `prod`） |
| `LOG_LEVEL` | `INFO` | 日志级别（`DEBUG` / `INFO` / `WARNING` / `ERROR`） |
| `LOG_DIR` | 空 | 可选日志文件目录；为空时仅输出到 stderr（推荐容器部署） |
| `STORAGE_BACKEND` | `local` | 存储后端：`local` 或 `oss` |
| `LOCAL_OUTPUT_DIR` | `./output` | 本地存储输出根目录 |
| `LOCAL_BASE_URL` | 空 | 可选，为本地输出文件拼接公网访问前缀 URL |
| `VIDEO_CUT_CONCURRENCY` | `2` | 单个 Worker 进程内允许并发执行的视频任务数 |
| `MAX_FFMPEG_PROCESSES` | `8` | 单个视频任务每批并发 FFmpeg 编码进程数 |
| `DOWNLOAD_TIMEOUT` | `300` | 远端视频下载超时时间（秒） |
| `MAX_DOWNLOAD_SIZE_MB` | `2048` | 远端视频允许的最大体积（MB） |
| `API_KEY` | 空 | 可选 API 鉴权密钥，留空则关闭鉴权 |
| `ALLOW_LOCAL_PATHS` | `false` | 是否允许 HTTP 接口传入服务器本地文件路径（公网环境请保持 `false`） |
| `ALLOW_PRIVATE_NETWORK` | `false` | 是否允许访问内网/回环 IP（关闭可防止 SSRF） |
| `OSS_ACCESS_KEY_ID` | 空 | 阿里云 OSS AccessKey ID（`STORAGE_BACKEND=oss` 时必填） |
| `OSS_ACCESS_KEY_SECRET` | 空 | 阿里云 OSS AccessKey Secret（`STORAGE_BACKEND=oss` 时必填） |
| `OSS_REGION` | 空 | 阿里云 OSS 区域，如 `cn-hangzhou` |
| `OSS_BUCKET_NAME` | 空 | 阿里云 OSS 存储桶名称 |
| `OSS_ENDPOINT` | 空 | 可选，自定义 OSS Endpoint |
| `OSS_CUT_DIRECTORY` | `cut_videos` | 切分片段在存储中的目录前缀 |
| `OSS_URL_EXPIRE_HOURS` | `168` | OSS 预签名访问 URL 有效期（小时） |

---

## 扩展自定义存储后端

继承 [`StorageBackend`](src/video_cutter/storage/base.py) 并实现 `save` 方法，即可对接 S3、MinIO、GCS 等任意存储：

```python
from video_cutter import cut_video
from video_cutter.storage.base import StorageBackend, StoredObject

class MyCustomStorage(StorageBackend):
    @property
    def name(self) -> str:
        return "custom"

    def save(self, local_file_path: str, relative_key: str) -> StoredObject:
        # 上传 local_file_path 到目标存储并返回访问地址
        ...
        return StoredObject(path=relative_key, url="https://...", is_remote=True)

result = cut_video("input.mp4", storage=MyCustomStorage())
```

---

## 开发与测试

```bash
# 代码检查与格式化检查
uv run ruff check src tests
uv run ruff format --check src tests

# 运行完整测试套件（自动通过 ffmpeg 合成测试视频，无需额外素材）
uv run pytest -v
```

---

## 许可证与第三方组件声明

- 本项目源码采用 [MIT License](LICENSE) 开源。
- 运行时需通过外部子进程调用用户自行安装的 [FFmpeg](https://ffmpeg.org/) 可执行文件（其自身及所启用的 `libx264` 等编码器遵循各自对应的 LGPL/GPL 许可条款），请在商业分发或打包镜像时确保符合相关许可要求。
