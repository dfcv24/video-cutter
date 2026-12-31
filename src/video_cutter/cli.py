"""Command-line interface for video-cutter."""

from __future__ import annotations

import argparse
import json
import os
import sys

from video_cutter import __version__
from video_cutter.config import Settings
from video_cutter.core.cutter import cut_video
from video_cutter.logging import setup_logger
from video_cutter.storage import create_storage_backend


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-cutter",
        description="Scene-based video splitting CLI and microservice (OpenCV + FFmpeg).",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: cut
    cut_parser = subparsers.add_parser(
        "cut",
        help="Split a local video file or HTTP(S) video URL into scene segments.",
    )
    cut_parser.add_argument("input", help="Path or HTTP(S) URL of the input video.")
    cut_parser.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Output directory for local clips (default: ./output/<name>_<uuid>).",
    )
    cut_parser.add_argument(
        "--min-frames",
        type=int,
        default=12,
        help="Minimum frames per segment (default: 12).",
    )
    cut_parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional maximum frames per segment; longer scenes are evenly subdivided.",
    )
    cut_parser.add_argument(
        "--color-threshold",
        type=float,
        default=0.4,
        help="HSV Hellinger distance threshold in [0.0, 1.0] (default: 0.4).",
    )
    cut_parser.add_argument(
        "--max-cut-rate",
        type=float,
        default=2.0,
        help="Safeguard max candidate cuts/sec before single-segment fallback (default: 2.0).",
    )
    cut_parser.add_argument(
        "--max-processes",
        type=int,
        default=8,
        help="Maximum concurrent FFmpeg processes per batch (default: 8).",
    )
    cut_parser.add_argument(
        "--storage",
        choices=["none", "local", "oss"],
        default="none",
        help="Persist output via a storage backend instead of writing directly to --output-dir.",
    )
    cut_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print the full JSON result to stdout.",
    )
    cut_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable DEBUG logging.",
    )

    # Subcommand: serve
    serve_parser = subparsers.add_parser(
        "serve",
        help="Start the FastAPI video-cutter HTTP microservice.",
    )
    serve_parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0).")
    serve_parser.add_argument("--port", type=int, default=8501, help="Bind port (default: 8501).")
    serve_parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of Uvicorn worker processes (default: 1).",
    )
    serve_parser.add_argument(
        "--storage",
        choices=["local", "oss"],
        default=None,
        help="Override STORAGE_BACKEND ('local' or 'oss').",
    )
    serve_parser.add_argument(
        "--output-dir",
        default=None,
        help="Override LOCAL_OUTPUT_DIR when using local storage.",
    )
    serve_parser.add_argument(
        "--log-level",
        default="info",
        choices=["critical", "error", "warning", "info", "debug"],
        help="Uvicorn log level (default: info).",
    )

    return parser


def _cmd_cut(args: argparse.Namespace) -> int:
    setup_logger("video_cutter", log_level="DEBUG" if args.verbose else "INFO")
    settings = Settings.from_env()

    storage = None
    if args.storage != "none":
        overrides = Settings(
            **{
                **settings.__dict__,
                "storage_backend": args.storage,
                "local_output_dir": args.output_dir or settings.local_output_dir,
            }
        )
        storage = create_storage_backend(overrides)

    result = cut_video(
        args.input,
        min_segment_frames=args.min_frames,
        max_segment_frames=args.max_frames,
        color_threshold=args.color_threshold,
        max_cut_rate=args.max_cut_rate,
        storage=storage,
        storage_prefix=settings.oss_cut_directory,
        output_dir=args.output_dir,
        temp_dir=settings.temp_dir,
        max_concurrent_processes=args.max_processes,
        download_timeout=settings.download_timeout,
        max_download_size_mb=settings.max_download_size_mb,
    )

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Done: generated {result['segment_count']} segment(s).")
        for seg in result["segments"]:
            target = seg.get("url") or seg.get("local_path") or seg.get("storage_path")
            print(
                f"  [{seg['index']:03d}] frames {seg['start_frame']}-{seg['end_frame']} "
                f"({seg['duration']:.2f}s) -> {target}"
            )
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    if args.storage:
        os.environ["STORAGE_BACKEND"] = args.storage
    if args.output_dir:
        os.environ["LOCAL_OUTPUT_DIR"] = args.output_dir

    uvicorn.run(
        "video_cutter.api.app:app",
        host=args.host,
        port=args.port,
        workers=args.workers,
        log_level=args.log_level,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "cut":
            return _cmd_cut(args)
        if args.command == "serve":
            return _cmd_serve(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
