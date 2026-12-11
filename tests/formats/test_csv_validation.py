from pathlib import Path

import pytest

from src.readers.csv_reader import read_csv


@pytest.mark.csv
def test_csv_target_is_readable_nonempty_and_has_expected_headers(target_csv_df, expected_schema, etl_target_dir):
    path = etl_target_dir / "customers_target.csv"
    assert path.exists() and path.stat().st_size > 0
    assert len(read_csv(path)) == len(target_csv_df)
    assert list(target_csv_df.columns) == list(expected_schema)
