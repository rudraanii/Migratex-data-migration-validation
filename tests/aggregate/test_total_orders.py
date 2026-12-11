import pytest

from src.validators.aggregate_validator import compare_aggregates


@pytest.mark.aggregate
def test_total_orders_are_preserved(source_csv_df, target_csv_df):
    assert "total_orders" not in compare_aggregates(source_csv_df, target_csv_df)
