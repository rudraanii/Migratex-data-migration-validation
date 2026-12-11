"""Migration job creation, orchestration, and source seeding routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.dependencies import get_database_manager, get_job_manager
from src.api.schemas.migration_schema import (
    CreateMigrationRequest,
    MigrationJobDetailResponse,
    MigrationJobResponse,
    RollbackResponse,
    SeedSourceRequest,
    SeedSourceResponse,
)
from src.database import source_db
from src.database.connection import DatabaseManager
from src.orchestrator.job_manager import JobManager

router = APIRouter(tags=["migrations"])


@router.post("/sources/seed", response_model=SeedSourceResponse, status_code=status.HTTP_200_OK)
def seed_source_database(
    payload: SeedSourceRequest,
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> SeedSourceResponse:
    """Populate legacy_db from CSV or deterministic synthetic customer/account records."""
    with db_manager.legacy_session() as src_sess:
        if payload.mode == "csv":
            csv_file = Path(payload.csv_path)
            if not csv_file.exists():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Source CSV file not found: {csv_file}",
                )
            seeded = source_db.seed_from_csv(
                src_sess, csv_file, generate_accounts=True, clear_existing=payload.clear_existing
            )
        else:
            seeded = source_db.seed_synthetic_customers(
                src_sess,
                payload.synthetic_count,
                generate_accounts=True,
                clear_existing=payload.clear_existing,
            )
        total_customers = source_db.count_customers(src_sess)
        total_accounts = source_db.count_accounts(src_sess)
    return SeedSourceResponse(
        seeded_customers=seeded,
        total_legacy_customers=total_customers,
        total_legacy_accounts=total_accounts,
    )


@router.post("/migrations", response_model=MigrationJobResponse, status_code=status.HTTP_201_CREATED)
def create_migration_job(
    payload: CreateMigrationRequest,
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobResponse:
    """Create a new migration job and partition source records into batches."""
    try:
        job = job_manager.create_job(
            source_name=payload.source,
            target_name=payload.target,
            batch_size=payload.batch_size,
            max_retries=payload.max_retries,
            backoff_seconds=payload.backoff_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return MigrationJobResponse.model_validate(job)


@router.get("/migrations", response_model=list[MigrationJobResponse])
def list_migration_jobs(
    job_status: str | None = Query(default=None, alias="status"),
    job_manager: JobManager = Depends(get_job_manager),
) -> list[MigrationJobResponse]:
    """List migration jobs, optionally filtered by status."""
    jobs = job_manager.list_jobs(status=job_status)
    return [MigrationJobResponse.model_validate(j) for j in jobs]


@router.get("/migrations/failed", response_model=list[MigrationJobResponse])
def list_failed_jobs(
    job_manager: JobManager = Depends(get_job_manager),
) -> list[MigrationJobResponse]:
    """Detect and return failed or orphaned migration jobs."""
    jobs = job_manager.detect_failed_jobs()
    return [MigrationJobResponse.model_validate(j) for j in jobs]


@router.get("/migrations/{job_id}", response_model=MigrationJobDetailResponse)
def get_migration_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobDetailResponse:
    """Retrieve full migration job status, checkpoint, and batch breakdown."""
    try:
        job = job_manager.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return MigrationJobDetailResponse.model_validate(job)


@router.post("/migrations/{job_id}/start", response_model=MigrationJobResponse)
def start_migration_job(
    job_id: str,
    background: bool = Query(default=True),
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobResponse:
    """Start executing a migration job (background worker by default)."""
    try:
        job = job_manager.start_job(job_id, background=background)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return MigrationJobResponse.model_validate(job)


@router.post("/migrations/{job_id}/pause", response_model=MigrationJobResponse)
def pause_migration_job(
    job_id: str,
    wait: bool = Query(default=False),
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobResponse:
    """Request clean pause of a running or created migration job."""
    try:
        job = job_manager.pause_job(job_id, wait=wait)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return MigrationJobResponse.model_validate(job)


@router.post("/migrations/{job_id}/resume", response_model=MigrationJobResponse)
def resume_migration_job(
    job_id: str,
    background: bool = Query(default=True),
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobResponse:
    """Resume a paused or failed migration job from its last committed checkpoint."""
    try:
        job = job_manager.resume_job(job_id, background=background)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return MigrationJobResponse.model_validate(job)


@router.post("/migrations/{job_id}/retry", response_model=MigrationJobResponse)
def retry_migration_job(
    job_id: str,
    background: bool = Query(default=True),
    job_manager: JobManager = Depends(get_job_manager),
) -> MigrationJobResponse:
    """Retry failed batches for a migration job."""
    try:
        job = job_manager.retry_failed_batches(job_id, background=background)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return MigrationJobResponse.model_validate(job)


@router.post("/migrations/{job_id}/rollback", response_model=RollbackResponse)
def rollback_migration_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> RollbackResponse:
    """Roll back migrated target records associated with a migration job."""
    try:
        result = job_manager.rollback_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return RollbackResponse(**result)
