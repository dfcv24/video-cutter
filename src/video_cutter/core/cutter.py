"""Two-stage scene detection (MSE + HSV Hellinger) and FFmpeg video splitter."""

from __future__ import annotations

import gc
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

import cv2
import httpx
import numpy as np

from video_cutter.storage.base import StorageBackend

logger = logging.getLogger("video_cutter.core")


@dataclass
class SegmentInfo:
    """Metadata for a single extracted video segment."""

    index: int
    start_frame: int
    end_frame: int
    duration: float
    local_path: str | None = None
    url: str | None = None
    storage_path: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        # Keep backward-compatible aliases for existing API consumers
        data["original_index"] = self.index
        data["oss_url"] = self.url
        data["oss_path"] = self.storage_path
        return data


@dataclass
class CutResult:
    """Result returned by ``cut_video``."""

    status: str
    segment_count: int
    segments: list[SegmentInfo]
    video_urls: list[str]
    output_paths: list[str]
    fallback_reason: str | None = None

    def to_dict(self) -> dict:
        result: dict = {
            "status": self.status,
            "video_urls": self.video_urls,
            "output_paths": self.output_paths,
            "segment_count": self.segment_count,
            "segments": [seg.to_dict() for seg in self.segments],
        }
        if self.fallback_reason:
            result["fallback_reason"] = self.fallback_reason
        return result


class TimingRecorder:
    """Lightweight step timing helper for diagnostics."""

    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self._starts: dict[str, float] = {}

    def start(self, step_name: str) -> None:
        self._starts[step_name] = time.perf_counter()
        logger.debug("Starting step: %s", step_name)

    def end(self, step_name: str) -> float:
        start_time = self._starts.pop(step_name, None)
        if start_time is None:
            return 0.0
        elapsed = time.perf_counter() - start_time
        self.timings[step_name] = elapsed
        logger.debug("Finished step: %s (%.2fs)", step_name, elapsed)
        return elapsed

    def log_summary(self) -> None:
        total = self.timings.get("total", sum(self.timings.values()))
        parts = [
            f"{step}={duration:.2f}s ({(duration / total * 100) if total > 0 else 0:.1f}%)"
            for step, duration in self.timings.items()
            if step != "total"
        ]
        logger.info("Timing summary (total=%.2fs): %s", total, ", ".join(parts))


def ensure_ffmpeg_available() -> str:
    """Verify that the ``ffmpeg`` binary is installed and reachable in PATH."""
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError(
            "ffmpeg executable not found in PATH. "
            "Please install FFmpeg (e.g. 'brew install ffmpeg' or 'apt-get install ffmpeg')."
        )
    return ffmpeg_path


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _sanitize_stem(video_source: str) -> str:
    parsed = urlparse(video_source)
    raw_name = Path(parsed.path if parsed.scheme in {"http", "https"} else video_source).stem
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("._-")
    return safe[:48] if safe else "video"


def _download_video(
    url: str,
    dest_dir: Path,
    *,
    timeout: int = 300,
    max_size_mb: int = 2048,
) -> Path:
    """Stream-download a remote video URL to a local file once for multi-pass processing."""
    parsed = urlparse(url)
    ext = Path(parsed.path).suffix
    if not ext or len(ext) > 10 or not re.fullmatch(r"\.[A-Za-z0-9]+", ext):
        ext = ".mp4"
    local_target = dest_dir / f"source{ext}"
    max_bytes = max_size_mb * 1024 * 1024
    downloaded = 0

    logger.info("Downloading remote video to local temporary file...")
    with httpx.Client(follow_redirects=True, timeout=timeout) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            content_length = response.headers.get("content-length")
            if content_length and content_length.isdigit() and int(content_length) > max_bytes:
                raise ValueError(f"Remote video exceeds maximum allowed size ({max_size_mb} MB).")
            with open(local_target, "wb") as fh:
                for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                    downloaded += len(chunk)
                    if downloaded > max_bytes:
                        raise ValueError(
                            f"Remote video exceeded maximum allowed size ({max_size_mb} MB)."
                        )
                    fh.write(chunk)

    logger.info("Downloaded %.2f MB to %s", downloaded / (1024 * 1024), local_target)
    return local_target


def compute_mse(frame1: np.ndarray, frame2: np.ndarray) -> float:
    """Compute grayscale Mean Squared Error between two BGR frames using float32."""
    gray1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = gray1 - gray2
    return float(np.mean(diff * diff))


