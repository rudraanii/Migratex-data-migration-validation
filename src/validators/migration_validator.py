"""Database-aware end-to-end migration validation engine."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select

from src.database import source_db, target_db
from src.database.connection import DatabaseManager, get_db_manager
from src.database.models import LegacyAccount, LegacyCustomer, MigrationValidation
from src.utils.logger import get_logger, log_migration_event
from src.validators.aggregate_validator import compare_aggregates
from src.validators.checksum_validator import (
    validate_account_checksums,
    validate_customer_checksums,
)
from src.validators.data_quality_validator import (
    assert_no_null_values,
    assert_valid_emails,
    find_duplicates,
)
from src.validators.reconciliation_validator import (
    compare_column_values,
    find_extra_records,
    find_missing_records,
)
from src.validators.referential_integrity import validate_referential_integrity
from src.validators.schema_validator import (
    assert_expected_data_types,
    assert_schema_matches,
    load_expected_schema,
)
from src.validators.transformation_validator import transformation_mismatches

DEFAULT_SCHEMA_PATH = Path("data/expected/expected_schema.json")
REQUIRED_TARGET_FIELDS = [
    "customer_id",
    "full_name",
    "email",
    "country",
    "status",
    "registration_date",
    "customer_tier",
]


def _sample_ids(values: Any, limit: int = 25) -> list[Any]:
    seq = sorted(values) if isinstance(values, set) else list(values)
    return seq[:limit]


def validate_dataframes(
    source_df: pd.DataFrame,
    target_df: pd.DataFrame,
    *,
    source_accounts_df: pd.DataFrame | None = None,
    target_accounts_df: pd.DataFrame | None = None,
    source_orm_customers: list[LegacyCustomer] | None = None,
    source_orm_accounts: list[LegacyAccount] | None = None,
    expected_schema_path: str | Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate migrated target datasets independently against source datasets."""
    expected_schema = load_expected_schema(expected_schema_path)
    details: dict[str, Any] = {}

    # 1. Schema validation
    schema_errors: list[str] = []
    try:
        assert_schema_matches(target_df, expected_schema)
    except AssertionError as exc:
        schema_errors.append(str(exc))

    if not target_df.empty and not schema_errors:
        try:
            assert_expected_data_types(target_df, expected_schema)
        except AssertionError as exc:
            schema_errors.append(str(exc))
    elif target_df.empty and not source_df.empty:
        schema_errors.append("Target table is empty while source contains records")

    if schema_errors:
        details["schema_errors"] = schema_errors

    # 2. Record reconciliation (customers & accounts)
    source_count = int(len(source_df))
    target_count = int(len(target_df))
    missing_ids = find_missing_records(source_df, target_df) if not source_df.empty or not target_df.empty else set()
    extra_ids = find_extra_records(source_df, target_df) if not source_df.empty or not target_df.empty else set()

    accounts_source_count = 0
    accounts_target_count = 0
    missing_account_ids: set[int] = set()
    extra_account_ids: set[int] = set()
    if source_accounts_df is not None and target_accounts_df is not None:
        accounts_source_count = int(len(source_accounts_df))
        accounts_target_count = int(len(target_accounts_df))
        if not source_accounts_df.empty or not target_accounts_df.empty:
            missing_account_ids = {
                int(x)
                for x in find_missing_records(source_accounts_df, target_accounts_df, key="account_id")
            }
            extra_account_ids = {
                int(x)
                for x in find_extra_records(source_accounts_df, target_accounts_df, key="account_id")
            }

    preserved_mismatches: dict[str, list[Any]] = {}
    if not source_df.empty and not target_df.empty:
        for col in ("total_orders", "total_spent", "registration_date"):
            if col in source_df.columns and col in target_df.columns:
                diff = compare_column_values(source_df, target_df, col)
                if diff:
                    preserved_mismatches[col] = _sample_ids(diff)
    if missing_ids:
        details["missing_customer_ids"] = _sample_ids(missing_ids)
    if extra_ids:
        details["extra_customer_ids"] = _sample_ids(extra_ids)
    if missing_account_ids:
        details["missing_account_ids"] = _sample_ids(missing_account_ids)
    if extra_account_ids:
        details["extra_account_ids"] = _sample_ids(extra_account_ids)
    if preserved_mismatches:
        details["preserved_field_mismatches"] = preserved_mismatches

    # 3. Duplicate & data quality detection
    dup_ids = find_duplicates(target_df, "customer_id") if not target_df.empty else []
    dup_emails = find_duplicates(target_df, "email") if not target_df.empty else []
    duplicate_count = len(dup_ids) + len(dup_emails)

    dq_errors: list[str] = []
    if not target_df.empty:
        try:
            assert_no_null_values(target_df, REQUIRED_TARGET_FIELDS)
        except AssertionError as exc:
            dq_errors.append(str(exc))
        try:
            assert_valid_emails(target_df)
        except AssertionError as exc:
            dq_errors.append(str(exc))
        if not (target_df["total_orders"] >= 0).all():
            dq_errors.append("Negative total_orders found in target")
        if not set(target_df["status"]) <= {"ACTIVE", "INACTIVE"}:
            dq_errors.append(f"Invalid target statuses: {sorted(set(target_df['status']) - {'ACTIVE', 'INACTIVE'})}")

    if dup_ids:
        details["duplicate_customer_ids"] = _sample_ids(dup_ids)
    if dup_emails:
        details["duplicate_emails"] = _sample_ids(dup_emails)
    if dq_errors:
        details["data_quality_errors"] = dq_errors

    # 4. Transformation verification
    trans_mismatches: dict[str, list[int]] = {}
    if not source_df.empty and not target_df.empty and not schema_errors:
        trans_mismatches = transformation_mismatches(source_df, target_df)
    trans_mismatch_count = sum(len(v) for v in trans_mismatches.values())
    if trans_mismatches:
        details["transformation_mismatches"] = {k: _sample_ids(v) for k, v in trans_mismatches.items()}

    # 5. Aggregate consistency
    agg_mismatches: dict[str, tuple[int | float, int | float]] = {}
    if not source_df.empty and not target_df.empty:
        agg_mismatches = compare_aggregates(source_df, target_df)
    elif source_df.empty and target_df.empty:
        agg_mismatches = {}
    else:
        agg_mismatches = {"customer_count": (source_count, target_count)}
    if agg_mismatches:
        details["aggregate_mismatches"] = {k: list(v) for k, v in agg_mismatches.items()}

    # 6. Referential integrity
    ref_errors: dict[str, list[int]] = {}
    if source_accounts_df is not None and target_accounts_df is not None:
        ref_errors = validate_referential_integrity(source_accounts_df, target_df, target_accounts_df)
    ref_error_count = sum(len(v) for v in ref_errors.values())
    if ref_errors:
        details["referential_integrity_errors"] = {k: _sample_ids(v) for k, v in ref_errors.items()}

    # 7. SHA256 Checksum verification (expected transformed target vs actual target)
    customer_checksum = validate_customer_checksums(
        source_orm_customers if source_orm_customers is not None else source_df,
        target_df,
    )
    account_checksum: dict[str, Any] | None = None
    if source_accounts_df is not None and target_accounts_df is not None:
        account_checksum = validate_account_checksums(
            source_orm_accounts if source_orm_accounts is not None else source_accounts_df,
            target_accounts_df,
        )

    checksum_mismatches = customer_checksum["mismatch_count"] + (
        account_checksum["mismatch_count"] if account_checksum is not None else 0
    )
    checksum_ok = (
        checksum_mismatches == 0
        and customer_checksum["source_digest"] == customer_checksum["target_digest"]
        and (
            account_checksum is None
            or account_checksum["source_digest"] == account_checksum["target_digest"]
        )
    )
    checksum_details: dict[str, Any] = {
        "customers": {
            "mismatch_count": customer_checksum["mismatch_count"],
            "mismatched_ids": _sample_ids(customer_checksum["mismatched_ids"]),
            "source_digest": customer_checksum["source_digest"],
            "target_digest": customer_checksum["target_digest"],
        }
    }
    if account_checksum is not None:
        checksum_details["accounts"] = {
            "mismatch_count": account_checksum["mismatch_count"],
            "mismatched_ids": _sample_ids(account_checksum["mismatched_ids"]),
            "source_digest": account_checksum["source_digest"],
            "target_digest": account_checksum["target_digest"],
        }
    details["checksums"] = checksum_details
    details["account_counts"] = {
        "source": accounts_source_count,
        "target": accounts_target_count,
    }

    checks = {
        "schema_validation": len(schema_errors) == 0,
        "record_reconciliation": (
            source_count == target_count
            and len(missing_ids) == 0
            and len(extra_ids) == 0
            and accounts_source_count == accounts_target_count
            and len(missing_account_ids) == 0
            and len(extra_account_ids) == 0
            and len(preserved_mismatches) == 0
        ),
        "duplicate_detection": duplicate_count == 0,
        "data_quality": len(dq_errors) == 0,
        "transformation_validation": trans_mismatch_count == 0,
        "aggregate_validation": len(agg_mismatches) == 0,
        "referential_integrity": ref_error_count == 0,
        "checksum_validation": checksum_ok,
    }

    overall_passed = all(checks.values())
    return {
        "status": "PASSED" if overall_passed else "FAILED",
        "source_count": source_count,
        "target_count": target_count,
        "accounts_source_count": accounts_source_count,
        "accounts_target_count": accounts_target_count,
        "missing_count": len(missing_ids),
        "extra_count": len(extra_ids),
        "missing_account_count": len(missing_account_ids),
        "extra_account_count": len(extra_account_ids),
        "duplicate_count": duplicate_count,
        "schema_mismatches": len(schema_errors),
        "transformation_mismatches": trans_mismatch_count,
        "aggregate_mismatches": len(agg_mismatches),
        "referential_integrity_errors": ref_error_count,
        "checksum_mismatches": checksum_mismatches,
        "data_quality_errors": len(dq_errors),
        "checks": checks,
        "details": details,
        "validated_at": datetime.now(timezone.utc).isoformat(),
    }


