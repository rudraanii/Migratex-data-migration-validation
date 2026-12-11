import pytest


@pytest.mark.data_quality
def test_orders_are_non_negative_integers_and_statuses_are_valid(target_csv_df):
    assert (target_csv_df["total_orders"] >= 0).all()
    assert target_csv_df["total_orders"].map(lambda value: float(value).is_integer()).all()
    assert set(target_csv_df["status"]) <= {"ACTIVE", "INACTIVE"}
