import json
from pathlib import Path

import pandas as pd
import pytest

from src.etl.customer_etl import run_etl
from src.readers.csv_reader import read_csv
from src.readers.excel_reader import read_excel
from src.readers.json_reader import read_json

ROOT = Path(__file__).parent


@pytest.fixture(scope="session", autouse=True)
def generated_datasets() -> None:
    """Produce target and equivalent source formats before tests."""
    run_etl(ROOT / "data/source/customers_source.csv", ROOT / "data/target")


@pytest.fixture(scope="session")
def source_csv_df(generated_datasets: None) -> pd.DataFrame:
    return read_csv(ROOT / "data/source/customers_source.csv")


@pytest.fixture(scope="session")
def target_csv_df(generated_datasets: None) -> pd.DataFrame:
    return read_csv(ROOT / "data/target/customers_target.csv")


@pytest.fixture(scope="session")
def source_excel_df(generated_datasets: None) -> pd.DataFrame:
    return read_excel(ROOT / "data/source/customers_source.xlsx")


@pytest.fixture(scope="session")
def target_excel_df(generated_datasets: None) -> pd.DataFrame:
    return read_excel(ROOT / "data/target/customers_target.xlsx")


@pytest.fixture(scope="session")
def source_json_df(generated_datasets: None) -> pd.DataFrame:
    return read_json(ROOT / "data/source/customers_source.json")


@pytest.fixture(scope="session")
def target_json_df(generated_datasets: None) -> pd.DataFrame:
    return read_json(ROOT / "data/target/customers_target.json")


@pytest.fixture(scope="session")
def expected_schema() -> dict[str, str]:
    return json.loads((ROOT / "data/expected/expected_schema.json").read_text())


@pytest.fixture
def negative_loader():
    def load(name: str) -> pd.DataFrame:
        return read_csv(ROOT / "data/negative" / name)
    return load
