import pytest

from src.validators.transformation_validator import transformation_mismatches


@pytest.mark.negative
@pytest.mark.transformation
def test_incorrect_email_status_country_and_tier_are_detected(source_csv_df, negative_loader):
    source_one = source_csv_df[source_csv_df.customer_id == 1001]
    invalid = negative_loader("invalid_status.csv")
    mismatches = transformation_mismatches(source_one, invalid)
    assert {"email", "status", "country"} <= set(mismatches)
    tier_mismatches = transformation_mismatches(source_one, negative_loader("incorrect_tier.csv"))
    assert "customer_tier" in tier_mismatches
