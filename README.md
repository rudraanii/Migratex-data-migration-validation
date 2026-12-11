# Data Migration & ETL Validation Framework

## Project overview

A practical, file-based Python framework for validating a legacy customer-data migration into a CRM or warehouse-style target. It provides source-to-target reconciliation, data-quality checks, transformation testing, aggregate comparisons, and CSV, Excel, and JSON coverage with no database or external service requirement.

## Why ETL testing matters

ETL defects can silently alter customer identity, spend, segmentation, or reporting. This project verifies record completeness, preserved fields, standardized values, business-rule outcomes, and dataset quality before a migration is accepted.

## Architecture

```mermaid
flowchart TD
    S[Source Data: CSV / Excel / JSON] --> E[ETL Process]
    E --> T[Target Data: CSV / Excel / JSON]
    T --> V[Validation Framework]
    V --> SC[Schema Validation]
    V --> R[Reconciliation]
    V --> TR[Transformation Validation]
    V --> DQ[Data Quality]
    V --> A[Aggregate Validation]
```

## Tech stack

Python 3.12+, Pandas, OpenPyXL, Pytest, Allure Pytest, pytest-html, Faker, standard logging, and GitHub Actions.

## Business scenario and transformations

The source represents a legacy customer export with inconsistent casing, whitespace, country abbreviations, and phone formatting. `run_etl.py` generates a clean target dataset and format equivalents.

| Source field | Target field | Transformation |
| --- | --- | --- |
| `first_name` + `last_name` | `full_name` | Trim and concatenate |
| `email` | `email` | Trim and lowercase |
| `phone` | `phone` | Remove separators and spaces |
| `date_of_birth` | `birth_date` | Rename and normalize date |
| `country` | `country` | Standardize BD, UK, US, and USA |
| `status` | `status` | Uppercase to ACTIVE/INACTIVE |
| `total_spent` | `customer_tier` | BRONZE/SILVER/GOLD/PLATINUM rules |

Tier boundaries are tested at 0, 499.99, 500, 1499.99, 1500, 4999.99, and 5000.

## Project structure

```text
data/       Source, generated target, expected schema, and negative datasets
src/        ETL, readers, validators, models, and utilities
tests/      Schema, reconciliation, quality, transformation, comparison, aggregate, format tests
.github/    GitHub Actions workflow
run_etl.py  Local ETL entry point
```

## Installation and running

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python run_etl.py
pytest -v
```

The ETL reads `data/source/customers_source.csv`, creates `data/target/customers_target.{csv,xlsx,json}`, and also creates the equivalent source Excel and JSON files. It prints a concise row-count summary.

## Validation coverage

- Schema: exact expected columns/order, type compatibility, required fields.
- Reconciliation: row counts, primary keys, missing records, unexpected records, field-level preservation.
- Data quality: nulls, duplicate customer IDs/emails, email syntax/casing, valid statuses, non-negative integer orders.
- Transformations: full name, email, phone, status, country, and tier rules for every customer.
- Aggregates: customer count, orders, spend, active and inactive customer counts.
- Formats: readable/non-empty CSV, correct Excel sheet/data, valid JSON objects/keys.
- Negative datasets: duplicate, missing, extra, null-email, invalid-status, and incorrect-tier detection tests.

## Pytest markers

```powershell
pytest -m smoke -v
pytest -m schema -v
pytest -m reconciliation -v
pytest -m data_quality -v
pytest -m transformation -v
pytest -m aggregate -v
pytest -m csv -v
pytest -m excel -v
pytest -m json -v
pytest -m negative -v
```

## Allure and HTML reporting

```powershell
pytest --alluredir=reports/allure-results
allure serve reports/allure-results
pytest --html=reports/pytest-report.html --self-contained-html
```

The suite includes Allure features, stories, titles, and focused steps for the baseline schema and reconciliation tests. The GitHub Actions workflow runs ETL, executes Pytest with both report formats, and uploads `reports/` as an artifact.

## Best practices demonstrated

Tests are independent and regenerate only normal target artifacts from the immutable source CSV. Negative tests read their own intentionally bad fixtures and pass only when detection works. Validators return useful mismatch IDs or summaries and avoid hidden external dependencies.

## Future improvements

Add configurable mapping files, configurable tolerances, large-file chunk validation, column-level profiling, and optional database adapters when a real integration environment requires them.

## Exact Windows commands

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python run_etl.py
pytest -v
pytest -m smoke -v
pytest -m schema -v
pytest -m reconciliation -v
pytest -m transformation -v
pytest -m negative -v
pytest --alluredir=reports/allure-results
allure serve reports/allure-results
```
