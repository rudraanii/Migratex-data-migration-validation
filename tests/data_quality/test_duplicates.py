import pytest

from src.validators.data_quality_validator import find_duplicates


@pytest.mark.data_quality
def test_customer_ids_and_emails_are_unique(target_csv_df):
    assert not find_duplicates(target_csv_df, "customer_id")
    assert not find_duplicates(target_csv_df, "email")
