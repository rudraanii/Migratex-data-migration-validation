"""Referential integrity validation checks for migrated relational entities."""

from __future__ import annotations

import pandas as pd


def find_orphan_accounts(
    customers_df: pd.DataFrame,
    accounts_df: pd.DataFrame,
    *,
    customer_key: str = "customer_id",
    account_key: str = "account_id",
) -> list[int]:
    """Return account IDs whose customer_id does not exist in target customers."""
    if accounts_df.empty:
        return []
    if customers_df.empty:
        return [int(val) for val in accounts_df[account_key].tolist()]

    valid_customer_ids = set(customers_df[customer_key].tolist())
    orphan_mask = ~accounts_df[customer_key].isin(valid_customer_ids)
    return [int(val) for val in accounts_df.loc[orphan_mask, account_key].tolist()]


def find_missing_account_relationships(
    source_accounts_df: pd.DataFrame,
    target_accounts_df: pd.DataFrame,
    *,
    account_key: str = "account_id",
) -> set[int]:
    """Return source account IDs missing from the target account table."""
    if source_accounts_df.empty:
        return set()
    if target_accounts_df.empty:
        return {int(val) for val in source_accounts_df[account_key].tolist()}
    return {int(val) for val in source_accounts_df[account_key].tolist()} - {
        int(val) for val in target_accounts_df[account_key].tolist()
    }


def find_extra_account_relationships(
    source_accounts_df: pd.DataFrame,
    target_accounts_df: pd.DataFrame,
    *,
    account_key: str = "account_id",
) -> set[int]:
    """Return unexpected target account IDs absent from the source account table."""
    if target_accounts_df.empty:
        return set()
    if source_accounts_df.empty:
        return {int(val) for val in target_accounts_df[account_key].tolist()}
    return {int(val) for val in target_accounts_df[account_key].tolist()} - {
        int(val) for val in source_accounts_df[account_key].tolist()
    }


def validate_referential_integrity(
    source_accounts_df: pd.DataFrame,
    target_customers_df: pd.DataFrame,
    target_accounts_df: pd.DataFrame,
) -> dict[str, list[int]]:
    """Run all referential integrity checks and return categorized violating IDs."""
    orphans = find_orphan_accounts(target_customers_df, target_accounts_df)
    missing_accounts = sorted(find_missing_account_relationships(source_accounts_df, target_accounts_df))
    extra_accounts = sorted(find_extra_account_relationships(source_accounts_df, target_accounts_df))

    errors: dict[str, list[int]] = {}
    if orphans:
        errors["orphan_accounts"] = orphans
    if missing_accounts:
        errors["missing_accounts"] = missing_accounts
    if extra_accounts:
        errors["extra_accounts"] = extra_accounts
    return errors


def assert_referential_integrity(
    source_accounts_df: pd.DataFrame,
    target_customers_df: pd.DataFrame,
    target_accounts_df: pd.DataFrame,
) -> None:
    """Assert zero referential integrity violations across migrated entities."""
    errors = validate_referential_integrity(source_accounts_df, target_customers_df, target_accounts_df)
    assert not errors, f"Referential integrity violations detected: {errors}"