def compute_hsv_hellinger(frame1: np.ndarray, frame2: np.ndarray, bins: int = 16) -> float:
    """Compute the Hellinger distance in [0, 1] between two BGR frames' HSV histograms."""
    hsv1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2HSV)
    hsv2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2HSV)

    hist1 = cv2.calcHist([hsv1], [0, 1, 2], None, [bins, bins, bins], [0, 180, 0, 256, 0, 256])
    hist2 = cv2.calcHist([hsv2], [0, 1, 2], None, [bins, bins, bins], [0, 180, 0, 256, 0, 256])

    # L1 normalization yields valid probability distributions summing to 1
    hist1 = cv2.normalize(hist1, None, alpha=1.0, norm_type=cv2.NORM_L1).flatten()
    hist2 = cv2.normalize(hist2, None, alpha=1.0, norm_type=cv2.NORM_L1).flatten()

    distance = float(np.sqrt(0.5 * np.sum((np.sqrt(hist1) - np.sqrt(hist2)) ** 2)))
    return min(1.0, max(0.0, distance))


def build_segments(
    cut_points: list[int],
    total_frames: int,
    *,
    min_segment_frames: int = 12,
    max_segment_frames: int | None = None,
) -> list[tuple[int, int, int]]:
    """Filter candidate cut points and build final (index, start_frame, end_frame) tuples.

    - Adjacent cut points closer than ``min_segment_frames`` are merged so no tiny
      fragments are emitted and no video frames are dropped.
    - When ``max_segment_frames`` is set, segments longer than ``max_segment_frames``
      are split evenly into chunks of at most ``max_segment_frames`` frames.
    """
    if total_frames <= 0:
        return []

    filtered_cuts: list[int] = []
    last_cut = 0
    for cut in sorted(set(cut_points)):
        if cut <= 0 or cut >= total_frames:
            continue
        if (cut - last_cut) < min_segment_frames:
            continue
        filtered_cuts.append(cut)
        last_cut = cut

    # Avoid creating a tiny trailing segment shorter than min_segment_frames
    while filtered_cuts and (total_frames - filtered_cuts[-1]) < min_segment_frames:
        filtered_cuts.pop()

    raw_segments: list[tuple[int, int]] = []
    start = 0
    for cut in filtered_cuts:
        raw_segments.append((start, cut - 1))
        start = cut
    if start < total_frames:
        raw_segments.append((start, total_frames - 1))

    final_ranges: list[tuple[int, int]] = []
    for seg_start, seg_end in raw_segments:
        length = seg_end - seg_start + 1
        if max_segment_frames is not None and length > max_segment_frames:
            num_parts = math.ceil(length / max_segment_frames)
            base_len, remainder = divmod(length, num_parts)
            cursor = seg_start
            for part_idx in range(num_parts):
                part_len = base_len + (1 if part_idx < remainder else 0)
                final_ranges.append((cursor, cursor + part_len - 1))
                cursor += part_len
        else:
            final_ranges.append((seg_start, seg_end))

    return [(idx, s, e) for idx, (s, e) in enumerate(final_ranges)]


