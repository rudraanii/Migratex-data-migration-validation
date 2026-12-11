"""Structured logging utilities for MigrateX."""

from __future__ import annotations

import logging
from pathlib import Path

DEFAULT_LOG_PATH = Path("logs/migratex.log")
LEGACY_LOG_PATH = Path("logs/etl_validation.log")


class StructuredContextFilter(logging.Filter):
    """Ensure structured MigrateX fields exist on every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        for field, default in (
            ("job_id", "-"),
            ("batch_id", "-"),
            ("operation", "-"),
            ("retry_count", 0),
            ("error_details", "-"),
        ):
            if not hasattr(record, field):
                setattr(record, field, default)
        return True


def get_logger(name: str, log_file: str | Path = DEFAULT_LOG_PATH) -> logging.Logger:
    """Return a structured console-and-file logger, configured once per name."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | job=%(job_id)s | batch=%(batch_id)s | "
        "op=%(operation)s | retry=%(retry_count)s | %(message)s | error=%(error_details)s"
    )
    context_filter = StructuredContextFilter()

    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        logging.FileHandler(log_path, encoding="utf-8"),
    ]
    if log_path == DEFAULT_LOG_PATH:
        LEGACY_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(LEGACY_LOG_PATH, encoding="utf-8"))

    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(context_filter)
        logger.addHandler(handler)

    return logger


def log_migration_event(
    logger: logging.Logger,
    level: int,
    operation: str,
    message: str,
    *,
    job_id: str | None = None,
    batch_id: int | str | None = None,
    retry_count: int = 0,
    error_details: str | None = None,
) -> None:
    """Emit a structured log record with migration orchestration context."""
    formatted_batch = f"{batch_id:03d}" if isinstance(batch_id, int) else (batch_id or "-")
    logger.log(
        level,
        message,
        extra={
            "job_id": job_id or "-",
            "batch_id": formatted_batch,
            "operation": operation,
            "retry_count": retry_count,
            "error_details": error_details or "-",
        },
    )
