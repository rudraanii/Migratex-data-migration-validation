"""FastAPI routes for migration reports and sign-off approval."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from src.api.dependencies import (
    get_job_manager,
    get_report_generator,
    get_signoff_manager,
    require_api_key,
)
from src.api.schemas.report_schema import (
    MigrationReportResponse,
    SignoffRequest,
    SignoffResponse,
)
from src.orchestrator.job_manager import JobManager
from src.reporting.report_generator import ReportGenerator
from src.reporting.signoff_manager import SignoffManager

router = APIRouter(tags=["reporting"])


@router.get("/migrations/{job_id}/report", response_model=MigrationReportResponse)
def get_migration_report(
    job_id: str,
    report_format: str = Query(default="json", alias="format", pattern="^(json|html)$"),
    save: bool = Query(default=False),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    generator: ReportGenerator = Depends(get_report_generator),
):
    """Retrieve a migration quality report in JSON or HTML format."""
    if save:
        require_api_key(authorization=authorization, x_api_key=x_api_key)

    try:
        summary = generator.generate_summary(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if save:
        generator.write_reports(job_id)

    if report_format == "html":
        return HTMLResponse(content=generator.render_html(summary))
    return MigrationReportResponse(**summary)


@router.post(
    "/migrations/{job_id}/signoff",
    response_model=SignoffResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key)],
)
def submit_migration_signoff(
    job_id: str,
    payload: SignoffRequest,
    signoff_manager: SignoffManager = Depends(get_signoff_manager),
) -> SignoffResponse:
    """Record an APPROVED or REJECTED sign-off decision after mandatory validation checks."""
    try:
        record = signoff_manager.submit_signoff(
            job_id,
            decision=payload.decision,
            reviewer=payload.reviewer,
            comments=payload.comments,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return SignoffResponse(**record)


@router.get("/migrations/{job_id}/signoffs", response_model=list[SignoffResponse])
def list_migration_signoffs(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
    signoff_manager: SignoffManager = Depends(get_signoff_manager),
) -> list[SignoffResponse]:
    """List sign-off history for a migration job."""
    try:
        job_manager.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [SignoffResponse(**row) for row in signoff_manager.list_signoffs(job_id)]
