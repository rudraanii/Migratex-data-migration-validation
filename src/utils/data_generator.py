"""Utilities for creating a concise data-quality report from supplied datasets."""
import pandas as pd

from src.validators.data_quality_validator import find_duplicates, invalid_emails
from src.validators.reconciliation_validator import find_extra_records, find_missing_records
from src.validators.transformation_validator import transformation_mismatches


def data_quality_summary(source: pd.DataFrame, target: pd.DataFrame) -> dict[str, int]:
    required = ["customer_id", "full_name", "email", "country", "status", "registration_date", "customer_tier"]
    return {
        "total_records": len(target),
        "null_violations": int(target[required].isna().sum().sum()),
        "duplicate_customer_ids": len(find_duplicates(target, "customer_id")),
        "duplicate_emails": len(find_duplicates(target, "email")),
        "invalid_emails": len(invalid_emails(target)),
        "missing_records": len(find_missing_records(source, target)),
        "extra_records": len(find_extra_records(source, target)),
        "transformation_mismatches": sum(map(len, transformation_mismatches(source, target).values())),
    }
