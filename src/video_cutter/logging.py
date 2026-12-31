"""Logging configuration with task_id context propagation."""

from __future__ import annotations

import logging
import os
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler

current_task_id: ContextVar[str] = ContextVar("task_id", default="")

_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class TaskIdFilter(logging.Filter):
    """Inject the current task_id ContextVar into every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        task_id = current_task_id.get()
        record.task_id = task_id if task_id else "-"
        return True


def setup_logger(
    name: str = "video_cutter",
    *,
    log_level: str | None = None,
    log_dir: str | None = None,
    enable_console: bool = True,
    max_file_size_mb: int = 10,
    backup_count: int = 5,
) -> logging.Logger:
    """Configure and return a logger with optional rotating file output.

    By default logs are written to stderr (friendly to CLI and Docker).
    When ``log_dir`` or the ``LOG_DIR`` environment variable is set, a rotating
    file handler is attached as well.
    """
    resolved_level_name = (log_level or os.getenv("LOG_LEVEL") or "INFO").upper()
    resolved_level = _LEVEL_MAP.get(resolved_level_name, logging.INFO)
    resolved_log_dir = log_dir if log_dir is not None else (os.getenv("LOG_DIR") or None)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if logger.handlers:
        logger.handlers.clear()

    task_filter = TaskIdFilter()

    if enable_console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(resolved_level)
        console_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - [%(task_id)s] - %(message)s"
            )
        )
        console_handler.addFilter(task_filter)
        logger.addHandler(console_handler)

    if resolved_log_dir:
        os.makedirs(resolved_log_dir, exist_ok=True)
        log_file = os.path.join(resolved_log_dir, f"{name}.log")
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_file_size_mb * 1024 * 1024,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setLevel(resolved_level)
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - [%(task_id)s] - "
                "%(funcName)s:%(lineno)d - %(message)s"
            )
        )
        file_handler.addFilter(task_filter)
        logger.addHandler(file_handler)

    return logger
