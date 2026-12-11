"""Checkpoint persistence and resume cursor helpers for migration jobs."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.models import MigrationBatch, MigrationCheckpoint


class CheckpointManager:
    """Persists last committed batch progress so paused or failed jobs resume cleanly."""

    @staticmethod
    def initialize_checkpoint(session: Session, job_id: str) -> MigrationCheckpoint:
        checkpoint = session.get(MigrationCheckpoint, job_id)
        if checkpoint is None:
            checkpoint = MigrationCheckpoint(
                job_id=job_id,
                last_completed_batch=0,
                last_customer_id=0,
                total_committed=0,
            )
            session.add(checkpoint)
            session.flush()
        return checkpoint

    @staticmethod
    def save_checkpoint(
        session: Session,
        job_id: str,
        *,
        batch_number: int,
        last_customer_id: int,
        committed_delta: int,
    ) -> MigrationCheckpoint:
        checkpoint = CheckpointManager.initialize_checkpoint(session, job_id)
        if batch_number > checkpoint.last_completed_batch:
            checkpoint.last_completed_batch = batch_number
        if last_customer_id > checkpoint.last_customer_id:
            checkpoint.last_customer_id = last_customer_id
        checkpoint.total_committed += committed_delta
        checkpoint.updated_at = datetime.now(timezone.utc)
        session.flush()
        return checkpoint

    @staticmethod
    def reset_checkpoint(session: Session, job_id: str) -> MigrationCheckpoint:
        checkpoint = CheckpointManager.initialize_checkpoint(session, job_id)
        checkpoint.last_completed_batch = 0
        checkpoint.last_customer_id = 0
        checkpoint.total_committed = 0
        checkpoint.updated_at = datetime.now(timezone.utc)
        session.flush()
        return checkpoint

    @staticmethod
    def get_checkpoint(session: Session, job_id: str) -> MigrationCheckpoint | None:
        return session.get(MigrationCheckpoint, job_id)

    @staticmethod
    def get_pending_batches(session: Session, job_id: str) -> list[MigrationBatch]:
        """Return batches not yet completed in ascending batch_number order."""
        stmt = (
            select(MigrationBatch)
            .where(
                MigrationBatch.job_id == job_id,
                MigrationBatch.status != "COMPLETED",
            )
            .order_by(MigrationBatch.batch_number.asc())
        )
        return list(session.scalars(stmt).all())
