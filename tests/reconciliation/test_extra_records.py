import pytest

from src.validators.reconciliation_validator import find_extra_records


@pytest.mark.reconciliation
def test_no_unexpected_target_records_exist(source_csv_df, target_csv_df):
    assert not find_extra_records(source_csv_df, target_csv_df)
