import allure
import pytest

from src.validators.schema_validator import assert_expected_data_types, assert_schema_matches


@pytest.mark.schema
@pytest.mark.smoke
@allure.feature("Schema Validation")
@allure.story("Target schema")
@allure.title("Target schema matches the contract")
def test_target_schema_matches_expected(target_csv_df, expected_schema):
    with allure.step("Validate target columns and order"):
        assert_schema_matches(target_csv_df, expected_schema)
    with allure.step("Validate target data types"):
        assert_expected_data_types(target_csv_df, expected_schema)
