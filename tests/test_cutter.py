"""Unit and end-to-end tests for the core scene detection and splitting engine."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from video_cutter.core.cutter import (
    build_segments,
    compute_hsv_hellinger,
    compute_mse,
    cut_video,
)
from video_cutter.storage.local import LocalStorage


def test_compute_mse_no_uint8_underflow() -> None:
    """Subtracting brighter frame from darker frame must not underflow uint8."""
    frame_dark = np.full((32, 32, 3), 10, dtype=np.uint8)
    frame_bright = np.full((32, 32, 3), 20, dtype=np.uint8)

    mse = compute_mse(frame_dark, frame_bright)
    assert mse == pytest.approx(100.0, abs=1e-3)
    assert compute_mse(frame_bright, frame_dark) == pytest.approx(100.0, abs=1e-3)
    assert compute_mse(frame_dark, frame_dark) == pytest.approx(0.0, abs=1e-6)


def test_compute_hsv_hellinger_bounds() -> None:
    red = np.zeros((64, 64, 3), dtype=np.uint8)
    red[:, :, 2] = 255
    blue = np.zeros((64, 64, 3), dtype=np.uint8)
    blue[:, :, 0] = 255

    assert compute_hsv_hellinger(red, red) == pytest.approx(0.0, abs=1e-6)
    diff = compute_hsv_hellinger(red, blue)
    assert 0.9 <= diff <= 1.0


def test_build_segments_min_and_max_frames() -> None:
    # Cuts at 5 (too close to start), 30 (valid), 35 (too close to 30), 85 (too close to end 90)
    segments = build_segments(
        cut_points=[5, 30, 35, 85],
        total_frames=90,
        min_segment_frames=12,
    )
    assert segments == [(0, 0, 29), (1, 30, 89)]

    # Subdivide long segments when max_segment_frames is set
    subdivided = build_segments(
        cut_points=[30],
        total_frames=90,
        min_segment_frames=12,
        max_segment_frames=30,
    )
    assert subdivided == [(0, 0, 29), (1, 30, 59), (2, 60, 89)]


def test_cut_video_three_scenes_e2e(multi_scene_video: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "clips"
    result = cut_video(
        str(multi_scene_video),
        min_segment_frames=12,
        output_dir=str(out_dir),
        max_concurrent_processes=2,
    )

    assert result["status"] == "success"
    assert result["segment_count"] == 3
    assert len(result["output_paths"]) == 3

    for path_str in result["output_paths"]:
        clip = Path(path_str)
        assert clip.exists()
        assert clip.stat().st_size > 0

    # Verify the first clip retains an audio stream when ffprobe is available
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        probe = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                result["output_paths"][0],
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "audio" in probe.stdout


def test_cut_video_single_scene_and_max_frames(single_scene_video: Path, tmp_path: Path) -> None:
    res_single = cut_video(
        str(single_scene_video),
        min_segment_frames=12,
        output_dir=str(tmp_path / "single"),
    )
    assert res_single["segment_count"] == 1

    res_split = cut_video(
        str(single_scene_video),
        min_segment_frames=12,
        max_segment_frames=30,
        output_dir=str(tmp_path / "split"),
    )
    assert res_split["segment_count"] == 2


def test_cut_video_with_local_storage(multi_scene_video: Path, tmp_path: Path) -> None:
    storage = LocalStorage(output_dir=str(tmp_path / "store"), base_url="https://cdn.example.com")
    result = cut_video(
        str(multi_scene_video),
        min_segment_frames=12,
        storage=storage,
        storage_prefix="jobs",
        uuid_str="testuuid1234",
    )

    assert result["segment_count"] == 3
    assert len(result["video_urls"]) == 3
    expected_prefix = "https://cdn.example.com/jobs/testuuid1234/"
    assert all(url.startswith(expected_prefix) for url in result["video_urls"])
    assert all(Path(p).exists() for p in result["output_paths"])


def test_cut_video_invalid_arguments(single_scene_video: Path) -> None:
    with pytest.raises(ValueError, match="min_segment_frames"):
        cut_video(str(single_scene_video), min_segment_frames=0)

    with pytest.raises(ValueError, match="max_segment_frames"):
        cut_video(str(single_scene_video), min_segment_frames=20, max_segment_frames=10)

    with pytest.raises(FileNotFoundError):
        cut_video("/non/existent/path/video.mp4")
