from pathlib import Path

import pandas as pd


def read_csv(path: str | Path) -> pd.DataFrame:
    """Read a UTF-8 CSV dataset without inferring blank strings as missing."""
    return pd.read_csv(path, keep_default_na=False, dtype={"phone": str})
