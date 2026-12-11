import re

import pandas as pd

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def find_duplicates(df: pd.DataFrame, column: str) -> list[object]:
    return df.loc[df[column].duplicated(keep=False), column].tolist()


def assert_no_null_values(df: pd.DataFrame, columns: list[str]) -> None:
    null_columns = {
        column: int((df[column].isna() | df[column].astype(str).str.strip().eq("")).sum())
        for column in columns
        if (df[column].isna() | df[column].astype(str).str.strip().eq("")).any()
    }
    assert not null_columns, f"Required columns contain nulls: {null_columns}"


def invalid_emails(df: pd.DataFrame, column: str = "email") -> list[str]:
    return [str(value) for value in df[column] if not EMAIL_PATTERN.match(str(value))]


def assert_valid_emails(df: pd.DataFrame) -> None:
    invalid = invalid_emails(df)
    assert not invalid, f"Invalid emails: {invalid}"
    assert df["email"].equals(df["email"].str.strip().str.lower()), "Emails must be trimmed and lowercase"
