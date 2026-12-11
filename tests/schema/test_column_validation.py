import pytest


@pytest.mark.schema
def test_required_columns_exist_without_unexpected_columns(target_csv_df, expected_schema):
    assert set(target_csv_df.columns) == set(expected_schema)
    assert list(target_csv_df.columns) == list(expected_schema)
