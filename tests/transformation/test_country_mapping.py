import pytest

from src.validators.transformation_validator import transformation_mismatches


@pytest.mark.transformation
def test_country_mapping_is_correct(source_csv_df, target_csv_df):
    assert "country" not in transformation_mismatches(source_csv_df, target_csv_df)
