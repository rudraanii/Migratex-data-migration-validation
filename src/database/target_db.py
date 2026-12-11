"""Target database transformation, idempotent insertion, snapshots, and rollback helpers."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from typing import Any, Iterable

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.database.models import (
    LegacyAccount,
    LegacyCustomer,
    MigrationTargetSnapshot,
    ModernAccount,
    ModernCustomer,
)
from src.etl.customer_etl import COUNTRY_MAPPING, TARGET_COLUMNS, calculate_customer_tier, normalize_phone

MODERN_ACCOUNT_COLUMNS = [
    "account_id",
    "customer_id",
    "account_number",
    "account_type",
    "balance",
    "status",
    "opened_date",
]


def _dialect_insert(session: Session, model):
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        return pg_insert(model)
    return sqlite_insert(model)


def _chunked(items: list[Any], size: int) -> Iterable[list[Any]]:
    for idx in range(0, len(items), size):
        yield items[idx : idx + size]


def _normalize_date_str(value: str) -> str:
    text = str(value).strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    for fmt in ("%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return pd.to_datetime(text).strftime("%Y-%m-%d")


def transform_legacy_customer_to_modern(
    record: LegacyCustomer,
    *,
    job_id: str | None = None,
) -> dict:
    """Transform a LegacyCustomer ORM entity into ModernCustomer column dictionary."""
    raw_country = record.country_code.strip()
    mapped_country = COUNTRY_MAPPING.get(raw_country.upper(), raw_country)
    total_spent = round(float(record.total_spent), 2)
    return {
        "customer_id": int(record.customer_id),
        "full_name": f"{record.first_name.strip()} {record.last_name.strip()}",
        "email": record.email_address.strip().lower(),
        "phone": normalize_phone(record.phone),
        "birth_date": _normalize_date_str(record.date_of_birth),
        "country": mapped_country,
        "status": record.customer_status.strip().upper(),
        "registration_date": _normalize_date_str(record.registration_date),
        "total_orders": int(record.total_orders),
        "total_spent": total_spent,
        "customer_tier": calculate_customer_tier(total_spent),
        "migrated_job_id": job_id,
        "updated_at": datetime.now(timezone.utc),
    }


def transform_legacy_account_to_modern(
    record: LegacyAccount,
    *,
    job_id: str | None = None,
) -> dict:
    """Transform a LegacyAccount ORM entity into ModernAccount column dictionary."""
    return {
        "account_id": int(record.account_id),
        "customer_id": int(record.customer_id),
        "account_number": record.account_number.strip(),
        "account_type": record.account_type.strip().upper(),
        "balance": round(float(record.balance), 2),
        "status": record.account_status.strip().upper(),
        "opened_date": _normalize_date_str(record.opened_date),
        "migrated_job_id": job_id,
    }


def _serialize_modern_customer(row: ModernCustomer) -> dict[str, Any]:
    return {
        "customer_id": int(row.customer_id),
        "full_name": row.full_name,
        "email": row.email,
        "phone": row.phone,
        "birth_date": row.birth_date,
        "country": row.country,
        "status": row.status,
        "registration_date": row.registration_date,
        "total_orders": int(row.total_orders),
        "total_spent": float(row.total_spent),
        "customer_tier": row.customer_tier,
        "migrated_job_id": row.migrated_job_id,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _serialize_modern_account(row: ModernAccount) -> dict[str, Any]:
    return {
        "account_id": int(row.account_id),
        "customer_id": int(row.customer_id),
        "account_number": row.account_number,
        "account_type": row.account_type,
        "balance": float(row.balance),
        "status": row.status,
        "opened_date": row.opened_date,
        "migrated_job_id": row.migrated_job_id,
    }


def snapshot_existing_target_rows(
    tgt_sess: Session,
    meta_sess: Session,
    job_id: str,
    customer_ids: list[int],
    account_ids: list[int],
) -> int:
    """Persist pre-existing target rows once per job/table/record before batch upsert."""
    snapshot_rows: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for chunk in _chunked(customer_ids, 500):
        existing_customers = tgt_sess.scalars(
            select(ModernCustomer).where(ModernCustomer.customer_id.in_(chunk))
        ).all()
        for row in existing_customers:
            snapshot_rows.append(
                {
                    "job_id": job_id,
                    "table_name": "modern_customers",
                    "record_id": int(row.customer_id),
                    "old_row_json": json.dumps(_serialize_modern_customer(row)),
                    "created_at": now,
                }
            )

    for chunk in _chunked(account_ids, 500):
        existing_accounts = tgt_sess.scalars(
            select(ModernAccount).where(ModernAccount.account_id.in_(chunk))
        ).all()
        for row in existing_accounts:
            snapshot_rows.append(
                {
                    "job_id": job_id,
                    "table_name": "modern_accounts",
                    "record_id": int(row.account_id),
                    "old_row_json": json.dumps(_serialize_modern_account(row)),
                    "created_at": now,
                }
            )

    if not snapshot_rows:
        return 0

    stmt = _dialect_insert(meta_sess, MigrationTargetSnapshot).on_conflict_do_nothing(
        index_elements=["job_id", "table_name", "record_id"]
    )
    for chunk in _chunked(snapshot_rows, 500):
        meta_sess.execute(stmt, chunk)
    meta_sess.commit()
    return len(snapshot_rows)


def upsert_customers_batch(
    session: Session,
    customer_dicts: list[dict],
    *,
    commit: bool = False,
) -> int:
    """Idempotently upsert ModernCustomer records in dialect-safe chunks."""
    if not customer_dicts:
        return 0

    update_fields = [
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
        "migrated_job_id",
        "updated_at",
    ]
    stmt = _dialect_insert(session, ModernCustomer)
    update_cols = {field: getattr(stmt.excluded, field) for field in update_fields}
    upsert_stmt = stmt.on_conflict_do_update(index_elements=["customer_id"], set_=update_cols)
    for chunk in _chunked(customer_dicts, 2000):
        session.execute(upsert_stmt, chunk)

    if commit:
        session.commit()
    return len(customer_dicts)


def upsert_accounts_batch(
    session: Session,
    account_dicts: list[dict],
    *,
    commit: bool = False,
) -> int:
    """Idempotently upsert ModernAccount records in dialect-safe chunks."""
    if not account_dicts:
        return 0

    update_fields = [
        "customer_id",
        "account_number",
        "account_type",
        "balance",
        "status",
        "opened_date",
        "migrated_job_id",
    ]
    stmt = _dialect_insert(session, ModernAccount)
    update_cols = {field: getattr(stmt.excluded, field) for field in update_fields}
    upsert_stmt = stmt.on_conflict_do_update(index_elements=["account_id"], set_=update_cols)
    for chunk in _chunked(account_dicts, 2000):
        session.execute(upsert_stmt, chunk)

    if commit:
        session.commit()
    return len(account_dicts)


def rollback_job_records(
    session: Session,
    job_id: str,
    *,
    snapshots: Iterable[MigrationTargetSnapshot | dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Idempotently restore snapshotted pre-existing rows and delete new rows created by job_id."""
    customer_restores: list[dict[str, Any]] = []
    account_restores: list[dict[str, Any]] = []

    for snap in snapshots or ():
        table_name = snap["table_name"] if isinstance(snap, dict) else snap.table_name
        raw_json = snap["old_row_json"] if isinstance(snap, dict) else snap.old_row_json
        payload = json.loads(raw_json)
        if table_name == "modern_customers":
            raw_updated = payload.get("updated_at")
            payload["updated_at"] = (
                datetime.fromisoformat(raw_updated) if raw_updated else datetime.now(timezone.utc)
            )
            customer_restores.append(payload)
        elif table_name == "modern_accounts":
            account_restores.append(payload)

    snap_customer_ids = {int(row["customer_id"]) for row in customer_restores}
    snap_account_ids = {int(row["account_id"]) for row in account_restores}

    # 1. Delete unsnapshotted records written by this job in FK-safe order (accounts -> customers)
    job_account_ids = list(
        session.scalars(select(ModernAccount.account_id).where(ModernAccount.migrated_job_id == job_id)).all()
    )
    account_ids_to_delete = [int(aid) for aid in job_account_ids if int(aid) not in snap_account_ids]
    deleted_accounts = 0
    for chunk in _chunked(account_ids_to_delete, 500):
        deleted_accounts += (
            session.execute(delete(ModernAccount).where(ModernAccount.account_id.in_(chunk))).rowcount or 0
        )

    job_customer_ids = list(
        session.scalars(
            select(ModernCustomer.customer_id).where(ModernCustomer.migrated_job_id == job_id)
        ).all()
    )
    customer_ids_to_delete = [int(cid) for cid in job_customer_ids if int(cid) not in snap_customer_ids]
    deleted_customers = 0
    for chunk in _chunked(customer_ids_to_delete, 500):
        deleted_customers += (
            session.execute(delete(ModernCustomer).where(ModernCustomer.customer_id.in_(chunk))).rowcount or 0
        )

    # 2. Restore snapshotted pre-existing records in parent-before-child FK order
    if customer_restores:
        upsert_customers_batch(session, customer_restores, commit=False)
    if account_restores:
        upsert_accounts_batch(session, account_restores, commit=False)

    session.commit()
    return {
        "deleted_accounts": int(deleted_accounts),
        "deleted_customers": int(deleted_customers),
        "restored_accounts": len(account_restores),
        "restored_customers": len(customer_restores),
    }


