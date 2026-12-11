import pandas as pd


def assert_row_count_matches(source: pd.DataFrame, target: pd.DataFrame) -> None:
    assert len(source) == len(target), f"Row count mismatch: source={len(source)}, target={len(target)}"


def find_missing_records(source: pd.DataFrame, target: pd.DataFrame, key: str = "customer_id") -> set[object]:
    return set(source[key]) - set(target[key])


def find_extra_records(source: pd.DataFrame, target: pd.DataFrame, key: str = "customer_id") -> set[object]:
    return set(target[key]) - set(source[key])


def compare_column_values(source: pd.DataFrame, target: pd.DataFrame, column: str, key: str = "customer_id") -> list[object]:
    joined = source[[key, column]].merge(target[[key, column]], on=key, suffixes=("_source", "_target"))
    return joined.loc[joined[f"{column}_source"] != joined[f"{column}_target"], key].tolist()
