import pytest

from src.validators.data_quality_validator import assert_valid_emails


@pytest.mark.data_quality
def test_emails_are_valid_trimmed_and_lowercase(target_csv_df):
    assert_valid_emails(target_csv_df)
