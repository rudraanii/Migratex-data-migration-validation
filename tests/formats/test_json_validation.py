from pathlib import Path
import json

import pytest


@pytest.mark.json
def test_json_source_and_target_are_valid_equivalent_records(source_json_df, target_json_df, source_csv_df, target_csv_df, etl_target_dir):
    payload = json.loads((etl_target_dir / "customers_target.json").read_text(encoding="utf-8"))
    assert isinstance(payload, list) and payload
    assert len(source_json_df) == len(source_csv_df)
    assert len(target_json_df) == len(target_csv_df)
    assert set(payload[0]) == set(target_csv_df.columns)
