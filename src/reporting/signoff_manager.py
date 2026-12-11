"""Migration sign-off approval workflow enforcing mandatory quality checks."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from src.database.connection import DatabaseManager, get_db_manager
from src.database.models import MigrationSignoff
from src.reporting.migration_summary import build_migration_summary
from src.utils.logger import get_logger, log_migration_event


class SignoffManager:
    """Enforces quality gates before allowing migration sign-off approval."""

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self.db_manager = db_manager or get_db_manager()
        self.logger = get_logger(__name__)

    def submit_signoff(
        self,
        job_id: str,
        *,
        decision: str,
        reviewer: str,
        comments: str | None = None,
    ) -> dict[str, Any]:
        """Record an APPROVED or REJECTED sign-off decision."""
        normalized_decision = decision.strip().upper()
        if normalized_decision not in ("APPROVED", "REJECTED"):
            raise ValueError("decision must be 'APPROVED' or 'REJECTED'")
        if not reviewer.strip():
            raise ValueError("reviewer must not be empty")

        summary = build_migration_summary(job_id, db_manager=self.db_manager)
        validation = summary.get("validation")

        if normalized_decision == "APPROVED":
            if summary["status"] != "COMPLETED":
                raise ValueError(f"Cannot approve job '{job_id}' while status is '{summary['status']}'")
            if validation is None or validation["status"] != "PASSED":
                raise ValueError(f"Cannot approve job '{job_id}': mandatory validation checks have not PASSED")
            if summary["failed_records_count"] > 0:
                raise ValueError(f"Cannot approve job '{job_id}': unresolved failed records remain")

        validation_id = validation["validation_id"] if validation else None
        with self.db_manager.metadata_session() as meta:
            signoff = MigrationSignoff(
                job_id=job_id,
                validation_id=validation_id,
                decision=normalized_decision,
                reviewer=reviewer.strip(),
                comments=comments,
            )
            meta.add(signoff)
            meta.commit()
            meta.refresh(signoff)

        log_migration_event(
            self.logger,
            logging.INFO if normalized_decision == "APPROVED" else logging.WARNING,
            "job_signoff",
            f"Sign-off {normalized_decision} recorded by {reviewer.strip()}",
            job_id=job_id,
        )
        return {
            "id": signoff.id,
            "job_id": job_id,
            "validation_id": validation_id,
            "decision": normalized_decision,
            "reviewer": signoff.reviewer,
            "comments": signoff.comments,
            "created_at": signoff.created_at.isoformat() if signoff.created_at else None,
        }

    def list_signoffs(self, job_id: str) -> list[dict[str, Any]]:
        with self.db_manager.metadata_session() as meta:
            rows = meta.scalars(
                select(MigrationSignoff)
                .where(MigrationSignoff.job_id == job_id)
                .order_by(MigrationSignoff.created_at.asc())
            ).all()
            return [
                {
                    "id": row.id,
                    "job_id": row.job_id,
                    "validation_id": row.validation_id,
                    "decision": row.decision,
                    "reviewer": row.reviewer,
                    "comments": row.comments,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
                for row in rows
            ]