def validate_database_migration(
    db_manager: DatabaseManager | None = None,
    *,
    job_id: str | None = None,
    expected_schema_path: str | Path = DEFAULT_SCHEMA_PATH,
    persist: bool = True,
) -> dict[str, Any]:
    """Independently read source_db and target_db, validate transfer, and persist results."""
    manager = db_manager or get_db_manager()
    logger = get_logger(__name__)

    with manager.legacy_session() as src_sess:
        source_df = source_db.fetch_all_customers_df(src_sess, normalize_source_names=True)
        source_accounts_df = source_db.fetch_all_accounts_df(src_sess)
        source_orm_customers = list(
            src_sess.scalars(select(LegacyCustomer).order_by(LegacyCustomer.customer_id.asc())).all()
        )
        source_orm_accounts = list(
            src_sess.scalars(select(LegacyAccount).order_by(LegacyAccount.account_id.asc())).all()
        )

    with manager.modern_session() as tgt_sess:
        target_df = target_db.fetch_all_customers_df(tgt_sess)
        target_accounts_df = target_db.fetch_all_accounts_df(tgt_sess)

    result = validate_dataframes(
        source_df,
        target_df,
        source_accounts_df=source_accounts_df,
        target_accounts_df=target_accounts_df,
        source_orm_customers=source_orm_customers,
        source_orm_accounts=source_orm_accounts,
        expected_schema_path=expected_schema_path,
    )

    if persist and job_id is not None:
        with manager.metadata_session() as meta:
            record = MigrationValidation(
                job_id=job_id,
                status=result["status"],
                source_count=result["source_count"],
                target_count=result["target_count"],
                missing_count=result["missing_count"],
                extra_count=result["extra_count"],
                duplicate_count=result["duplicate_count"],
                schema_mismatches=result["schema_mismatches"],
                transformation_mismatches=result["transformation_mismatches"],
                aggregate_mismatches=result["aggregate_mismatches"],
                referential_integrity_errors=result["referential_integrity_errors"],
                details_json=json.dumps(
                    {
                        "checks": result["checks"],
                        "details": result["details"],
                        "metrics": {
                            "accounts_source_count": result["accounts_source_count"],
                            "accounts_target_count": result["accounts_target_count"],
                            "missing_account_count": result["missing_account_count"],
                            "extra_account_count": result["extra_account_count"],
                            "checksum_mismatches": result["checksum_mismatches"],
                        },
                    }
                ),
            )
            meta.add(record)
            meta.commit()
            meta.refresh(record)
            result["validation_id"] = record.id

    log_migration_event(
        logger,
        logging.INFO if result["status"] == "PASSED" else logging.ERROR,
        "validation_complete",
        (
            f"Validation {result['status']}: source={result['source_count']}, "
            f"target={result['target_count']}, missing={result['missing_count']}, "
            f"missing_accounts={result['missing_account_count']}, "
            f"extra_accounts={result['extra_account_count']}, "
            f"duplicates={result['duplicate_count']}, "
            f"checksum_mismatches={result['checksum_mismatches']}, "
            f"ref_errors={result['referential_integrity_errors']}"
        ),
        job_id=job_id,
        error_details=None if result["status"] == "PASSED" else json.dumps(result["details"]),
    )
    return result
