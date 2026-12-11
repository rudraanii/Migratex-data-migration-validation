import pytest

from src.etl.customer_etl import calculate_customer_tier
from src.validators.transformation_validator import transformation_mismatches


@pytest.mark.transformation
def test_customer_tier_is_correct(source_csv_df, target_csv_df):
    assert "customer_tier" not in transformation_mismatches(source_csv_df, target_csv_df)


@pytest.mark.transformation
@pytest.mark.parametrize(("spent", "tier"), [(0, "BRONZE"), (499.99, "BRONZE"), (500, "SILVER"), (1499.99, "SILVER"), (1500, "GOLD"), (4999.99, "GOLD"), (5000, "PLATINUM")])
def test_customer_tier_boundaries(spent, tier):
    assert calculate_customer_tier(spent) == tier
