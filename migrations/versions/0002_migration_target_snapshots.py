"""Add migration_target_snapshots table for rollback safety.

Revision ID: 0002_migration_target_snapshots
Revises: 0001_initial_schema
Create Date: 2026-12-11
"""

from __future__ import annotations

from alembic import context, op
import sqlalchemy as sa

revision = "0002_migration_target_snapshots"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def _current_target() -> str:
    return context.get_tag_argument() or "all"


def upgrade() -> None:
    if _current_target() in ("all", "metadata"):
        op.create_table(
            "migration_target_snapshots",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("job_id", sa.String(length=64), nullable=False),
            sa.Column("table_name", sa.String(length=64), nullable=False),
            sa.Column("record_id", sa.Integer(), nullable=False),
            sa.Column("old_row_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["job_id"], ["migration_jobs.job_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("job_id", "table_name", "record_id", name="uq_snapshot_job_table_record"),
        )
        op.create_index("ix_migration_target_snapshots_job_id", "migration_target_snapshots", ["job_id"])


def downgrade() -> None:
    if _current_target() in ("all", "metadata"):
        op.drop_index("ix_migration_target_snapshots_job_id", table_name="migration_target_snapshots")
        op.drop_table("migration_target_snapshots")
