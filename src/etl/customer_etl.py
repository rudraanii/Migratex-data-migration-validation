"""Customer migration ETL and format export functions."""
from pathlib import Path
import re

import pandas as pd

from src.readers.csv_reader import read_csv
from src.utils.logger import get_logger

COUNTRY_MAPPING = {
    "BD": "Bangladesh", "BANGLADESH": "Bangladesh", "UK": "United Kingdom",
    "US": "United States", "USA": "United States",
}
TARGET_COLUMNS = [
    "customer_id", "full_name", "email", "phone", "birth_date", "country",
    "status", "registration_date", "total_orders", "total_spent", "customer_tier",
]


def normalize_phone(value: object) -> str:
    return re.sub(r"[\s\-().]", "", str(value).strip())


def calculate_customer_tier(total_spent: float) -> str:
    if total_spent < 500:
        return "BRONZE"
    if total_spent < 1500:
        return "SILVER"
    if total_spent < 5000:
        return "GOLD"
    return "PLATINUM"


def transform_customers(source_df: pd.DataFrame) -> pd.DataFrame:
    """Transform legacy customer rows into the target CRM schema."""
    source = source_df.copy()
    target = pd.DataFrame()
    target["customer_id"] = pd.to_numeric(source["customer_id"], downcast="integer")
    target["full_name"] = source["first_name"].str.strip() + " " + source["last_name"].str.strip()
    target["email"] = source["email"].str.strip().str.lower()
    target["phone"] = source["phone"].map(normalize_phone)
    target["birth_date"] = pd.to_datetime(source["date_of_birth"]).dt.strftime("%Y-%m-%d")
    target["country"] = source["country"].str.strip().str.upper().map(COUNTRY_MAPPING).fillna(source["country"].str.strip())
    target["status"] = source["status"].str.strip().str.upper()
    target["registration_date"] = pd.to_datetime(source["registration_date"]).dt.strftime("%Y-%m-%d")
    target["total_orders"] = pd.to_numeric(source["total_orders"], downcast="integer")
    target["total_spent"] = pd.to_numeric(source["total_spent"]).round(2)
    target["customer_tier"] = target["total_spent"].map(calculate_customer_tier)
    return target[TARGET_COLUMNS]


def export_dataset(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".csv":
        df.to_csv(path, index=False)
    elif path.suffix == ".xlsx":
        df.to_excel(path, index=False, sheet_name="Customers")
    elif path.suffix == ".json":
        df.to_json(path, orient="records", indent=2, date_format="iso")
    else:
        raise ValueError(f"Unsupported output format: {path.suffix}")


def run_etl(source_path: str | Path, target_directory: str | Path) -> pd.DataFrame:
    logger = get_logger(__name__)
    source_path, target_directory = Path(source_path), Path(target_directory)
    source = read_csv(source_path)
    logger.info("Loaded source dataset: %s records", len(source))
    target = transform_customers(source)
    for extension in (".csv", ".xlsx", ".json"):
        export_dataset(target, target_directory / f"customers_target{extension}")
    for extension in (".xlsx", ".json"):
        export_dataset(source, source_path.parent / f"customers_source{extension}")
    logger.info("Created target files: %s records", len(target))
    return target
