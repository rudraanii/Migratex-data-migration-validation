"""Migration job lifecycle orchestrator: create, start, pause, resume, retry, rollback."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import threading
import time
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from src.database import source_db, target_db
from src.database.connection import DatabaseManager, get_db_manager
from src.database.models import (
    MigrationBatch,
    MigrationCheckpoint,
    MigrationFailedRecord,
    MigrationJob,
    MigrationTargetSnapshot,
)
from src.orchestrator.batch_processor import BatchProcessor, FaultInjector
from src.orchestrator.checkpoint_manager import CheckpointManager
from src.orchestrator.retry_manager import RetryManager
from src.utils.logger import get_logger, log_migration_event


class JobManager:
    """Orchestrates migration jobs, background workers, checkpoints, and failure recovery."""

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self.db_manager = db_manager or get_db_manager()
        self.checkpoint_manager = CheckpointManager()
        self.retry_manager = RetryManager()
        self.batch_processor = BatchProcessor(
            self.db_manager,
            retry_manager=self.retry_manager,
            checkpoint_manager=self.checkpoint_manager,
        )
        self.logger = get_logger(__name__)
        self._lock = threading.Lock()
        self._workers: dict[str, threading.Thread] = {}
        self._pause_events: dict[str, threading.Event] = {}
        self._active_jobs: set[str] = set()

    def _next_job_id(self, meta_session) -> str:
        existing_ids = meta_session.scalars(select(MigrationJob.job_id)).all()
        max_num = 0
        for jid in existing_ids:
            if jid.startswith("MIG-") and jid[4:].isdigit():
                max_num = max(max_num, int(jid[4:]))
        return f"MIG-{max_num + 1:03d}"

    def create_job(
        self,
        *,
        source_name: str = "legacy_db",
        target_name: str = "modern_db",
        batch_size: int = 1000,
        max_retries: int = 3,
        backoff_seconds: float = 0.05,
        config: dict[str, Any] | None = None,
    ) -> MigrationJob:
        """Create a migration job and pre-partition legacy source records into batches."""
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than 0")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")

        with self.db_manager.legacy_session() as src_sess:
            batch_ranges = source_db.get_customer_id_batches(src_sess, batch_size)
            total_records = sum(count for _, _, _, count in batch_ranges)

        job_config = dict(config or {})
        job_config["backoff_seconds"] = backoff_seconds

        job_id = ""
        with self._lock:
            for attempt in range(5):
                with self.db_manager.metadata_session() as meta:
                    job_id = self._next_job_id(meta)
                    job = MigrationJob(
                        job_id=job_id,
                        source_name=source_name,
                        target_name=target_name,
                        status="CREATED",
                        batch_size=batch_size,
                        total_records=total_records,
                        processed_records=0,
                        failed_records_count=0,
                        total_batches=len(batch_ranges),
                        completed_batches=0,
                        failed_batches=0,
                        pause_requested=False,
                        max_retries=max_retries,
                        retry_count=0,
                        config_json=json.dumps(job_config),
                    )
                    meta.add(job)
                    for batch_number, start_id, end_id, count in batch_ranges:
                        meta.add(
                            MigrationBatch(
                                job_id=job_id,
                                batch_number=batch_number,
                                start_customer_id=start_id,
                                end_customer_id=end_id,
                                record_count=count,
                                processed_count=0,
                                status="PENDING",
                            )
                        )
                    self.checkpoint_manager.initialize_checkpoint(meta, job_id)
                    try:
                        meta.commit()
                        break
                    except IntegrityError:
                        meta.rollback()
                        if attempt == 4:
                            raise

        log_migration_event(
            self.logger,
            logging.INFO,
            "job_created",
            f"Job created ({total_records} records across {len(batch_ranges)} batches, batch_size={batch_size})",
            job_id=job_id,
        )
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> MigrationJob:
        """Fetch a migration job with batches and checkpoint loaded."""
        with self.db_manager.metadata_session() as meta:
            job = meta.get(MigrationJob, job_id)
            if job is None:
                raise KeyError(f"Migration job '{job_id}' not found")
            _ = list(job.batches)
            _ = job.checkpoint
            _ = list(job.failed_records)
            _ = list(job.validations)
            _ = list(job.signoffs)
            meta.expunge_all()
            return job

    def list_jobs(self, status: str | None = None) -> list[MigrationJob]:
        """List migration jobs ordered newest first."""
        with self.db_manager.metadata_session() as meta:
            stmt = select(MigrationJob).order_by(MigrationJob.created_at.desc(), MigrationJob.job_id.desc())
            if status:
                stmt = stmt.where(MigrationJob.status == status.upper())
            jobs = list(meta.scalars(stmt).all())
            for job in jobs:
                _ = job.checkpoint
            meta.expunge_all()
            return jobs

    def _run_job_loop(
        self,
        job_id: str,
        pause_event: threading.Event,
        *,
        fault_injector: FaultInjector | None = None,
    ) -> None:
        try:
            with self.db_manager.metadata_session() as meta:
                job = meta.get(MigrationJob, job_id)
                if job is None:
                    return
                max_retries = job.max_retries
                config = json.loads(job.config_json) if job.config_json else {}
                backoff_seconds = float(config.get("backoff_seconds", 0.05))
                pending_batch_numbers = [
                    b.batch_number for b in self.checkpoint_manager.get_pending_batches(meta, job_id)
                ]

            if not pending_batch_numbers:
                with self.db_manager.metadata_session() as meta:
                    job = meta.get(MigrationJob, job_id)
                    if job is not None:
                        job.status = "COMPLETED"
                        job.completed_at = datetime.now(timezone.utc)
                        job.updated_at = datetime.now(timezone.utc)
                        meta.commit()
                log_migration_event(
                    self.logger,
                    logging.INFO,
                    "job_completed",
                    "Job completed (0 pending batches)",
                    job_id=job_id,
                )
                return

            for batch_number in pending_batch_numbers:
                # Check pause signal before starting the next atomic batch
                with self.db_manager.metadata_session() as meta:
                    job = meta.get(MigrationJob, job_id)
                    pause_requested = pause_event.is_set() or (job is not None and job.pause_requested)

                if pause_requested:
                    with self.db_manager.metadata_session() as meta:
                        job = meta.get(MigrationJob, job_id)
                        if job is not None:
                            job.status = "PAUSED"
                            job.paused_at = datetime.now(timezone.utc)
                            job.updated_at = datetime.now(timezone.utc)
                            meta.commit()
                    log_migration_event(
                        self.logger,
                        logging.INFO,
                        "job_paused",
                        f"Job paused cleanly before batch {batch_number:03d}",
                        job_id=job_id,
                        batch_id=batch_number,
                    )
                    return

                result = self.batch_processor.process_batch(
                    job_id,
                    batch_number,
                    max_retries=max_retries,
                    backoff_seconds=backoff_seconds,
                    fault_injector=fault_injector,
                )
                if result.status == "FAILED":
                    with self.db_manager.metadata_session() as meta:
                        job = meta.get(MigrationJob, job_id)
                        if job is not None:
                            job.status = "FAILED"
                            job.updated_at = datetime.now(timezone.utc)
                            meta.commit()
                    log_migration_event(
                        self.logger,
                        logging.ERROR,
                        "job_failed",
                        f"Job halted due to batch {batch_number:03d} failure",
                        job_id=job_id,
                        batch_id=batch_number,
                        retry_count=result.retry_count,
                        error_details=result.error_message,
                    )
                    return

            # Re-check whether a pause happened right as the final batch finished
            with self.db_manager.metadata_session() as meta:
                job = meta.get(MigrationJob, job_id)
                if job is not None:
                    remaining = len(self.checkpoint_manager.get_pending_batches(meta, job_id))
                    if remaining == 0:
                        job.status = "COMPLETED"
                        job.pause_requested = False
                        job.completed_at = datetime.now(timezone.utc)
                    elif pause_event.is_set() or job.pause_requested:
                        job.status = "PAUSED"
                        job.paused_at = datetime.now(timezone.utc)
                    job.updated_at = datetime.now(timezone.utc)
                    meta.commit()

            log_migration_event(
                self.logger,
                logging.INFO,
                "job_completed",
                "Migration job completed all batches successfully",
                job_id=job_id,
            )
        except Exception as exc:
            with self.db_manager.metadata_session() as meta:
                job = meta.get(MigrationJob, job_id)
                if job is not None and job.status == "RUNNING":
                    job.status = "FAILED"
                    job.error_message = f"Unexpected worker error: {exc}"
                    job.updated_at = datetime.now(timezone.utc)
                    meta.commit()
            log_migration_event(
                self.logger,
                logging.ERROR,
                "job_worker_crashed",
                "Worker raised unhandled exception",
                job_id=job_id,
                error_details=str(exc),
            )
        finally:
            with self._lock:
                self._active_jobs.discard(job_id)

    def _launch_worker(
        self,
        job_id: str,
        *,
        background: bool = True,
        fault_injector: FaultInjector | None = None,
    ) -> MigrationJob:
        with self._lock:
            existing = self._workers.get(job_id)
            if job_id in self._active_jobs or (existing is not None and existing.is_alive()):
                raise ValueError(f"Migration job '{job_id}' is already running")

            now = datetime.now(timezone.utc)
            with self.db_manager.metadata_session() as meta:
                claim_stmt = (
                    update(MigrationJob)
                    .where(
                        MigrationJob.job_id == job_id,
                        MigrationJob.status.in_(["CREATED", "PAUSED", "FAILED"]),
                    )
                    .values(
                        status="RUNNING",
                        pause_requested=False,
                        error_message=None,
                        started_at=func.coalesce(MigrationJob.started_at, now),
                        updated_at=now,
                    )
                )
                result = meta.execute(claim_stmt)
                meta.commit()
                if result.rowcount != 1:
                    existing_job = meta.get(MigrationJob, job_id)
                    if existing_job is None:
                        raise KeyError(f"Migration job '{job_id}' not found")
                    if existing_job.status == "RUNNING":
                        raise ValueError(f"Migration job '{job_id}' is already running")
                    raise ValueError(
                        f"Migration job '{job_id}' cannot start from status '{existing_job.status}'"
                    )

            pause_event = threading.Event()
            self._pause_events[job_id] = pause_event
            self._active_jobs.add(job_id)

            if background:
                thread = threading.Thread(
                    target=self._run_job_loop,
                    args=(job_id, pause_event),
                    kwargs={"fault_injector": fault_injector},
                    name=f"migratex-worker-{job_id}",
                    daemon=True,
                )
                self._workers[job_id] = thread
                thread.start()

        if not background:
            self._run_job_loop(job_id, pause_event, fault_injector=fault_injector)
        return self.get_job(job_id)

    def start_job(
        self,
        job_id: str,
        *,
        background: bool = True,
        fault_injector: FaultInjector | None = None,
    ) -> MigrationJob:
        """Start a CREATED migration job (or resume if paused/failed)."""
        job = self.get_job(job_id)
        if job.status == "COMPLETED":
            raise ValueError(f"Migration job '{job_id}' is already COMPLETED")
        if job.status == "ROLLED_BACK":
            raise ValueError(f"Migration job '{job_id}' was ROLLED_BACK; create a new job to migrate again")

        log_migration_event(
            self.logger,
            logging.INFO,
            "job_start",
            f"Starting migration job (background={background})",
            job_id=job_id,
        )
        return self._launch_worker(job_id, background=background, fault_injector=fault_injector)

    def pause_job(self, job_id: str, *, wait: bool = False, timeout: float = 10.0) -> MigrationJob:
        """Request pause for a running job or directly pause a created job."""
        with self._lock:
            pause_event = self._pause_events.get(job_id)
            worker = self._workers.get(job_id)
        if pause_event is not None:
            pause_event.set()

        with self.db_manager.metadata_session() as meta:
            job = meta.get(MigrationJob, job_id)
            if job is None:
                raise KeyError(f"Migration job '{job_id}' not found")
            if job.status in ("COMPLETED", "ROLLED_BACK"):
                raise ValueError(f"Cannot pause job '{job_id}' in status {job.status}")
            job.pause_requested = True
            if job.status == "CREATED" or (
                job.status == "RUNNING"
                and job_id not in self._active_jobs
                and (worker is None or not worker.is_alive())
            ):
                job.status = "PAUSED"
                job.paused_at = datetime.now(timezone.utc)
            job.updated_at = datetime.now(timezone.utc)
            meta.commit()

        log_migration_event(
            self.logger,
            logging.INFO,
            "job_pause_requested",
            "Pause requested for migration job",
            job_id=job_id,
        )

        if wait and worker is not None and worker.is_alive():
            worker.join(timeout=timeout)
        return self.get_job(job_id)

    def resume_job(
        self,
        job_id: str,
        *,
        background: bool = True,
        fault_injector: FaultInjector | None = None,
    ) -> MigrationJob:
        """Resume a PAUSED or FAILED job from its last committed checkpoint."""
        job = self.get_job(job_id)
        if job.status not in ("PAUSED", "FAILED", "CREATED"):
            raise ValueError(f"Job '{job_id}' in status '{job.status}' cannot be resumed")

        log_migration_event(
            self.logger,
            logging.INFO,
            "job_resume",
            f"Resuming migration job from checkpoint (previous status={job.status})",
            job_id=job_id,
        )
        return self._launch_worker(job_id, background=background, fault_injector=fault_injector)

    def retry_failed_batches(
        self,
        job_id: str,
        *,
        background: bool = True,
        fault_injector: FaultInjector | None = None,
    ) -> MigrationJob:
        """Reset FAILED batches to PENDING and re-run them."""
        with self._lock:
            existing = self._workers.get(job_id)
            if job_id in self._active_jobs or (existing is not None and existing.is_alive()):
                raise ValueError(f"Migration job '{job_id}' is already running")

            with self.db_manager.metadata_session() as meta:
                job = meta.get(MigrationJob, job_id)
                if job is None:
                    raise KeyError(f"Migration job '{job_id}' not found")
                if job.status == "RUNNING":
                    raise ValueError(f"Migration job '{job_id}' is already running")
                failed_batches = meta.query(MigrationBatch).filter_by(job_id=job_id, status="FAILED").all()
                if not failed_batches and job.status != "FAILED":
                    raise ValueError(f"Job '{job_id}' has no failed batches to retry")
                for batch in failed_batches:
                    batch.status = "PENDING"
                    batch.error_message = None
                    batch.error_type = None
                job.failed_batches = 0
                job.error_message = None
                job.updated_at = datetime.now(timezone.utc)
                meta.commit()

        log_migration_event(
            self.logger,
            logging.INFO,
            "job_retry",
            "Retrying failed batches",
            job_id=job_id,
        )
        return self._launch_worker(job_id, background=background, fault_injector=fault_injector)

    def rollback_job(self, job_id: str, *, worker_join_timeout: float = 10.0) -> dict[str, Any]:
        """Roll back migrated target rows safely, refusing if worker stays alive."""
        with self._lock:
            pause_event = self._pause_events.get(job_id)
            worker = self._workers.get(job_id)
            inline_active = job_id in self._active_jobs and (worker is None or not worker.is_alive())
        if pause_event is not None:
            pause_event.set()
        if worker is not None and worker.is_alive():
            worker.join(timeout=worker_join_timeout)
            if worker.is_alive():
                raise ValueError(f"Cannot rollback job '{job_id}': migration worker is still alive")
        elif inline_active:
            raise ValueError(f"Cannot rollback job '{job_id}': migration worker is still alive")

        with self.db_manager.metadata_session() as meta:
            job = meta.get(MigrationJob, job_id)
            if job is None:
                raise KeyError(f"Migration job '{job_id}' not found")
            snapshot_rows = [
                {
                    "table_name": s.table_name,
                    "record_id": s.record_id,
                    "old_row_json": s.old_row_json,
                }
                for s in meta.scalars(
                    select(MigrationTargetSnapshot).where(MigrationTargetSnapshot.job_id == job_id)
                ).all()
            ]

        with self.db_manager.modern_session() as tgt_sess:
            rollback_counts = target_db.rollback_job_records(tgt_sess, job_id, snapshots=snapshot_rows)

        with self.db_manager.metadata_session() as meta:
            job = meta.get(MigrationJob, job_id)
            assert job is not None
            for batch in meta.query(MigrationBatch).filter_by(job_id=job_id).all():
                if batch.status in ("COMPLETED", "FAILED", "RUNNING"):
                    batch.status = "ROLLED_BACK"
                    batch.processed_count = 0
            meta.query(MigrationFailedRecord).filter_by(job_id=job_id, resolved=False).update(
                {"resolved": True}
            )
            self.checkpoint_manager.reset_checkpoint(meta, job_id)
            job.status = "ROLLED_BACK"
            job.processed_records = 0
            job.completed_batches = 0
            job.failed_batches = 0
            job.failed_records_count = 0
            job.pause_requested = False
            job.updated_at = datetime.now(timezone.utc)
            meta.commit()

        log_migration_event(
            self.logger,
            logging.WARNING,
            "job_rollback",
            (
                f"Rolled back migration job "
                f"(deleted={rollback_counts['deleted_customers']} customers/{rollback_counts['deleted_accounts']} accounts, "
                f"restored={rollback_counts['restored_customers']} customers/{rollback_counts['restored_accounts']} accounts)"
            ),
            job_id=job_id,
        )
        return {"job_id": job_id, "status": "ROLLED_BACK", **rollback_counts}

    def detect_failed_jobs(self) -> list[MigrationJob]:
        """Detect jobs marked FAILED or stale RUNNING jobs whose worker died."""
        failed_jobs: list[MigrationJob] = []
        with self._lock:
            live_workers = {jid for jid, t in self._workers.items() if t.is_alive()} | set(self._active_jobs)

        with self.db_manager.metadata_session() as meta:
            candidates = list(
                meta.scalars(
                    select(MigrationJob).where(MigrationJob.status.in_(["FAILED", "RUNNING"]))
                ).all()
            )
            for job in candidates:
                if job.status == "FAILED":
                    _ = job.checkpoint
                    failed_jobs.append(job)
                elif job.status == "RUNNING" and job.job_id not in live_workers:
                    # Stale RUNNING job without a live worker -> mark FAILED and recover stuck batches
                    job.status = "FAILED"
                    job.error_message = job.error_message or "Worker terminated unexpectedly while RUNNING"
                    job.updated_at = datetime.now(timezone.utc)
                    for batch in meta.query(MigrationBatch).filter_by(job_id=job.job_id, status="RUNNING").all():
                        batch.status = "FAILED"
                        batch.error_message = batch.error_message or "Worker terminated unexpectedly"
                    meta.commit()
                    _ = job.checkpoint
                    failed_jobs.append(job)
            meta.expunge_all()
        return failed_jobs

    def wait_for_job(self, job_id: str, timeout: float = 30.0) -> MigrationJob:
        """Wait for an active background worker thread to finish and return latest job state."""
        with self._lock:
            worker = self._workers.get(job_id)
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout)
        return self.get_job(job_id)

    def shutdown(self, timeout: float = 10.0) -> None:
        """Signal active worker threads to pause cleanly and wait up to timeout seconds."""
        with self._lock:
            pause_events = list(self._pause_events.values())
            active_workers = [
                (jid, thread)
                for jid, thread in self._workers.items()
                if thread.is_alive()
            ]

        for event in pause_events:
            event.set()

        if not active_workers:
            return

        deadline = time.monotonic() + max(0.0, timeout)
        for job_id, thread in active_workers:
            remaining = max(0.0, deadline - time.monotonic())
            if remaining > 0:
                thread.join(timeout=remaining)
            if thread.is_alive():
                log_migration_event(
                    self.logger,
                    logging.WARNING,
                    "worker_shutdown_timeout",
                    "Worker thread did not finish before shutdown timeout",
                    job_id=job_id,
                )
