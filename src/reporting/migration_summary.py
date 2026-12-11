"""Migration execution and validation summary builder."""

from __future__ import annotations

import json
from typing import Any

from src.database.connection import DatabaseManager, get_db_manager
from src.database.models import MigrationJob


def build_migration_summary(
    job_id: str,
    *,
    db_manager: DatabaseManager | None = None,
) -> dict[str, Any]:
    """Assemble full migration execution, validation, failed-record, and sign-off summary."""
    manager = db_manager or get_db_manager()
    with manager.metadata_session() as meta:
        job = meta.get(MigrationJob, job_id)
        if job is None:
            raise KeyError(f"Migration job '{job_id}' not found")

        batches = [
            {
                "batch_number": b.batch_number,
                "start_customer_id": b.start_customer_id,
                "end_customer_id": b.end_customer_id,
                "record_count": b.record_count,
                "processed_count": b.processed_count,
                "status": b.status,
                "retry_count": b.retry_count,
                "duration_ms": b.duration_ms,
                "error_type": b.error_type,
                "error_message": b.error_message,
            }
            for b in job.batches
        ]

        failed_records = [
            {
                "id": f.id,
                "batch_number": f.batch_number,
                "customer_id": f.customer_id,
                "error_type": f.error_type,
                "error_message": f.error_message,
                "recoverable": f.recoverable,
                "resolved": f.resolved,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in job.failed_records
        ]
        unresolved_failures = [f for f in failed_records if not f["resolved"]]

        latest_val = job.validations[-1] if job.validations else None
        validation_summary: dict[str, Any] | None = None
        checklist: dict[str, bool] = {
            "schema_validation": False,
            "record_reconciliation": False,
            "duplicate_detection": False,
            "data_quality": False,
            "transformation_validation": False,
            "aggregate_validation": False,
            "referential_integrity": False,
            "checksum_validation": False,
        }
        if latest_val is not None:
            parsed_details = json.loads(latest_val.details_json or "{}")
            checklist.update(parsed_details.get("checks", {}))
            details_map = parsed_details.get("details", {})
            metrics_map = parsed_details.get("metrics", {})
            account_counts = details_map.get("account_counts", {})
            checksums = details_map.get("checksums", {})
            passed_checks = sum(1 for v in checklist.values() if v)
            pass_percentage = round((passed_checks / len(checklist)) * 100.0, 2) if checklist else 0.0
            validation_summary = {
                "validation_id": latest_val.id,
                "status": latest_val.status,
                "source_count": latest_val.source_count,
                "target_count": latest_val.target_count,
                "accounts_source_count": metrics_map.get("accounts_source_count", account_counts.get("source", 0)),
                "accounts_target_count": metrics_map.get("accounts_target_count", account_counts.get("target", 0)),
                "missing_count": latest_val.missing_count,
                "extra_count": latest_val.extra_count,
                "missing_account_count": metrics_map.get(
                    "missing_account_count", len(details_map.get("missing_account_ids", []))
                ),
                "extra_account_count": metrics_map.get(
                    "extra_account_count", len(details_map.get("extra_account_ids", []))
                ),
                "duplicate_count": latest_val.duplicate_count,
                "schema_mismatches": latest_val.schema_mismatches,
                "transformation_mismatches": latest_val.transformation_mismatches,
                "aggregate_mismatches": latest_val.aggregate_mismatches,
                "referential_integrity_errors": latest_val.referential_integrity_errors,
                "checksum_mismatches": metrics_map.get(
                    "checksum_mismatches",
                    sum(
                        c.get("mismatch_count", 0)
                        for c in checksums.values()
                        if isinstance(c, dict)
                    ),
                ),
                "checksums": checksums,
                "pass_percentage": pass_percentage,
                "details": details_map,
                "validated_at": latest_val.validated_at.isoformat() if latest_val.validated_at else None,
            }

        signoff_history = [
            {
                "id": s.id,
                "validation_id": s.validation_id,
                "decision": s.decision,
                "reviewer": s.reviewer,
                "comments": s.comments,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in job.signoffs
        ]

        ready_for_signoff = (
            job.status == "COMPLETED"
            and validation_summary is not None
            and validation_summary["status"] == "PASSED"
            and len(unresolved_failures) == 0
        )

        if signoff_history and signoff_history[-1]["decision"] == "APPROVED" and ready_for_signoff:
            approval_status = "APPROVED"
        elif signoff_history and signoff_history[-1]["decision"] == "REJECTED":
            approval_status = "REJECTED"
        elif ready_for_signoff:
            approval_status = "READY_FOR_SIGNOFF"
        else:
            approval_status = "BLOCKED"

        checkpoint = (
            {
                "last_completed_batch": job.checkpoint.last_completed_batch,
                "last_customer_id": job.checkpoint.last_customer_id,
                "total_committed": job.checkpoint.total_committed,
            }
            if job.checkpoint is not None
            else None
        )

        return {
            "job_id": job.job_id,
            "source_name": job.source_name,
            "target_name": job.target_name,
            "status": job.status,
            "batch_size": job.batch_size,
            "total_records": job.total_records,
            "successfully_migrated": job.processed_records,
            "failed_records_count": len(unresolved_failures),
            "total_batches": job.total_batches,
            "completed_batches": job.completed_batches,
            "failed_batches": job.failed_batches,
            "retry_count": job.retry_count,
            "error_message": job.error_message,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "paused_at": job.paused_at.isoformat() if job.paused_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            "checkpoint": checkpoint,
            "validation_checklist": checklist,
            "validation": validation_summary,
            "batches": batches,
            "failed_records": failed_records,
            "ready_for_signoff": ready_for_signoff,
            "approval_status": approval_status,
            "signoff_history": signoff_history,
        }
