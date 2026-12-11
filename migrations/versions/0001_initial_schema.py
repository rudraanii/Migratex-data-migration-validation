"""Initial MigrateX legacy, modern, and metadata schemas.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-11
"""

from __future__ import annotations

from alembic import context, op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def _current_target() -> str:
    return context.get_tag_argument() or "all"


def _upgrade_legacy() -> None:
    op.create_table(
        "legacy_customers",
        sa.Column("customer_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("first_name", sa.String(length=120), nullable=False),
        sa.Column("last_name", sa.String(length=120), nullable=False),
        sa.Column("email_address", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=64), nullable=False),
        sa.Column("date_of_birth", sa.String(length=32), nullable=False),
        sa.Column("country_code", sa.String(length=64), nullable=False),
        sa.Column("customer_status", sa.String(length=32), nullable=False),
        sa.Column("registration_date", sa.String(length=32), nullable=False),
        sa.Column("total_orders", sa.Integer(), nullable=False),
        sa.Column("total_spent", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("customer_id"),
    )
    op.create_index("ix_legacy_customers_email_address", "legacy_customers", ["email_address"])

    op.create_table(
        "legacy_accounts",
        sa.Column("account_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("account_number", sa.String(length=64), nullable=False),
        sa.Column("account_type", sa.String(length=32), nullable=False),
        sa.Column("balance", sa.Float(), nullable=False),
        sa.Column("account_status", sa.String(length=32), nullable=False),
        sa.Column("opened_date", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["legacy_customers.customer_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
        sa.UniqueConstraint("account_number"),
    )
    op.create_index("ix_legacy_accounts_customer_id", "legacy_accounts", ["customer_id"])


def _upgrade_modern() -> None:
    op.create_table(
        "modern_customers",
        sa.Column("customer_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=64), nullable=False),
        sa.Column("birth_date", sa.String(length=32), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("registration_date", sa.String(length=32), nullable=False),
        sa.Column("total_orders", sa.Integer(), nullable=False),
        sa.Column("total_spent", sa.Float(), nullable=False),
        sa.Column("customer_tier", sa.String(length=32), nullable=False),
        sa.Column("migrated_job_id", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("customer_id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_modern_customers_email", "modern_customers", ["email"])
    op.create_index("ix_modern_customers_migrated_job_id", "modern_customers", ["migrated_job_id"])

    op.create_table(
        "modern_accounts",
        sa.Column("account_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("account_number", sa.String(length=64), nullable=False),
        sa.Column("account_type", sa.String(length=32), nullable=False),
        sa.Column("balance", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("opened_date", sa.String(length=32), nullable=False),
        sa.Column("migrated_job_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["customer_id"], ["modern_customers.customer_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("account_id"),
        sa.UniqueConstraint("account_number"),
    )
    op.create_index("ix_modern_accounts_customer_id", "modern_accounts", ["customer_id"])
    op.create_index("ix_modern_accounts_migrated_job_id", "modern_accounts", ["migrated_job_id"])


def _upgrade_metadata() -> None:
    op.create_table(
        "migration_jobs",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("target_name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("total_records", sa.Integer(), nullable=False),
        sa.Column("processed_records", sa.Integer(), nullable=False),
        sa.Column("failed_records_count", sa.Integer(), nullable=False),
        sa.Column("total_batches", sa.Integer(), nullable=False),
        sa.Column("completed_batches", sa.Integer(), nullable=False),
        sa.Column("failed_batches", sa.Integer(), nullable=False),
        sa.Column("pause_requested", sa.Boolean(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("config_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_migration_jobs_status", "migration_jobs", ["status"])

    op.create_table(
        "migration_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("batch_number", sa.Integer(), nullable=False),
        sa.Column("start_customer_id", sa.Integer(), nullable=False),
        sa.Column("end_customer_id", sa.Integer(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("processed_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("error_type", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "batch_number", name="uq_job_batch_number"),
    )
    op.create_index("ix_migration_batches_job_id", "migration_batches", ["job_id"])
    op.create_index("ix_migration_batches_status", "migration_batches", ["status"])

    op.create_table(
        "migration_checkpoints",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("last_completed_batch", sa.Integer(), nullable=False),
        sa.Column("last_customer_id", sa.Integer(), nullable=False),
        sa.Column("total_committed", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id"),
    )

    op.create_table(
        "migration_failed_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("batch_number", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("error_type", sa.String(length=128), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("recoverable", sa.Boolean(), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_migration_failed_records_job_id", "migration_failed_records", ["job_id"])

    op.create_table(
        "migration_validations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("source_count", sa.Integer(), nullable=False),
        sa.Column("target_count", sa.Integer(), nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        sa.Column("extra_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.Column("schema_mismatches", sa.Integer(), nullable=False),
        sa.Column("transformation_mismatches", sa.Integer(), nullable=False),
        sa.Column("aggregate_mismatches", sa.Integer(), nullable=False),
        sa.Column("referential_integrity_errors", sa.Integer(), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_migration_validations_job_id", "migration_validations", ["job_id"])

    op.create_table(
        "migration_signoffs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("validation_id", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("reviewer", sa.String(length=128), nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_migration_signoffs_job_id", "migration_signoffs", ["job_id"])


def upgrade() -> None:
    target = _current_target()
    if target in ("all", "legacy"):
        _upgrade_legacy()
    if target in ("all", "modern"):
        _upgrade_modern()
    if target in ("all", "metadata"):
        _upgrade_metadata()


def downgrade() -> None:
    target = _current_target()
    if target in ("all", "metadata"):
        op.drop_table("migration_signoffs")
        op.drop_table("migration_validations")
        op.drop_table("migration_failed_records")
        op.drop_table("migration_checkpoints")
        op.drop_table("migration_batches")
        op.drop_table("migration_jobs")
    if target in ("all", "modern"):
        op.drop_table("modern_accounts")
        op.drop_table("modern_customers")
    if target in ("all", "legacy"):
        op.drop_table("legacy_accounts")
        op.drop_table("legacy_customers")
