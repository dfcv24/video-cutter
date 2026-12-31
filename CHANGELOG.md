# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-31

### Added
- Standard `src/video_cutter/` Python package layout with PEP 621 metadata in `pyproject.toml`.
- CLI entrypoint (`video-cutter cut` and `video-cutter serve`).
- Pluggable `StorageBackend` abstraction with zero-config `LocalStorage` default and optional `AliyunOSSStorage` (`video-cutter[oss]`).
- Security hardening for the HTTP microservice: SSRF protection, local path restriction (`ALLOW_LOCAL_PATHS`), and optional `API_KEY` authentication.
- Automated `pytest` test suite using FFmpeg-synthesized test videos, Ruff linting/formatting, `Dockerfile`, `docker-compose.yml`, and GitHub Actions CI.
- Open-source documentation: `README.md`, `LICENSE` (MIT), `CONTRIBUTING.md`, `.env.example`, and GitHub Issue/PR templates.

### Fixed
- Fixed `uint8` subtraction underflow in grayscale MSE computation (`compute_mse`).
- Fixed HSV histogram normalization to use L1 normalization for valid Hellinger distances in `[0, 1]`.
- Fixed potential FFmpeg subprocess deadlock caused by unread `pipe_stderr=True`.
- Preserved floating-point FPS when encoding segments and muxing audio tracks.
- Wired `min_segment_frames` and `max_segment_frames` so both parameters take effect without dropping frames.
- Downloaded remote HTTP(S) videos once to a temporary local file instead of decoding over the network three times.
- Removed hardcoded private bucket defaults and leftover internal business code.
