import pytest


@pytest.mark.reconciliation
def test_customer_ids_are_non_null_unique_and_consistent(source_csv_df, target_csv_df):
    for dataset in (source_csv_df, target_csv_df):
        assert dataset["customer_id"].notna().all()
        assert dataset["customer_id"].is_unique
    assert set(source_csv_df.customer_id) == set(target_csv_df.customer_id)
