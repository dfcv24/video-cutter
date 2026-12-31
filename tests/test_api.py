"""Tests for the FastAPI service endpoints and security controls."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from video_cutter.api.app import create_app
from video_cutter.config import Settings


def test_health_endpoint(tmp_path: Path) -> None:
    app = create_app(Settings(local_output_dir=str(tmp_path / "out")))
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["storage_backend"] == "local"
    assert body["ffmpeg_available"] is True


def test_cut_sync_blocks_local_paths_and_ssrf_by_default(tmp_path: Path) -> None:
    app = create_app(Settings(local_output_dir=str(tmp_path / "out")))
    with TestClient(app) as client:
        resp_local = client.post(
            "/api/cut-sync",
            json={"task_id": "t1", "video_url": "/etc/passwd"},
        )
        assert resp_local.status_code == 400

        resp_meta = client.post(
            "/api/cut-sync",
            json={"task_id": "t2", "video_url": "http://169.254.169.254/latest/meta-data/"},
        )
        assert resp_meta.status_code == 400

        resp_loopback = client.post(
            "/api/cut-sync",
            json={"task_id": "t3", "video_url": "http://127.0.0.1:8080/secret.mp4"},
        )
        assert resp_loopback.status_code == 400


def test_api_key_authentication(single_scene_video: Path, tmp_path: Path) -> None:
    app = create_app(
        Settings(
            local_output_dir=str(tmp_path / "out"),
            api_key="super-secret-token",
            allow_local_paths=True,
        )
    )
    payload = {"task_id": "auth-test", "video_url": str(single_scene_video)}

    with TestClient(app) as client:
        assert client.post("/api/cut-sync", json=payload).status_code == 401
        assert (
            client.post("/api/cut-sync", json=payload, headers={"X-API-Key": "wrong"}).status_code
            == 401
        )
        resp_ok = client.post(
            "/api/cut-sync",
            json=payload,
            headers={"Authorization": "Bearer super-secret-token"},
        )
        assert resp_ok.status_code == 200
        assert resp_ok.json()["status"] == "success"


def test_cut_sync_and_legacy_oss_url_alias(multi_scene_video: Path, tmp_path: Path) -> None:
    app = create_app(
        Settings(
            local_output_dir=str(tmp_path / "out"),
            allow_local_paths=True,
        )
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/cut-sync",
            json={
                "task_id": "legacy-alias-1",
                "oss_url": str(multi_scene_video),
                "min_segment_frames": 12,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["segment_count"] == 3


def test_cut_async_endpoint(single_scene_video: Path, tmp_path: Path) -> None:
    app = create_app(
        Settings(
            local_output_dir=str(tmp_path / "out"),
            allow_local_paths=True,
        )
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/cut",
            json={
                "task_id": "async-1",
                "video_url": str(single_scene_video),
            },
        )
        assert resp.status_code == 200
        assert resp.json() == {"success": True, "task_id": "async-1"}
