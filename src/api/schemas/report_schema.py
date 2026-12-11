"""Pydantic request and response models for reports and sign-off."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SignoffRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED|approved|rejected)$")
    reviewer: str = Field(..., min_length=1, max_length=128)
    comments: str | None = Field(default=None, max_length=2000)


class SignoffResponse(BaseModel):
    id: int
    job_id: str
    validation_id: int | None = None
    decision: str
    reviewer: str
    comments: str | None = None
    created_at: str | None = None


class MigrationReportResponse(BaseModel):
    job_id: str
    source_name: str
    target_name: str
    status: str
    batch_size: int
    total_records: int
    successfully_migrated: int
    failed_records_count: int
    total_batches: int
    completed_batches: int
    failed_batches: int
    retry_count: int
    error_message: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    paused_at: str | None = None
    completed_at: str | None = None
    checkpoint: dict[str, Any] | None = None
    validation_checklist: dict[str, bool]
    validation: dict[str, Any] | None = None
    batches: list[dict[str, Any]]
    failed_records: list[dict[str, Any]]
    ready_for_signoff: bool
    approval_status: str
    signoff_history: list[dict[str, Any]]
