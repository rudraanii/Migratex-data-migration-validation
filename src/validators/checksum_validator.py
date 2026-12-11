"""Row-level and dataset-level SHA256 checksum validation for migrated records."""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

import pandas as pd

from src.database.models import LegacyAccount, LegacyCustomer
from src.database.target_db import (
    transform_legacy_account_to_modern,
    transform_legacy_customer_to_modern,
)

CUSTOMER_CHECKSUM_COLUMNS: tuple[str, ...] = (
    "customer_id",
    "full_name",
    "email",
    "phone",
    "birth_date",
    "country",
    "status",
    "registration_date",
    "total_orders",
    "total_spent",
    "customer_tier",
)
CUSTOMER_FLOAT_COLUMNS: frozenset[str] = frozenset({"total_spent"})

ACCOUNT_CHECKSUM_COLUMNS: tuple[str, ...] = (
    "account_id",
    "customer_id",
    "account_number",
    "account_type",
    "balance",
    "status",
    "opened_date",
)
ACCOUNT_FLOAT_COLUMNS: frozenset[str] = frozenset({"balance"})


def _format_value(value: Any, *, is_float: bool) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if is_float:
        return f"{float(value):.2f}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def hash_row(
    row: Mapping[str, Any],
    columns: Sequence[str],
    *,
    float_columns: frozenset[str] = frozenset(),
    separator: str = "|",
) -> str:
    """Compute SHA256 hex digest over fixed ordered fields excluding job/timestamp metadata."""
    serialized = separator.join(
        _format_value(row.get(col), is_float=(col in float_columns)) for col in columns
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def digest_hashes(hashes: Sequence[str]) -> str:
    """Compute SHA256 digest over sorted row hashes for dataset-level proof."""
    joined = "\n".join(sorted(hashes))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _source_df_to_expected_customer_rows(source_df: pd.DataFrame) -> list[dict[str, Any]]:
    expected: list[dict[str, Any]] = []
    for row in source_df.to_dict(orient="records"):
        legacy = LegacyCustomer(
            customer_id=int(row["customer_id"]),
            first_name=str(row["first_name"]),
            last_name=str(row["last_name"]),
            email_address=str(row.get("email_address", row.get("email", ""))),
            phone=str(row["phone"]),
            date_of_birth=str(row["date_of_birth"]),
            country_code=str(row.get("country_code", row.get("country", ""))),
            customer_status=str(row.get("customer_status", row.get("status", ""))),
            registration_date=str(row["registration_date"]),
            total_orders=int(row["total_orders"]),
            total_spent=float(row["total_spent"]),
        )
        expected.append(transform_legacy_customer_to_modern(legacy))
    return expected


def _source_df_to_expected_account_rows(source_accounts_df: pd.DataFrame) -> list[dict[str, Any]]:
    expected: list[dict[str, Any]] = []
    for row in source_accounts_df.to_dict(orient="records"):
        legacy = LegacyAccount(
            account_id=int(row["account_id"]),
            customer_id=int(row["customer_id"]),
            account_number=str(row["account_number"]),
            account_type=str(row["account_type"]),
            balance=float(row["balance"]),
            account_status=str(row.get("account_status", row.get("status", ""))),
            opened_date=str(row["opened_date"]),
        )
        expected.append(transform_legacy_account_to_modern(legacy))
    return expected


def _compare_hash_maps(
    expected_rows: list[dict[str, Any]],
    actual_rows: list[dict[str, Any]],
    *,
    key: str,
    columns: Sequence[str],
    float_columns: frozenset[str],
) -> dict[str, Any]:
    expected_hashes: dict[int, str] = {}
    expected_hash_list: list[str] = []
    for row in expected_rows:
        if key not in row or pd.isna(row[key]):
            continue
        rec_id = int(row[key])
        row_hash = hash_row(row, columns, float_columns=float_columns)
        expected_hashes[rec_id] = row_hash
        expected_hash_list.append(row_hash)

    actual_hashes: dict[int, str] = {}
    actual_hash_list: list[str] = []
    duplicate_actual_ids: set[int] = set()
    for row in actual_rows:
        if key not in row or pd.isna(row[key]):
            continue
        rec_id = int(row[key])
        row_hash = hash_row(row, columns, float_columns=float_columns)
        if rec_id in actual_hashes:
            duplicate_actual_ids.add(rec_id)
        actual_hashes[rec_id] = row_hash
        actual_hash_list.append(row_hash)

    common_ids = sorted(set(expected_hashes) & set(actual_hashes))
    mismatched_ids = [
        rec_id
        for rec_id in common_ids
        if rec_id in duplicate_actual_ids or expected_hashes[rec_id] != actual_hashes[rec_id]
    ]

    return {
        "mismatched_ids": mismatched_ids,
        "mismatch_count": len(mismatched_ids),
        "source_digest": digest_hashes(expected_hash_list),
        "target_digest": digest_hashes(actual_hash_list),
    }


def validate_customer_checksums(
    source_customers: list[LegacyCustomer] | pd.DataFrame,
    target_customers: pd.DataFrame,
) -> dict[str, Any]:
    """Compare SHA256 checksums of expected transformed legacy customers vs actual target rows."""
    if isinstance(source_customers, pd.DataFrame):
        expected_rows = (
            _source_df_to_expected_customer_rows(source_customers) if not source_customers.empty else []
        )
    else:
        expected_rows = [transform_legacy_customer_to_modern(c) for c in source_customers]

    actual_rows = target_customers.to_dict(orient="records") if not target_customers.empty else []
    return _compare_hash_maps(
        expected_rows,
        actual_rows,
        key="customer_id",
        columns=CUSTOMER_CHECKSUM_COLUMNS,
        float_columns=CUSTOMER_FLOAT_COLUMNS,
    )


def validate_account_checksums(
    source_accounts: list[LegacyAccount] | pd.DataFrame,
    target_accounts: pd.DataFrame,
) -> dict[str, Any]:
    """Compare SHA256 checksums of expected transformed legacy accounts vs actual target rows."""
    if isinstance(source_accounts, pd.DataFrame):
        expected_rows = (
            _source_df_to_expected_account_rows(source_accounts) if not source_accounts.empty else []
        )
    else:
        expected_rows = [transform_legacy_account_to_modern(a) for a in source_accounts]

    actual_rows = target_accounts.to_dict(orient="records") if not target_accounts.empty else []
    return _compare_hash_maps(
        expected_rows,
        actual_rows,
        key="account_id",
        columns=ACCOUNT_CHECKSUM_COLUMNS,
        float_columns=ACCOUNT_FLOAT_COLUMNS,
    )
