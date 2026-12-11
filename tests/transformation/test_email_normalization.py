import pytest

from src.validators.transformation_validator import transformation_mismatches


@pytest.mark.transformation
def test_email_is_normalized_to_lowercase(source_csv_df, target_csv_df):
    assert "email" not in transformation_mismatches(source_csv_df, target_csv_df)
