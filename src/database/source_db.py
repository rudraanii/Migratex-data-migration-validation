"""Source database extraction and seeding helpers for legacy_db."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.database.models import LegacyAccount, LegacyCustomer
from src.readers.csv_reader import read_csv

LEGACY_CUSTOMER_COLUMNS = [
    "customer_id",
    "first_name",
    "last_name",
    "email_address",
    "phone",
    "date_of_birth",
    "country_code",
    "customer_status",
    "registration_date",
    "total_orders",
    "total_spent",
]

LEGACY_ACCOUNT_COLUMNS = [
    "account_id",
    "customer_id",
    "account_number",
    "account_type",
    "balance",
    "account_status",
    "opened_date",
]

_COUNTRIES = ("BD", "US", "UK", "USA", "Bangladesh", "Germany", "France", "Japan")
_STATUSES = ("active", "ACTIVE", "Active", "inactive", "INACTIVE", "Inactive")
_ACCOUNT_TYPES = ("CHECKING", "SAVINGS", "ENTERPRISE")


def _dialect_insert(session: Session, model):
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        return pg_insert(model)
    return sqlite_insert(model)


def _chunked(items: list[dict], size: int) -> Iterable[list[dict]]:
    for idx in range(0, len(items), size):
        yield items[idx : idx + size]


def _normalize_csv_to_legacy_dicts(df: pd.DataFrame) -> list[dict]:
    """Map source CSV column names into LegacyCustomer column mappings."""
    records: list[dict] = []
    for row in df.to_dict(orient="records"):
        records.append(
            {
                "customer_id": int(row["customer_id"]),
                "first_name": str(row["first_name"]),
                "last_name": str(row["last_name"]),
                "email_address": str(row.get("email_address", row.get("email", ""))),
                "phone": str(row["phone"]),
                "date_of_birth": str(row["date_of_birth"]),
                "country_code": str(row.get("country_code", row.get("country", ""))),
                "customer_status": str(row.get("customer_status", row.get("status", ""))),
                "registration_date": str(row["registration_date"]),
                "total_orders": int(row["total_orders"]),
                "total_spent": round(float(row["total_spent"]), 2),
            }
        )
    return records


def _build_default_accounts(customer_rows: list[dict]) -> list[dict]:
    accounts: list[dict] = []
    for row in customer_rows:
        cid = int(row["customer_id"])
        accounts.append(
            {
                "account_id": cid * 10 + 1,
                "customer_id": cid,
                "account_number": f"ACCT-{cid:07d}-01",
                "account_type": _ACCOUNT_TYPES[cid % len(_ACCOUNT_TYPES)],
                "balance": round(float(row["total_spent"]) * 0.35 + 100.0, 2),
                "account_status": str(row["customer_status"]).strip().lower(),
                "opened_date": str(row["registration_date"]),
            }
        )
    return accounts


def upsert_legacy_customers(session: Session, customer_rows: list[dict], account_rows: list[dict] | None = None) -> int:
    """Idempotently insert or update legacy customers (and optional accounts) in chunked SQL statements."""
    if not customer_rows:
        return 0

    stmt = _dialect_insert(session, LegacyCustomer)
    update_cols = {
        col: getattr(stmt.excluded, col)
        for col in LEGACY_CUSTOMER_COLUMNS
        if col != "customer_id"
    }
    customer_upsert = stmt.on_conflict_do_update(index_elements=["customer_id"], set_=update_cols)
    for chunk in _chunked(customer_rows, 2000):
        session.execute(customer_upsert, chunk)

    if account_rows:
        acct_stmt = _dialect_insert(session, LegacyAccount)
        acct_update_cols = {
            col: getattr(acct_stmt.excluded, col)
            for col in LEGACY_ACCOUNT_COLUMNS
            if col != "account_id"
        }
        acct_upsert = acct_stmt.on_conflict_do_update(index_elements=["account_id"], set_=acct_update_cols)
        for chunk in _chunked(account_rows, 2000):
            session.execute(acct_upsert, chunk)

    session.commit()
    return len(customer_rows)


def seed_from_csv(
    session: Session,
    csv_path: str | Path,
    *,
    generate_accounts: bool = True,
    clear_existing: bool = False,
) -> int:
    """Seed legacy_db from a customer source CSV file."""
    if clear_existing:
        session.query(LegacyAccount).delete()
        session.query(LegacyCustomer).delete()
        session.commit()

    df = read_csv(csv_path)
    customers = _normalize_csv_to_legacy_dicts(df)
    accounts = _build_default_accounts(customers) if generate_accounts else []
    return upsert_legacy_customers(session, customers, accounts)


def seed_synthetic_customers(
    session: Session,
    count: int,
    *,
    start_id: int = 1001,
    generate_accounts: bool = True,
    clear_existing: bool = False,
) -> int:
    """Seed deterministic synthetic legacy customers for batching and load benchmarks."""
    if clear_existing:
        session.query(LegacyAccount).delete()
        session.query(LegacyCustomer).delete()
        session.commit()

    if count <= 0:
        return 0

    base_dob = date(1975, 1, 1)
    base_reg = date(2020, 1, 1)
    spend_tiers = (120.50, 499.99, 750.00, 1499.99, 2500.75, 4999.99, 7500.25)

    total_inserted = 0
    chunk_size = 5000
    for offset in range(0, count, chunk_size):
        limit = min(chunk_size, count - offset)
        customers: list[dict] = []
        accounts: list[dict] = []
        for idx in range(offset, offset + limit):
            cid = start_id + idx
            first = f"  First{cid}" if idx % 3 == 0 else f"First{cid}"
            last = f"Last{cid} " if idx % 4 == 0 else f"Last{cid}"
            country = _COUNTRIES[idx % len(_COUNTRIES)]
            status = _STATUSES[idx % len(_STATUSES)]
            spent = spend_tiers[idx % len(spend_tiers)]
            dob = (base_dob + timedelta(days=(idx * 13) % 9000)).isoformat()
            reg = (base_reg + timedelta(days=(idx * 7) % 1500)).isoformat()
            orders = (idx % 25) + 1
            email = f"  USER.{cid}@EXAMPLE.COM " if idx % 2 == 0 else f"user.{cid}@example.com"
            phone = f"+1 ({200 + (idx % 700):03d}) 555-{idx % 10000:04d}"

            row = {
                "customer_id": cid,
                "first_name": first,
                "last_name": last,
                "email_address": email,
                "phone": phone,
                "date_of_birth": dob,
                "country_code": country,
                "customer_status": status,
                "registration_date": reg,
                "total_orders": orders,
                "total_spent": spent,
            }
            customers.append(row)
            if generate_accounts:
                accounts.append(
                    {
                        "account_id": cid * 10 + 1,
                        "customer_id": cid,
                        "account_number": f"ACCT-{cid:07d}-01",
                        "account_type": _ACCOUNT_TYPES[cid % len(_ACCOUNT_TYPES)],
                        "balance": round(spent * 0.35 + 100.0, 2),
                        "account_status": status.strip().lower(),
                        "opened_date": reg,
                    }
                )
        total_inserted += upsert_legacy_customers(session, customers, accounts if generate_accounts else None)

    return total_inserted


def count_customers(session: Session) -> int:
    """Return total number of legacy customer records."""
    return int(session.scalar(select(func.count()).select_from(LegacyCustomer)) or 0)


def count_accounts(session: Session) -> int:
    """Return total number of legacy account records."""
    return int(session.scalar(select(func.count()).select_from(LegacyAccount)) or 0)


def get_customer_id_batches(session: Session, batch_size: int) -> list[tuple[int, int, int, int]]:
    """Return deterministic (batch_number, start_customer_id, end_customer_id, record_count) tuples."""
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer")

    customer_ids = session.scalars(select(LegacyCustomer.customer_id).order_by(LegacyCustomer.customer_id.asc())).all()
    if not customer_ids:
        return []

    batches: list[tuple[int, int, int, int]] = []
    for batch_idx, offset in enumerate(range(0, len(customer_ids), batch_size), start=1):
        chunk = customer_ids[offset : offset + batch_size]
        batches.append((batch_idx, int(chunk[0]), int(chunk[-1]), len(chunk)))
    return batches


def fetch_customer_batch(session: Session, start_customer_id: int, end_customer_id: int) -> list[LegacyCustomer]:
    """Fetch ordered LegacyCustomer rows within an inclusive customer_id range."""
    stmt = (
        select(LegacyCustomer)
        .where(
            LegacyCustomer.customer_id >= start_customer_id,
            LegacyCustomer.customer_id <= end_customer_id,
        )
        .order_by(LegacyCustomer.customer_id.asc())
    )
    return list(session.scalars(stmt).all())


def fetch_accounts_for_customers(session: Session, customer_ids: list[int]) -> list[LegacyAccount]:
    """Fetch LegacyAccount rows belonging to the given customer_ids."""
    if not customer_ids:
        return []
    accounts: list[LegacyAccount] = []
    for offset in range(0, len(customer_ids), 500):
        chunk_ids = customer_ids[offset : offset + 500]
        stmt = (
            select(LegacyAccount)
            .where(LegacyAccount.customer_id.in_(chunk_ids))
            .order_by(LegacyAccount.account_id.asc())
        )
        accounts.extend(session.scalars(stmt).all())
    return accounts


def fetch_accounts_by_customer_range(
    session: Session, start_customer_id: int, end_customer_id: int
) -> list[LegacyAccount]:
    """Fetch LegacyAccount rows for customers within an inclusive customer_id range."""
    stmt = (
        select(LegacyAccount)
        .where(
            LegacyAccount.customer_id >= start_customer_id,
            LegacyAccount.customer_id <= end_customer_id,
        )
        .order_by(LegacyAccount.account_id.asc())
    )
    return list(session.scalars(stmt).all())


def fetch_all_customers_df(session: Session, *, normalize_source_names: bool = False) -> pd.DataFrame:
    """Load all legacy customers into a DataFrame for independent validation."""
    rows = session.execute(
        select(
            LegacyCustomer.customer_id,
            LegacyCustomer.first_name,
            LegacyCustomer.last_name,
            LegacyCustomer.email_address,
            LegacyCustomer.phone,
            LegacyCustomer.date_of_birth,
            LegacyCustomer.country_code,
            LegacyCustomer.customer_status,
            LegacyCustomer.registration_date,
            LegacyCustomer.total_orders,
            LegacyCustomer.total_spent,
        ).order_by(LegacyCustomer.customer_id.asc())
    ).mappings().all()

    df = pd.DataFrame(rows, columns=LEGACY_CUSTOMER_COLUMNS)
    if normalize_source_names and not df.empty:
        df = df.rename(
            columns={
                "email_address": "email",
                "country_code": "country",
                "customer_status": "status",
            }
        )
    elif normalize_source_names:
        df = pd.DataFrame(
            columns=[
                "customer_id",
                "first_name",
                "last_name",
                "email",
                "phone",
                "date_of_birth",
                "country",
                "status",
                "registration_date",
                "total_orders",
                "total_spent",
            ]
        )
    return df


def fetch_all_accounts_df(session: Session) -> pd.DataFrame:
    """Load all legacy accounts into a DataFrame."""
    rows = session.execute(
        select(
            LegacyAccount.account_id,
            LegacyAccount.customer_id,
            LegacyAccount.account_number,
            LegacyAccount.account_type,
            LegacyAccount.balance,
            LegacyAccount.account_status,
            LegacyAccount.opened_date,
        ).order_by(LegacyAccount.account_id.asc())
    ).mappings().all()
    return pd.DataFrame(rows, columns=LEGACY_ACCOUNT_COLUMNS)
