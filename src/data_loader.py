from __future__ import annotations

from pathlib import Path
from typing import BinaryIO

import pandas as pd


def load_records(uploaded_file: BinaryIO, filename: str) -> pd.DataFrame:
    suffix = Path(filename).suffix.lower()

    if suffix == ".csv":
        return pd.read_csv(uploaded_file)
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(uploaded_file)

    raise ValueError("Only CSV and XLSX/XLS files are supported.")


def normalize_record_value(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def prepare_screening_records(
    df: pd.DataFrame,
    id_column: str,
    title_column: str,
    abstract_column: str,
    limit: int | None = None,
) -> list[dict[str, str]]:
    selected = df if limit is None else df.head(limit)
    records: list[dict[str, str]] = []

    for index, row in selected.iterrows():
        record_id = normalize_record_value(row.get(id_column)) or str(index + 1)
        records.append(
            {
                "record_id": record_id,
                "title": normalize_record_value(row.get(title_column)),
                "abstract": normalize_record_value(row.get(abstract_column)),
            }
        )

    return records


def pick_default_column(columns: list[str], preferred: str) -> str:
    lowercase_map = {column.lower(): column for column in columns}
    return lowercase_map.get(preferred.lower(), columns[0] if columns else "")