def _process_segment_batch(
    ffmpeg_bin: str,
    video_path: str,
    batch_segments: list[tuple[int, int, int]],
    output_dir: Path,
    width: int,
    height: int,
    frame_rate: float,
) -> list[Path]:
    """Encode a batch of segments in a single video decode pass, then mux audio."""
    processes: dict[int, dict] = {}
    output_files: list[Path] = []
    fps_str = f"{frame_rate:.6f}"

    for seg_idx, start_frame, end_frame in batch_segments:
        output_file = output_dir / f"segment_{seg_idx:03d}.mp4"
        output_files.append(output_file)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            fps_str,
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-threads",
            "2",
            os.fspath(output_file),
        ]
        # Avoid pipe_stderr deadlock by directing stderr to DEVNULL
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        processes[seg_idx] = {
            "process": proc,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "output_file": output_file,
            "frame_written": False,
        }

    min_frame = min(seg[1] for seg in batch_segments)
    max_frame = max(seg[2] for seg in batch_segments)

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        for info in processes.values():
            info["process"].kill()
        raise RuntimeError(f"Unable to open video file for encoding: {video_path}")

    try:
        frame_idx = 0
        if min_frame > 30:
            # Seek slightly before min_frame; fall back to 0 if seek overshoots
            target_seek = max(0, min_frame - 15)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_seek)
            pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
            if 0 <= pos <= min_frame:
                frame_idx = pos
            else:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                frame_idx = 0

        while frame_idx <= max_frame:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx >= min_frame:
                encoded_bytes: bytes | None = None
                for seg_id, info in processes.items():
                    if info["start_frame"] <= frame_idx <= info["end_frame"]:
                        if encoded_bytes is None:
                            encoded_bytes = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).tobytes()
                        proc = info["process"]
                        if proc.stdin is not None:
                            try:
                                proc.stdin.write(encoded_bytes)
                                info["frame_written"] = True
                            except BrokenPipeError:
                                logger.warning("FFmpeg pipe closed early for segment %d", seg_id)

            frame_idx += 1
    finally:
        cap.release()
        for seg_id, info in processes.items():
            proc = info["process"]
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                logger.warning("FFmpeg timed out for segment %d; terminating", seg_id)
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if not info["frame_written"]:
                logger.warning("Segment %d received zero frames", seg_id)

    # Mux corresponding audio track (if present in source video)
    for seg_idx, start_frame, end_frame in batch_segments:
        output_file = output_dir / f"segment_{seg_idx:03d}.mp4"
        if not output_file.exists():
            continue
        start_time = start_frame / frame_rate
        duration = (end_frame - start_frame + 1) / frame_rate
        tmp_file = output_file.with_suffix(".audio_tmp.mp4")
        mux_cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            os.fspath(output_file),
            "-ss",
            f"{start_time:.6f}",
            "-t",
            f"{duration:.6f}",
            "-i",
            video_path,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0?",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            os.fspath(tmp_file),
        ]
        result = subprocess.run(
            mux_cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
        )
        if result.returncode == 0 and tmp_file.exists():
            os.replace(tmp_file, output_file)
        else:
            logger.warning("Failed to mux audio for segment %d; keeping video-only file", seg_idx)
            if tmp_file.exists():
                tmp_file.unlink()

    return output_files


def _split_video_streaming(
    ffmpeg_bin: str,
    video_path: str,
    segments: list[tuple[int, int, int]],
    output_dir: Path,
    width: int,
    height: int,
    frame_rate: float,
    max_concurrent_processes: int = 8,
) -> list[Path]:
    if not segments:
        return []

    sorted_segments = sorted(segments, key=lambda x: x[1])
    batch_size = max(1, min(max_concurrent_processes, len(sorted_segments)))
    output_files: list[Path] = []

    for start_idx in range(0, len(sorted_segments), batch_size):
        batch = sorted_segments[start_idx : start_idx + batch_size]
        batch_files = _process_segment_batch(
            ffmpeg_bin=ffmpeg_bin,
            video_path=video_path,
            batch_segments=batch,
            output_dir=output_dir,
            width=width,
            height=height,
            frame_rate=frame_rate,
        )
        output_files.extend(batch_files)
        gc.collect()

    return output_files


