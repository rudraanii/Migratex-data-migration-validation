from pathlib import Path

from src.etl.customer_etl import run_etl


if __name__ == "__main__":
    root = Path(__file__).parent
    output = run_etl(root / "data/source/customers_source.csv", root / "data/target")
    print(f"Loaded source records: {len(output)}")
    print(f"Transformed records: {len(output)}")
    print("Target files created successfully.")
