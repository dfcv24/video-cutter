"""FastAPI microservice for video-cutter."""

from video_cutter.api.app import app, create_app

__all__ = ["app", "create_app"]
