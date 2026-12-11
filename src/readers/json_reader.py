from pathlib import Path

import pandas as pd


def read_json(path: str | Path) -> pd.DataFrame:
    """Read a JSON record collection."""
    return pd.read_json(path, orient="records")
