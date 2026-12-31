"""FastAPI microservice application for video-cutter."""

from __future__ import annotations

import asyncio
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import AliasChoices, BaseModel, Field, model_validator

from video_cutter import __version__
from video_cutter.api.security import validate_target_url, verify_api_key
from video_cutter.config import Settings
from video_cutter.core.cutter import cut_video
from video_cutter.logging import current_task_id, setup_logger
from video_cutter.storage import StorageBackend, create_storage_backend


class CutRequest(BaseModel):
    """Request payload for synchronous and asynchronous video splitting."""

    task_id: str = Field(..., min_length=1, max_length=128, description="Caller-assigned task ID.")
    video_url: str = Field(
        ...,
        validation_alias=AliasChoices("video_url", "oss_url"),
        description="Input video HTTP(S) URL (or local path when ALLOW_LOCAL_PATHS=true). "
        "Also accepts legacy alias 'oss_url'.",
    )
    callback_url: str = Field(
        "",
        description="Webhook callback URL for POST /api/cut completion notifications.",
    )
    min_segment_frames: int = Field(12, ge=1, description="Minimum frames per segment.")
    max_segment_frames: int | None = Field(
        None,
        ge=1,
        description="Optional maximum frames per segment; longer scenes are evenly split.",
    )
    color_threshold: float = Field(
        0.4,
        ge=0.0,
        le=1.0,
        description="HSV Hellinger distance threshold for scene confirmation.",
    )
    max_cut_rate: float = Field(
        2.0,
        gt=0.0,
        description="Maximum candidate cuts/sec before falling back to a single segment.",
    )

    @model_validator(mode="after")
    def validate_frame_bounds(self) -> CutRequest:
        if (
            self.max_segment_frames is not None
            and self.max_segment_frames < self.min_segment_frames
        ):
            raise ValueError("max_segment_frames must be >= min_segment_frames.")
        return self


class CutResponse(BaseModel):
    """Immediate response returned by POST /api/cut."""

    success: bool
    task_id: str


def create_app(
    settings: Settings | None = None,
    storage_backend: StorageBackend | None = None,
) -> FastAPI:
    """Create a configured FastAPI application instance."""
    resolved_settings = settings or Settings.from_env()
    logger = setup_logger(
        "video_cutter",
        log_level=resolved_settings.log_level,
        log_dir=resolved_settings.log_dir,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.settings = resolved_settings
        application.state.storage = storage_backend or create_storage_backend(resolved_settings)
        application.state.semaphore = asyncio.Semaphore(resolved_settings.video_cut_concurrency)
        application.state.active_tasks = set()
        logger.info(
            "video-cutter %s started (storage=%s, concurrency=%d, max_ffmpeg_processes=%d)",
            __version__,
            application.state.storage.name,
            resolved_settings.video_cut_concurrency,
            resolved_settings.max_ffmpeg_processes,
        )
        try:
            yield
        finally:
            pending = list(application.state.active_tasks)
            if pending:
                logger.info(
                    "Shutting down: waiting for %d active background task(s)...", len(pending)
                )
                await asyncio.gather(*pending, return_exceptions=True)

    application = FastAPI(
        title="video-cutter",
        description="Scene-based video splitting microservice powered by OpenCV and FFmpeg.",
        version=__version__,
        lifespan=lifespan,
    )
    # Initialize state eagerly as well so direct unit testing without lifespan still works safely
    application.state.settings = resolved_settings
    application.state.storage = storage_backend or create_storage_backend(resolved_settings)
    application.state.semaphore = asyncio.Semaphore(resolved_settings.video_cut_concurrency)
    application.state.active_tasks = set()

    def _validate_request_urls(req: CutRequest, *, require_callback: bool = False) -> None:
        try:
            validate_target_url(
                req.video_url,
                field_name="video_url",
                allow_local_paths=resolved_settings.allow_local_paths,
                allow_private_network=resolved_settings.allow_private_network,
            )
            if req.callback_url:
                validate_target_url(
                    req.callback_url,
                    field_name="callback_url",
                    allow_local_paths=False,
                    allow_private_network=resolved_settings.allow_private_network,
                )
            elif require_callback:
                raise ValueError("callback_url is required for asynchronous /api/cut requests.")
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    async def _execute_cut(req: CutRequest) -> dict:
        token = current_task_id.set(req.task_id)
        try:
            async with application.state.semaphore:
                return await asyncio.to_thread(
                    cut_video,
                    req.video_url,
                    req.min_segment_frames,
                    req.max_segment_frames,
                    color_threshold=req.color_threshold,
                    max_cut_rate=req.max_cut_rate,
                    storage=application.state.storage,
                    storage_prefix=resolved_settings.oss_cut_directory,
                    temp_dir=resolved_settings.temp_dir,
                    max_concurrent_processes=resolved_settings.max_ffmpeg_processes,
                    download_timeout=resolved_settings.download_timeout,
                    max_download_size_mb=resolved_settings.max_download_size_mb,
                )
        except Exception as exc:
            logger.exception("Video cutting failed: %s", exc)
            return {"status": "error", "message": str(exc)}
        finally:
            current_task_id.reset(token)

    async def _run_async_task(req: CutRequest) -> None:
        token = current_task_id.set(req.task_id)
        try:
            logger.info("Starting async cut task")
            result = await _execute_cut(req)
            completed_at = datetime.now(timezone.utc).isoformat()

            if result.get("status") == "success":
                callback_data = {
                    "task_id": req.task_id,
                    "task_type": "video-cut",
                    "status": "completed",
                    "result": {
                        "video_urls": result.get("video_urls", []),
                        "output_paths": result.get("output_paths", []),
                        "segment_count": result.get("segment_count", 0),
                        "segments": result.get("segments", []),
                    },
                    "error": None,
                    "completed_at": completed_at,
                }
            else:
                callback_data = {
                    "task_id": req.task_id,
                    "task_type": "video-cut",
                    "status": "failed",
                    "result": None,
                    "error": result.get("message", "Video splitting failed"),
                    "completed_at": completed_at,
                }

            if req.callback_url:
                try:
                    async with httpx.AsyncClient(timeout=30) as client:
                        resp = await client.post(req.callback_url, json=callback_data)
                        resp.raise_for_status()
                    logger.info("Callback delivered to %s", req.callback_url)
                except Exception as exc:
                    logger.error("Callback delivery failed (%s): %s", req.callback_url, exc)
        finally:
            current_task_id.reset(token)

    @application.post(
        "/api/cut",
        response_model=CutResponse,
        dependencies=[Depends(verify_api_key)],
    )
    async def submit_cut(request: CutRequest) -> CutResponse:
        """Submit an asynchronous video splitting job and deliver results to ``callback_url``."""
        _validate_request_urls(request, require_callback=False)
        task = asyncio.create_task(_run_async_task(request))
        application.state.active_tasks.add(task)
        task.add_done_callback(application.state.active_tasks.discard)
        return CutResponse(success=True, task_id=request.task_id)

    @application.post(
        "/api/cut-sync",
        dependencies=[Depends(verify_api_key)],
    )
    async def cut_sync(request: CutRequest) -> dict:
        """Synchronously split a video and return segment metadata directly."""
        _validate_request_urls(request, require_callback=False)
        return await _execute_cut(request)

    @application.get("/health")
    async def health() -> dict:
        """Service health and dependency readiness endpoint."""
        return {
            "status": "ok",
            "service": "video-cutter",
            "version": __version__,
            "storage_backend": application.state.storage.name,
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
            "active_tasks": len(application.state.active_tasks),
        }

    return application


app = create_app()
