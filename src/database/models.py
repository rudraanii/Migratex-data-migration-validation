"""SQLAlchemy ORM models for legacy source, modern target, and migration metadata DBs."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class LegacyBase(DeclarativeBase):
    """Declarative base for legacy source database tables."""


class ModernBase(DeclarativeBase):
    """Declarative base for modern target database tables."""


class MetadataBase(DeclarativeBase):
    """Declarative base for MigrateX orchestration, validation, and sign-off tables."""


# ---------------------------------------------------------------------------
# Legacy Source Database Models
# ---------------------------------------------------------------------------


class LegacyCustomer(LegacyBase):
    """Legacy customer record schema intentionally differing from modern target."""

    __tablename__ = "legacy_customers"

    customer_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    first_name: Mapped[str] = mapped_column(String(120), nullable=False)
    last_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email_address: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(64), nullable=False)
    date_of_birth: Mapped[str] = mapped_column(String(32), nullable=False)
    country_code: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_status: Mapped[str] = mapped_column(String(32), nullable=False)
    registration_date: Mapped[str] = mapped_column(String(32), nullable=False)
    total_orders: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_spent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    accounts: Mapped[list[LegacyAccount]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class LegacyAccount(LegacyBase):
    """Legacy customer account linked via foreign key to legacy_customers."""

    __tablename__ = "legacy_accounts"

    account_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("legacy_customers.customer_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)
    balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    account_status: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_date: Mapped[str] = mapped_column(String(32), nullable=False)

    customer: Mapped[LegacyCustomer] = relationship(back_populates="accounts")


# ---------------------------------------------------------------------------
# Modern Target Database Models
# ---------------------------------------------------------------------------


class ModernCustomer(ModernBase):
    """Modern CRM customer schema."""

    __tablename__ = "modern_customers"

    customer_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(64), nullable=False)
    birth_date: Mapped[str] = mapped_column(String(32), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    registration_date: Mapped[str] = mapped_column(String(32), nullable=False)
    total_orders: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_spent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    customer_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    migrated_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    accounts: Mapped[list[ModernAccount]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class ModernAccount(ModernBase):
    """Modern customer account table enforcing referential integrity."""

    __tablename__ = "modern_accounts"

    account_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("modern_customers.customer_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    account_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)
    balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_date: Mapped[str] = mapped_column(String(32), nullable=False)
    migrated_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    customer: Mapped[ModernCustomer] = relationship(back_populates="accounts")


# ---------------------------------------------------------------------------
# Migration Orchestration & QA Metadata Models
# ---------------------------------------------------------------------------


class MigrationJob(MetadataBase):
    """Tracks overall migration job state, progress, and retry/pause controls."""

    __tablename__ = "migration_jobs"

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_name: Mapped[str] = mapped_column(String(128), nullable=False, default="legacy_db")
    target_name: Mapped[str] = mapped_column(String(128), nullable=False, default="modern_db")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="CREATED", index=True)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    total_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_records_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_batches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_batches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_batches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pause_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    batches: Mapped[list[MigrationBatch]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="MigrationBatch.batch_number",
    )
    checkpoint: Mapped[MigrationCheckpoint | None] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        uselist=False,
    )
    failed_records: Mapped[list[MigrationFailedRecord]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
    )
    validations: Mapped[list[MigrationValidation]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="MigrationValidation.validated_at",
    )
    signoffs: Mapped[list[MigrationSignoff]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="MigrationSignoff.created_at",
    )
    snapshots: Mapped[list[MigrationTargetSnapshot]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
    )


class MigrationBatch(MetadataBase):
    """Per-batch status and execution metrics."""

    __tablename__ = "migration_batches"
    __table_args__ = (UniqueConstraint("job_id", "batch_number", name="uq_job_batch_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_customer_id: Mapped[int] = mapped_column(Integer, nullable=False)
    end_customer_id: Mapped[int] = mapped_column(Integer, nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped[MigrationJob] = relationship(back_populates="batches")


class MigrationCheckpoint(MetadataBase):
    """Tracks last successfully committed batch and customer cursor for recovery."""

    __tablename__ = "migration_checkpoints"

    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        primary_key=True,
    )
    last_completed_batch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_customer_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_committed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    job: Mapped[MigrationJob] = relationship(back_populates="checkpoint")


class MigrationFailedRecord(MetadataBase):
    """Stores failed record diagnostics for troubleshooting and retry auditing."""

    __tablename__ = "migration_failed_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_number: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_type: Mapped[str] = mapped_column(String(128), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    recoverable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    job: Mapped[MigrationJob] = relationship(back_populates="failed_records")


class MigrationValidation(MetadataBase):
    """Persists independent validation engine results for a migration job."""

    __tablename__ = "migration_validations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    target_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schema_mismatches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    transformation_mismatches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    aggregate_mismatches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    referential_integrity_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    validated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    job: Mapped[MigrationJob] = relationship(back_populates="validations")


class MigrationSignoff(MetadataBase):
    """Audit trail of migration sign-off decisions."""

    __tablename__ = "migration_signoffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    validation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(128), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    job: Mapped[MigrationJob] = relationship(back_populates="signoffs")


class MigrationTargetSnapshot(MetadataBase):
    """Stores pre-existing target row values before overwrite so rollback restores them safely."""

    __tablename__ = "migration_target_snapshots"
    __table_args__ = (
        UniqueConstraint("job_id", "table_name", "record_id", name="uq_snapshot_job_table_record"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("migration_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    record_id: Mapped[int] = mapped_column(Integer, nullable=False)
    old_row_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    job: Mapped[MigrationJob] = relationship(back_populates="snapshots")
