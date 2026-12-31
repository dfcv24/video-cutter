#!/usr/bin/env bash
# Start the video-cutter HTTP microservice.
# Usage: ./start.sh [prod|dev]

set -euo pipefail

APP_MODE="${1:-prod}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8501}"
WORKERS="${WORKERS:-2}"
VIDEO_CUT_CONCURRENCY="${VIDEO_CUT_CONCURRENCY:-2}"
MAX_FFMPEG_PROCESSES="${MAX_FFMPEG_PROCESSES:-8}"

export APP_MODE VIDEO_CUT_CONCURRENCY MAX_FFMPEG_PROCESSES

if [ -f ".venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

echo "Starting video-cutter (mode=${APP_MODE}, host=${HOST}, port=${PORT}, workers=${WORKERS}, concurrency_per_worker=${VIDEO_CUT_CONCURRENCY})"

exec uvicorn video_cutter.api.app:app \
    --host "${HOST}" \
    --port "${PORT}" \
    --workers "${WORKERS}" \
    --log-level info
