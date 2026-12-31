"""Tests for the command-line interface."""

from __future__ import annotations

import json
from pathlib import Path

from video_cutter.cli import main


def test_cli_cut_json_output(multi_scene_video: Path, tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "cli_clips"
    exit_code = main(
        [
            "cut",
            str(multi_scene_video),
            "-o",
            str(out_dir),
            "--min-frames",
            "12",
            "--json",
        ]
    )
    assert exit_code == 0

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == "success"
    assert payload["segment_count"] == 3
    assert len(payload["output_paths"]) == 3
