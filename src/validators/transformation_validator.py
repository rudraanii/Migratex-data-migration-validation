import pandas as pd

from src.etl.customer_etl import COUNTRY_MAPPING, calculate_customer_tier, normalize_phone


def transformation_mismatches(source: pd.DataFrame, target: pd.DataFrame) -> dict[str, list[int]]:
    merged = source.merge(target, on="customer_id", suffixes=("_source", "_target"))
    expectations = {
        "full_name": merged["first_name"].str.strip() + " " + merged["last_name"].str.strip(),
        "email": merged["email_source"].str.strip().str.lower(),
        "phone": merged["phone_source"].map(normalize_phone),
        "status": merged["status_source"].str.strip().str.upper(),
        "country": merged["country_source"].str.strip().str.upper().map(COUNTRY_MAPPING).fillna(merged["country_source"].str.strip()),
        "customer_tier": merged["total_spent_target"].map(calculate_customer_tier),
    }
    actual_columns = {
        "full_name": "full_name",
        "email": "email_target",
        "phone": "phone_target",
        "status": "status_target",
        "country": "country_target",
        "customer_tier": "customer_tier",
    }
    return {
        field: merged.loc[merged[actual_columns[field]] != expected, "customer_id"].tolist()
        for field, expected in expectations.items()
        if (merged[actual_columns[field]] != expected).any()
    }