def cut_video(
    video_path: str,
    min_segment_frames: int = 12,
    max_segment_frames: int | None = None,
    *,
    color_threshold: float = 0.4,
    max_cut_rate: float = 2.0,
    storage: StorageBackend | None = None,
    storage_prefix: str = "cut_videos",
    upload_fn: Callable[[str, str], bool] | None = None,
    get_url_fn: Callable[[str], str] | None = None,
    uuid_str: str | None = None,
    output_dir: str | None = None,
    temp_dir: str | None = None,
    max_concurrent_processes: int = 8,
    download_timeout: int = 300,
    max_download_size_mb: int = 2048,
) -> dict:
    """Split a video into scene-based segments using MSE + HSV Hellinger detection.

    Args:
        video_path: Local file path or HTTP(S) URL of the input video.
        min_segment_frames: Minimum number of frames per segment (>= 1). Adjacent
            candidate cuts closer than this value are merged.
        max_segment_frames: Optional maximum frames per segment. Longer scenes are
            evenly subdivided so no frames are discarded.
        color_threshold: HSV Hellinger distance threshold in [0, 1] for stage-2 confirmation.
        max_cut_rate: Safeguard ceiling for candidate cut frequency (cuts/second).
            When exceeded, splitting falls back to a single whole-video segment.
        storage: Optional ``StorageBackend`` instance (e.g. ``LocalStorage`` or
            ``AliyunOSSStorage``).
        storage_prefix: Key prefix used when saving segments through ``storage`` or ``upload_fn``.
        upload_fn: Legacy callback ``(local_path, remote_key) -> bool``.
        get_url_fn: Legacy callback ``(remote_key) -> str``.
        uuid_str: Optional task UUID used to organize output keys / temporary directories.
        output_dir: Local directory where segments are written when no ``storage`` or
            ``upload_fn`` is provided.
        temp_dir: Optional base directory for intermediate temporary files.
        max_concurrent_processes: Maximum concurrent FFmpeg encoder processes per batch.
        download_timeout: HTTP download timeout in seconds when ``video_path`` is a URL.
        max_download_size_mb: Maximum allowed download size in MB for remote URLs.

    Returns:
        Dictionary representation of ``CutResult`` containing ``status``, ``video_urls``,
        ``output_paths``, ``segment_count``, and ``segments``.
    """
    if min_segment_frames < 1:
        raise ValueError("min_segment_frames must be >= 1.")
    if max_segment_frames is not None and max_segment_frames < min_segment_frames:
        raise ValueError("max_segment_frames must be >= min_segment_frames.")
    if not (0.0 <= color_threshold <= 1.0):
        raise ValueError("color_threshold must be between 0.0 and 1.0.")
    if max_cut_rate <= 0:
        raise ValueError("max_cut_rate must be > 0.")

    ffmpeg_bin = ensure_ffmpeg_available()
    timer = TimingRecorder()
    timer.start("total")

    task_uuid = uuid_str or uuid.uuid4().hex
    stem = _sanitize_stem(video_path)
    use_external_sink = storage is not None or upload_fn is not None

    work_dir_obj: tempfile.TemporaryDirectory | None = None
    try:
        if temp_dir:
            Path(temp_dir).mkdir(parents=True, exist_ok=True)
        work_dir_obj = tempfile.TemporaryDirectory(
            prefix=f"video_cutter_{task_uuid[:8]}_",
            dir=temp_dir,
        )
        work_dir = Path(work_dir_obj.name)

        if use_external_sink:
            segment_work_dir = work_dir / "segments"
            segment_work_dir.mkdir(parents=True, exist_ok=True)
        else:
            if output_dir:
                segment_work_dir = Path(output_dir).expanduser().resolve()
            else:
                segment_work_dir = Path.cwd() / "output" / f"{stem}_{task_uuid[:8]}"
            segment_work_dir.mkdir(parents=True, exist_ok=True)

        # Download remote video once so subsequent passes read fast local disk
        if _is_http_url(video_path):
            timer.start("download")
            local_video_path = os.fspath(
                _download_video(
                    video_path,
                    work_dir,
                    timeout=download_timeout,
                    max_size_mb=max_download_size_mb,
                )
            )
            timer.end("download")
        else:
            if not os.path.isfile(video_path):
                raise FileNotFoundError(f"Video file not found: {video_path}")
            local_video_path = video_path

        # Pass 1: inspect video metadata and compute per-frame MSE scores
        timer.start("pass1_mse")
        cap = cv2.VideoCapture(local_video_path)
        if not cap.isOpened():
            raise RuntimeError(f"Unable to open video file: {local_video_path}")

        all_mse_scores: list[float] = []
        try:
            frame_rate = float(cap.get(cv2.CAP_PROP_FPS))
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            reported_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

            if frame_rate <= 0 or width <= 0 or height <= 0:
                raise ValueError(
                    f"Invalid video properties: fps={frame_rate}, width={width}, height={height}"
                )

            frame_count = 0
            prev_frame: np.ndarray | None = None
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if prev_frame is not None:
                    all_mse_scores.append(compute_mse(prev_frame, frame))
                prev_frame = frame
                frame_count += 1
        finally:
            cap.release()

        if frame_count == 0:
            raise RuntimeError("No frames could be decoded from the input video.")

        total_frames = frame_count
        duration_seconds = total_frames / frame_rate
        logger.info(
            "Video info: frames=%d (header=%d), fps=%.3f, duration=%.2fs, resolution=%dx%d",
            total_frames,
            reported_frames,
            frame_rate,
            duration_seconds,
            width,
            height,
        )
        timer.end("pass1_mse")

        # Pass 2: two-stage scene change detection (MSE + HSV Hellinger)
        timer.start("pass2_detect")
        fallback_reason: str | None = None
        cut_points: list[int] = []

        if len(all_mse_scores) >= 2:
            mean_mse = float(np.mean(all_mse_scores))
            std_mse = max(float(np.std(all_mse_scores)), 10.0)
            if mean_mse > 60.0:
                mse_threshold = mean_mse + std_mse
                neig_gap = 0.7 * std_mse
            else:
                mse_threshold = mean_mse + 2.0 * std_mse
                neig_gap = 1.4 * std_mse

            logger.info(
                "Thresholds: mse=%.2f (mean=%.2f, std=%.2f), neighbor_gap=%.2f, color=%.2f",
                mse_threshold,
                mean_mse,
                std_mse,
                neig_gap,
                color_threshold,
            )

            cap2 = cv2.VideoCapture(local_video_path)
            if not cap2.isOpened():
                raise RuntimeError(f"Unable to open video file for pass 2: {local_video_path}")
            try:
                prev_frame = None
                current_start = 0
                idx = 0
                while True:
                    ret, frame = cap2.read()
                    if not ret:
                        break

                    if idx >= 2 and prev_frame is not None:
                        prev_mse = all_mse_scores[idx - 2]
                        curr_mse = all_mse_scores[idx - 1]
                        is_prev_cut = current_start == idx - 1

                        if is_prev_cut:
                            mse_pass = curr_mse > mse_threshold
                        else:
                            mse_pass = curr_mse > mse_threshold and curr_mse > (prev_mse + neig_gap)

                        if mse_pass:
                            color_diff = compute_hsv_hellinger(prev_frame, frame)
                            if color_diff > color_threshold:
                                cut_points.append(idx)
                                current_start = idx
                                logger.debug(
                                    "Scene cut at frame %d: mse=%.2f, hsv_hellinger=%.4f",
                                    idx,
                                    curr_mse,
                                    color_diff,
                                )

                    prev_frame = frame
                    idx += 1
            finally:
                cap2.release()

        cut_rate = (len(cut_points) / duration_seconds) if duration_seconds > 0 else float("inf")
        if cut_rate > max_cut_rate:
            fallback_reason = (
                f"Candidate cut rate ({cut_rate:.2f}/s) exceeded limit ({max_cut_rate:.2f}/s); "
                "falling back to a single segment."
            )
            logger.warning(fallback_reason)
            cut_points = []

        valid_segments = build_segments(
            cut_points,
            total_frames,
            min_segment_frames=min_segment_frames,
            max_segment_frames=max_segment_frames,
        )
        logger.info(
            "Detected %d final segments (from %d candidate cuts)",
            len(valid_segments),
            len(cut_points),
        )
        timer.end("pass2_detect")

        # Pass 3: encode segments and mux audio
        timer.start("pass3_encode")
        output_files = _split_video_streaming(
            ffmpeg_bin=ffmpeg_bin,
            video_path=local_video_path,
            segments=valid_segments,
            output_dir=segment_work_dir,
            width=width,
            height=height,
            frame_rate=frame_rate,
            max_concurrent_processes=max_concurrent_processes,
        )

        prefix = storage_prefix.strip("/")
        segment_infos: list[SegmentInfo] = []
        for (seg_idx, start_frame, end_frame), local_file in zip(
            valid_segments, output_files, strict=True
        ):
            seg_duration = round((end_frame - start_frame + 1) / frame_rate, 2)
            relative_key = (
                f"{prefix}/{task_uuid}/{task_uuid}_segment_{seg_idx:03d}.mp4"
                if prefix
                else f"{task_uuid}/{task_uuid}_segment_{seg_idx:03d}.mp4"
            )

            stored_url: str | None = None
            stored_path: str | None = None
            final_local_path: str | None = os.fspath(local_file)

            if storage is not None:
                stored = storage.save(os.fspath(local_file), relative_key)
                stored_url = stored.url
                stored_path = stored.path
                final_local_path = None if stored.is_remote else stored.path
            elif upload_fn is not None:
                if upload_fn(os.fspath(local_file), relative_key):
                    stored_path = relative_key
                    stored_url = get_url_fn(relative_key) if get_url_fn else None
                    final_local_path = None
                else:
                    raise RuntimeError(f"upload_fn returned False for segment {seg_idx}")

            segment_infos.append(
                SegmentInfo(
                    index=seg_idx,
                    start_frame=start_frame,
                    end_frame=end_frame,
                    duration=seg_duration,
                    local_path=final_local_path,
                    url=stored_url,
                    storage_path=stored_path,
                )
            )

        timer.end("pass3_encode")
        timer.end("total")
        timer.log_summary()

        result = CutResult(
            status="success",
            segment_count=len(segment_infos),
            segments=segment_infos,
            video_urls=[s.url for s in segment_infos if s.url],
            output_paths=[s.local_path for s in segment_infos if s.local_path],
            fallback_reason=fallback_reason,
        )
        return result.to_dict()
    finally:
        if work_dir_obj is not None:
            work_dir_obj.cleanup()
