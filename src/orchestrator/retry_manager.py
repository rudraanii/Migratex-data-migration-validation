"""Error classification and bounded retry policies for migration batches."""

from __future__ import annotations

from dataclasses import dataclass
import time

from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError, SQLAlchemyError


class RecoverableMigrationError(Exception):
    """Transient failure (e.g., DB timeout, lock contention) eligible for retry."""


class NonRecoverableMigrationError(Exception):
    """Permanent failure (e.g., schema mismatch, constraint error) that should not auto-retry."""


_NON_RECOVERABLE_SQL_MARKERS = (
    "no such table",
    "no such column",
    "syntax error",
    "unique constraint",
    "foreign key constraint",
    "not null constraint",
)


def is_recoverable_error(exc: Exception) -> bool:
    """Classify whether an exception represents a transient recoverable failure."""
    if isinstance(exc, RecoverableMigrationError):
        return True
    if isinstance(exc, (NonRecoverableMigrationError, IntegrityError, ProgrammingError, ValueError, TypeError)):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return True
    if isinstance(exc, OperationalError):
        message = str(exc).lower()
        return not any(marker in message for marker in _NON_RECOVERABLE_SQL_MARKERS)
    if isinstance(exc, SQLAlchemyError):
        message = str(exc).lower()
        return "timeout" in message or "locked" in message or "connection" in message
    return False


@dataclass(frozen=True)
class RetryPolicy:
    """Configures retry count and exponential backoff timing."""

    max_retries: int = 3
    backoff_seconds: float = 0.05
    backoff_multiplier: float = 2.0


class RetryManager:
    """Evaluates retry eligibility and waits between recoverable batch attempts."""

    def __init__(self, policy: RetryPolicy | None = None) -> None:
        self.policy = policy or RetryPolicy()

    def can_retry(self, attempt: int, exc: Exception, *, max_retries: int | None = None) -> bool:
        """Return True if attempt is within budget and exception is recoverable."""
        budget = self.policy.max_retries if max_retries is None else max_retries
        return attempt < budget and is_recoverable_error(exc)

    def delay_for_attempt(self, attempt: int, *, base_delay: float | None = None) -> float:
        """Compute exponential backoff delay in seconds for a 0-indexed failed attempt."""
        initial = self.policy.backoff_seconds if base_delay is None else base_delay
        if initial <= 0:
            return 0.0
        return initial * (self.policy.backoff_multiplier ** attempt)

    def wait_before_retry(self, attempt: int, *, base_delay: float | None = None) -> float:
        """Sleep for the computed backoff duration and return seconds slept."""
        delay = self.delay_for_attempt(attempt, base_delay=base_delay)
        if delay > 0:
            time.sleep(delay)
        return delay
