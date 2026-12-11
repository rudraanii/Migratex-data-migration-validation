import allure
import pytest

from src.validators.reconciliation_validator import assert_row_count_matches


@pytest.mark.reconciliation
@pytest.mark.smoke
@allure.feature("Reconciliation")
@allure.title("Source and target row counts match")
def test_source_and_target_row_counts_match(source_csv_df, target_csv_df):
    with allure.step("Compare source and target row counts"):
        assert_row_count_matches(source_csv_df, target_csv_df)
