"""FastAPI route for independent migration validation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.dependencies import get_database_manager, get_job_manager, require_api_key
from src.api.schemas.migration_schema import ValidationResponse
from src.database.connection import DatabaseManager
from src.orchestrator.job_manager import JobManager
from src.validators.migration_validator import validate_database_migration

router = APIRouter(tags=["validation"], dependencies=[Depends(require_api_key)])


@router.post("/migrations/{job_id}/validate", response_model=ValidationResponse)
def validate_migration_job(
    job_id: str,
    db_manager: DatabaseManager = Depends(get_database_manager),
    job_manager: JobManager = Depends(get_job_manager),
) -> ValidationResponse:
    """Run independent source-to-target validation checks for a migration job."""
    try:
        job_manager.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    result = validate_database_migration(db_manager, job_id=job_id, persist=True)
    return ValidationResponse(**result)
