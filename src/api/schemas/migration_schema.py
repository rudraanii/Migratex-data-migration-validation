"""Pydantic request and response models for migration jobs and controls."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SeedSourceRequest(BaseModel):
    mode: str = Field(default="csv", pattern="^(csv|synthetic)$")
    csv_path: str = Field(default="data/source/customers_source.csv")
    synthetic_count: int = Field(default=1000, ge=1, le=500000)
    clear_existing: bool = Field(default=True)


class SeedSourceResponse(BaseModel):
    seeded_customers: int
    total_legacy_customers: int
    total_legacy_accounts: int


class CreateMigrationRequest(BaseModel):
    source: str = Field(default="legacy_db", min_length=1, max_length=128)
    target: str = Field(default="modern_db", min_length=1, max_length=128)
    batch_size: int = Field(default=1000, ge=1, le=100000)
    max_retries: int = Field(default=3, ge=0, le=20)
    backoff_seconds: float = Field(default=0.05, ge=0.0, le=60.0)


class BatchStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_number: int
    start_customer_id: int
    end_customer_id: int
    record_count: int
    processed_count: int
    status: str
    retry_count: int
    duration_ms: float | None = None
    error_type: str | None = None
    error_message: str | None = None


class CheckpointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    last_completed_batch: int
    last_customer_id: int
    total_committed: int
    updated_at: datetime | None = None


class MigrationJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: str
    source_name: str
    target_name: str
    status: str
    batch_size: int
    total_records: int
    processed_records: int
    failed_records_count: int
    total_batches: int
    completed_batches: int
    failed_batches: int
    pause_requested: bool
    max_retries: int
    retry_count: int
    error_message: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    paused_at: datetime | None = None
    completed_at: datetime | None = None
    checkpoint: CheckpointResponse | None = None


class MigrationJobDetailResponse(MigrationJobResponse):
    batches: list[BatchStatusResponse] = Field(default_factory=list)


class RollbackResponse(BaseModel):
    job_id: str
    status: str
    deleted_accounts: int
    deleted_customers: int
    restored_accounts: int = 0
    restored_customers: int = 0


class ValidationResponse(BaseModel):
    validation_id: int | None = None
    status: str
    source_count: int
    target_count: int
    accounts_source_count: int = 0
    accounts_target_count: int = 0
    missing_count: int
    extra_count: int
    missing_account_count: int = 0
    extra_account_count: int = 0
    duplicate_count: int
    schema_mismatches: int
    transformation_mismatches: int
    aggregate_mismatches: int
    referential_integrity_errors: int
    checksum_mismatches: int = 0
    data_quality_errors: int
    checks: dict[str, bool]
    details: dict[str, Any]
    validated_at: str
