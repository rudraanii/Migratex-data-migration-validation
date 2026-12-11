"""Structured logging utilities for MigrateX."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path

DEFAULT_LOG_PATH = Path("logs/migratex.log")
LEGACY_LOG_PATH = Path("logs/etl_validation.log")


def _file_logging_enabled() -> bool:
    return os.getenv("MIGRATEX_LOG_TO_FILE", "true").strip().lower() not in {"0", "false", "no", "off"}


def _build_rotating_handler(path: Path, max_bytes: int, backup_count: int) -> logging.Handler:
    path.parent.mkdir(parents=True, exist_ok=True)
    return RotatingFileHandler(
        path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )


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

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | job=%(job_id)s | batch=%(batch_id)s | "
        "op=%(operation)s | retry=%(retry_count)s | %(message)s | error=%(error_details)s"
    )
    context_filter = StructuredContextFilter()

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if _file_logging_enabled():
        max_bytes = int(os.getenv("MIGRATEX_LOG_MAX_BYTES", str(10 * 1024 * 1024)))
        backup_count = int(os.getenv("MIGRATEX_LOG_BACKUP_COUNT", "5"))
        file_targets = [log_path]
        if log_path == DEFAULT_LOG_PATH:
            file_targets.append(LEGACY_LOG_PATH)
        for target in file_targets:
            try:
                handlers.append(_build_rotating_handler(target, max_bytes, backup_count))
            except OSError as exc:
                handlers[0].setFormatter(formatter)
                handlers[0].addFilter(context_filter)
                logger.addHandler(handlers[0])
                logger.warning("File logging disabled for %s: %s", target, exc)
                return logger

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
