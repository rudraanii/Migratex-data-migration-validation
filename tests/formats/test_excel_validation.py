from pathlib import Path

import pytest
from openpyxl import load_workbook


@pytest.mark.excel
def test_excel_source_and_target_are_equivalent(source_excel_df, target_excel_df, source_csv_df, target_csv_df, etl_target_dir):
    workbook = load_workbook(etl_target_dir / "customers_target.xlsx", read_only=True)
    assert "Customers" in workbook.sheetnames
    assert len(source_excel_df) == len(source_csv_df)
    assert len(target_excel_df) == len(target_csv_df)
    assert list(target_excel_df.columns) == list(target_csv_df.columns)
    assert target_excel_df["customer_id"].tolist() == target_csv_df["customer_id"].tolist()
