"""Target database transformation, idempotent insertion, and rollback helpers for modern_db."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Iterable

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.database.models import LegacyAccount, LegacyCustomer, ModernAccount, ModernCustomer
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


def _chunked(items: list[dict], size: int) -> Iterable[list[dict]]:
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


def rollback_job_records(session: Session, job_id: str) -> dict[str, int]:
    """Delete target records written by a specific migration job in FK-safe order."""
    deleted_accounts = session.execute(
        delete(ModernAccount).where(ModernAccount.migrated_job_id == job_id)
    ).rowcount or 0
    deleted_customers = session.execute(
        delete(ModernCustomer).where(ModernCustomer.migrated_job_id == job_id)
    ).rowcount or 0
    session.commit()
    return {"deleted_accounts": int(deleted_accounts), "deleted_customers": int(deleted_customers)}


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
