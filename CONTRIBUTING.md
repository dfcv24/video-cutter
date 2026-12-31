# Contributing to video-cutter

Thank you for your interest in contributing to `video-cutter`! Bug fixes, scene detection improvements, new storage backends (e.g. S3 / MinIO / R2), and documentation updates are all very welcome.

## Development Setup

1. Make sure you have Python 3.10+, `ffmpeg`, and [uv](https://docs.astral.sh/uv/) installed.
2. Fork and clone the repository:

```bash
git clone https://github.com/<your-username>/video-cutter.git
cd video-cutter
uv sync --group dev
```

## Guidelines

- Follow the Ruff lint and formatting rules configured in `pyproject.toml` (line length 100, Python 3.10+ syntax).
- Add or update `pytest` tests for all bug fixes and new features.
- Never commit credentials, private bucket names, or internal URLs in code, tests, or config templates.

Before opening a Pull Request, please ensure all checks pass:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest -v
```

## Submitting a Pull Request

1. Create a feature branch from `main` (e.g. `feat/s3-storage` or `fix/audio-sync`).
2. Write clear commit messages describing the motivation and scope of your changes.
3. Include a concise summary and verification checklist in your PR description.
