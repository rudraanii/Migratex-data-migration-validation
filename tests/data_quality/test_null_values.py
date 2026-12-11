import pytest

from src.validators.data_quality_validator import assert_no_null_values


@pytest.mark.data_quality
def test_required_target_fields_have_no_null_values(target_csv_df):
    required = ["customer_id", "full_name", "email", "country", "status", "registration_date", "customer_tier"]
    assert_no_null_values(target_csv_df, required)
