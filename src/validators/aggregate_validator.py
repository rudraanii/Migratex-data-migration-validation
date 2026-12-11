import pandas as pd


def aggregate_summary(df: pd.DataFrame) -> dict[str, int | float]:
    return {
        "customer_count": len(df),
        "total_orders": int(df["total_orders"].sum()),
        "total_spent": round(float(df["total_spent"].sum()), 2),
        "active_customers": int((df["status"].str.strip().str.upper() == "ACTIVE").sum()),
        "inactive_customers": int((df["status"].str.strip().str.upper() == "INACTIVE").sum()),
    }


def compare_aggregates(source: pd.DataFrame, target: pd.DataFrame) -> dict[str, tuple[int | float, int | float]]:
    source_summary, target_summary = aggregate_summary(source), aggregate_summary(target)
    return {key: (source_summary[key], target_summary[key]) for key in source_summary if source_summary[key] != target_summary[key]}