def count_customers(session: Session) -> int:
    """Return total number of modern customer records."""
    return int(session.scalar(select(func.count()).select_from(ModernCustomer)) or 0)


def count_accounts(session: Session) -> int:
    """Return total number of modern account records."""
    return int(session.scalar(select(func.count()).select_from(ModernAccount)) or 0)


def fetch_all_customers_df(session: Session) -> pd.DataFrame:
    """Load all modern customers into a DataFrame matching TARGET_COLUMNS."""
    rows = session.execute(
        select(
            ModernCustomer.customer_id,
            ModernCustomer.full_name,
            ModernCustomer.email,
            ModernCustomer.phone,
            ModernCustomer.birth_date,
            ModernCustomer.country,
            ModernCustomer.status,
            ModernCustomer.registration_date,
            ModernCustomer.total_orders,
            ModernCustomer.total_spent,
            ModernCustomer.customer_tier,
        ).order_by(ModernCustomer.customer_id.asc())
    ).mappings().all()
    return pd.DataFrame(rows, columns=TARGET_COLUMNS)


def fetch_all_accounts_df(session: Session) -> pd.DataFrame:
    """Load all modern accounts into a DataFrame."""
    rows = session.execute(
        select(
            ModernAccount.account_id,
            ModernAccount.customer_id,
            ModernAccount.account_number,
            ModernAccount.account_type,
            ModernAccount.balance,
            ModernAccount.status,
            ModernAccount.opened_date,
        ).order_by(ModernAccount.account_id.asc())
    ).mappings().all()
    return pd.DataFrame(rows, columns=MODERN_ACCOUNT_COLUMNS)
