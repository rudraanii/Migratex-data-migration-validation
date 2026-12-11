import pytest

from src.validators.transformation_validator import transformation_mismatches


@pytest.mark.transformation
def test_full_name_transformation_is_correct(source_csv_df, target_csv_df):
    assert "full_name" not in transformation_mismatches(source_csv_df, target_csv_df)
