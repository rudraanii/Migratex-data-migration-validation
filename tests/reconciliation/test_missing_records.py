import pytest

from src.validators.reconciliation_validator import find_missing_records


@pytest.mark.reconciliation
def test_no_source_records_are_missing(source_csv_df, target_csv_df):
    assert not find_missing_records(source_csv_df, target_csv_df)
