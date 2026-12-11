import json
from pathlib import Path
import shutil

import pandas as pd
import pytest

from src.etl.customer_etl import run_etl
from src.readers.csv_reader import read_csv
from src.readers.excel_reader import read_excel
from src.readers.json_reader import read_json

ROOT = Path(__file__).parent


@pytest.fixture(scope="session", autouse=True)
def generated_datasets(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Produce target and equivalent source formats in a session temp directory."""
    temp_root = tmp_path_factory.mktemp("etl_datasets")
    source_dir = temp_root / "source"
    target_dir = temp_root / "target"
    source_dir.mkdir(parents=True, exist_ok=True)
    source_csv = source_dir / "customers_source.csv"
    shutil.copy2(ROOT / "data/source/customers_source.csv", source_csv)
    run_etl(source_csv, target_dir)
    return source_dir, target_dir


@pytest.fixture(scope="session")
def etl_target_dir(generated_datasets: tuple[Path, Path]) -> Path:
    return generated_datasets[1]


@pytest.fixture(scope="session")
def source_csv_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_csv(generated_datasets[0] / "customers_source.csv")


@pytest.fixture(scope="session")
def target_csv_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_csv(generated_datasets[1] / "customers_target.csv")


@pytest.fixture(scope="session")
def source_excel_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_excel(generated_datasets[0] / "customers_source.xlsx")


@pytest.fixture(scope="session")
def target_excel_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_excel(generated_datasets[1] / "customers_target.xlsx")


@pytest.fixture(scope="session")
def source_json_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_json(generated_datasets[0] / "customers_source.json")


@pytest.fixture(scope="session")
def target_json_df(generated_datasets: tuple[Path, Path]) -> pd.DataFrame:
    return read_json(generated_datasets[1] / "customers_target.json")


@pytest.fixture(scope="session")
def expected_schema() -> dict[str, str]:
    return json.loads((ROOT / "data/expected/expected_schema.json").read_text())


@pytest.fixture
def negative_loader():
    def load(name: str) -> pd.DataFrame:
        return read_csv(ROOT / "data/negative" / name)
    return load
