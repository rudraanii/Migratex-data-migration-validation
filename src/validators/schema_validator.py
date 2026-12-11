import json
from pathlib import Path

import pandas as pd


def load_expected_schema(path: str | Path) -> dict[str, str]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def assert_schema_matches(df: pd.DataFrame, expected_schema: dict[str, str]) -> None:
    expected_columns = list(expected_schema)
    assert list(df.columns) == expected_columns, (
        f"Expected columns {expected_columns}; received {list(df.columns)}"
    )


def assert_expected_data_types(df: pd.DataFrame, expected_schema: dict[str, str]) -> None:
    for column, expected_type in expected_schema.items():
        values = df[column]
        if expected_type == "integer":
            assert pd.api.types.is_integer_dtype(values), f"{column} must be integer"
        elif expected_type == "float":
            assert pd.api.types.is_numeric_dtype(values), f"{column} must be numeric"
        elif expected_type == "date":
            assert pd.to_datetime(values, errors="coerce").notna().all(), f"{column} must contain valid dates"
        elif expected_type == "string":
            assert not values.isna().any(), f"{column} must not contain null values"
