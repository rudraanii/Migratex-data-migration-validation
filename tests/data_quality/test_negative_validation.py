import pytest

from src.validators.data_quality_validator import assert_no_null_values, find_duplicates
from src.validators.reconciliation_validator import find_extra_records, find_missing_records


@pytest.mark.negative
@pytest.mark.data_quality
def test_duplicate_customer_is_detected(negative_loader):
    assert find_duplicates(negative_loader("duplicate_customer.csv"), "customer_id") == [1001, 1001]


@pytest.mark.negative
def test_null_required_field_is_detected(negative_loader):
    with pytest.raises(AssertionError, match="nulls"):
        assert_no_null_values(negative_loader("null_email.csv"), ["email"])


@pytest.mark.negative
def test_missing_and_extra_customers_are_detected(source_csv_df, negative_loader):
    missing = negative_loader("missing_customer.csv")
    extra = negative_loader("extra_customer.csv")
    assert find_missing_records(source_csv_df, missing)
    assert find_extra_records(source_csv_df, extra) == {9999}
