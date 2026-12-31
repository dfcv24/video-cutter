"""Shared pytest fixtures using FFmpeg-synthesized test videos."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def _require_ffmpeg() -> str:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        pytest.skip("ffmpeg binary not available in PATH")
    return ffmpeg_bin


@pytest.fixture(scope="session")
def multi_scene_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a 3-second, 30fps, 320x240 video with 3 distinct color scenes + audio."""
    ffmpeg_bin = _require_ffmpeg()
    out_dir = tmp_path_factory.mktemp("fixtures")
    video_path = out_dir / "three_scenes.mp4"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=white:s=320x240:r=30:d=1",
        "-f",
        "lavfi",
        "-i",
        "color=c=navy:s=320x240:r=30:d=1",
        "-f",
        "lavfi",
        "-i",
        "color=c=yellow:s=320x240:r=30:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=3",
        "-filter_complex",
        "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
        "-map",
        "[v]",
        "-map",
        "3:a",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(video_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return video_path


@pytest.fixture(scope="session")
def single_scene_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a 2-second static single-scene video."""
    ffmpeg_bin = _require_ffmpeg()
    out_dir = tmp_path_factory.mktemp("fixtures_single")
    video_path = out_dir / "single_scene.mp4"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=navy:s=320x240:r=30:d=2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(video_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return video_path
