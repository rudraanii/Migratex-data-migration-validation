from pathlib import Path

import pandas as pd


def read_excel(path: str | Path, sheet_name: str = "Customers") -> pd.DataFrame:
    """Read the standard customer workbook sheet."""
    return pd.read_excel(path, sheet_name=sheet_name, keep_default_na=False)
