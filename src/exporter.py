from __future__ import annotations

import json
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

AGENT_OUTPUT_COLUMNS = [
    "decision_suggestion",
    "reason",
    "exclusion_reason_code",
    "exclusion_reason_if_any",
    "matched_inclusion_criteria",
    "matched_exclusion_criteria",
    "labels",
    "needs_human_check",
    "human_check_reason",
    "model_name",
    "criteria_version",
    "prompt_version",
    "raw_json",
]

RAYYAN_BASE_COLUMNS = [
    "key",
    "title",
    "abstract",
    "year",
    "journal",
    "authors",
    "doi",
    "keywords",
]


def dataframe_to_xlsx_bytes(df: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="screening_results")
    return output.getvalue()


def build_all_results_dataframe(
    original_df: pd.DataFrame,
    result_df: pd.DataFrame,
    id_column: str,
    title_column: str,
    abstract_column: str,
) -> pd.DataFrame:
    source_df = original_df.reset_index(drop=True).copy()
    agent_df = result_df.reset_index(drop=True).copy()

    if len(source_df) != len(agent_df):
        row_count = min(len(source_df), len(agent_df))
        source_df = source_df.head(row_count)
        agent_df = agent_df.head(row_count)

    if "record_id" not in source_df.columns:
        source_df.insert(0, "record_id", _series_or_default(source_df, id_column, agent_df["record_id"]))
    if "title" not in source_df.columns and title_column in source_df.columns:
        source_df["title"] = source_df[title_column]
    if "abstract" not in source_df.columns and abstract_column in source_df.columns:
        source_df["abstract"] = source_df[abstract_column]

    agent_only_columns = [column for column in AGENT_OUTPUT_COLUMNS if column in agent_df.columns]
    combined = pd.concat([source_df, agent_df[agent_only_columns]], axis=1)
    return combined


def add_review_priority(df: pd.DataFrame) -> pd.DataFrame:
    output = df.copy()
    priorities = []

    for _, row in output.iterrows():
        decision = str(row.get("decision_suggestion", ""))
        needs_check = _to_bool(row.get("needs_human_check", False))

        if decision == "Include":
            priorities.append("P1_Include")
        elif decision == "Maybe":
            priorities.append("P2_Maybe")
        elif decision == "Exclude" and needs_check:
            priorities.append("P3_Exclude_Needs_Check")
        else:
            priorities.append("P4_Other")

    output["review_priority"] = priorities
    return output


def build_human_review_queue(all_results_df: pd.DataFrame) -> pd.DataFrame:
    if all_results_df.empty:
        return add_review_priority(all_results_df)

    needs_check = all_results_df["needs_human_check"].map(_to_bool)
    decisions = all_results_df["decision_suggestion"].astype(str)
    queue = all_results_df[
        decisions.isin(["Include", "Maybe"]) | needs_check
    ].copy()

    queue = add_review_priority(queue)
    priority_order = {
        "P1_Include": 1,
        "P2_Maybe": 2,
        "P3_Exclude_Needs_Check": 3,
        "P4_Other": 4,
    }
    queue["_priority_order"] = queue["review_priority"].map(priority_order).fillna(99)
    queue = queue.sort_values("_priority_order", kind="mergesort").drop(columns=["_priority_order"])
    return queue


def build_summary_table(all_results_df: pd.DataFrame, human_review_queue_df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = [
        {"section": "overview", "metric": "total_records", "value": len(all_results_df)},
        {
            "section": "overview",
            "metric": "human_review_queue_records",
            "value": len(human_review_queue_df),
        },
    ]

    for column in ["model_name", "criteria_version", "prompt_version"]:
        if column in all_results_df.columns:
            rows.append(
                {
                    "section": "metadata",
                    "metric": column,
                    "value": _join_unique_values(all_results_df[column]),
                }
            )

    for column in [
        "selection_mode",
        "n_records_requested",
        "random_seed",
        "selected_record_count",
    ]:
        if column in all_results_df.columns:
            rows.append(
                {
                    "section": "selection",
                    "metric": column,
                    "value": _join_unique_values(all_results_df[column]),
                }
            )

    rows.extend(_count_rows(all_results_df, "decision_suggestion", "decision_suggestion"))
    rows.extend(_count_rows(all_results_df, "exclusion_reason_code", "exclusion_reason_code"))
    rows.extend(_count_rows(all_results_df, "needs_human_check", "needs_human_check"))

    if "review_priority" in human_review_queue_df.columns:
        rows.extend(_count_rows(human_review_queue_df, "review_priority", "review_priority"))

    for column in ["labels", "matched_inclusion_criteria", "matched_exclusion_criteria"]:
        rows.extend(_list_count_rows(all_results_df, column, column))

    return pd.DataFrame(rows, columns=["section", "metric", "value"])


def build_summary_tables(
    all_results_df: pd.DataFrame,
    human_review_queue_df: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    queue_df = human_review_queue_df
    if queue_df is None:
        queue_df = build_human_review_queue(all_results_df)
    return {"summary": build_summary_table(all_results_df, queue_df)}


def build_all_results_workbook(all_results_df: pd.DataFrame) -> bytes:
    human_review_queue_df = build_human_review_queue(all_results_df)
    summary_df = build_summary_table(all_results_df, human_review_queue_df)

    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        all_results_df.to_excel(writer, index=False, sheet_name="results")
        human_review_queue_df.to_excel(writer, index=False, sheet_name="human_review_queue")
        summary_df.to_excel(writer, index=False, sheet_name="summary")
    return output.getvalue()


def build_human_review_queue_workbook(human_review_queue_df: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        human_review_queue_df.to_excel(writer, index=False, sheet_name="human_review_queue")
    return output.getvalue()


def build_rayyan_human_review_queue_import(human_review_queue_df: pd.DataFrame) -> bytes:
    rayyan_df = pd.DataFrame()

    for column in RAYYAN_BASE_COLUMNS:
        if column == "key":
            rayyan_df[column] = _first_available_column(human_review_queue_df, ["key", "record_id"])
        else:
            rayyan_df[column] = _first_available_column(human_review_queue_df, [column])

    original_notes = _first_available_column(human_review_queue_df, ["notes"])
    agent_notes = human_review_queue_df.apply(_build_agent_screening_note, axis=1)

    rayyan_df["original_notes"] = original_notes
    rayyan_df["notes"] = agent_notes
    rayyan_df["agent_screening_note"] = agent_notes
    rayyan_df["rayyan_notes_combined"] = [
        _combine_notes(original_note, agent_note)
        for original_note, agent_note in zip(original_notes, agent_notes, strict=False)
    ]

    output = StringIO()
    rayyan_df.to_csv(output, index=False, encoding="utf-8-sig")
    return output.getvalue().encode("utf-8-sig")


def build_export_package_zip(
    all_results_df: pd.DataFrame,
    all_results_filename: str = "all_agent_results.xlsx",
    human_queue_filename: str = "human_review_queue.xlsx",
    rayyan_import_filename: str = "rayyan_human_review_queue_import.csv",
) -> bytes:
    human_review_queue_df = build_human_review_queue(all_results_df)
    output = BytesIO()

    with ZipFile(output, mode="w", compression=ZIP_DEFLATED) as zip_file:
        zip_file.writestr(all_results_filename, build_all_results_workbook(all_results_df))
        zip_file.writestr(human_queue_filename, build_human_review_queue_workbook(human_review_queue_df))
        zip_file.writestr(
            rayyan_import_filename,
            build_rayyan_human_review_queue_import(human_review_queue_df),
        )

    return output.getvalue()


def _series_or_default(
    df: pd.DataFrame,
    column: str,
    default: pd.Series,
) -> pd.Series:
    if column in df.columns:
        return df[column]
    return default


def _first_available_column(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    for column in candidates:
        if column in df.columns:
            return df[column].fillna("").astype(str)
    return pd.Series([""] * len(df), index=df.index)


def _to_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    return text in {"true", "1", "yes", "y"}


def _parse_list_value(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item) not in {"", "NA"}]
    if pd.isna(value):
        return []

    text = str(value).strip()
    if not text or text in {"NA", "[]"}:
        return []

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None

    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item) not in {"", "NA"}]

    return [part.strip() for part in text.split(";") if part.strip() and part.strip() != "NA"]


def _list_to_semicolon(value: object) -> str:
    return ";".join(_parse_list_value(value))


def _build_agent_screening_note(row: pd.Series) -> str:
    review_priority = row.get("review_priority", "P4_Other")
    lines = [
        "AGENT_SCREENING",
        f"criteria_version={_clean_text(row.get('criteria_version'))}",
        f"prompt_version={_clean_text(row.get('prompt_version'))}",
        f"model={_clean_text(row.get('model_name'))}",
        f"decision={_clean_text(row.get('decision_suggestion'))}",
        f"review_priority={review_priority}",
        f"exclusion_reason_code={_clean_text(row.get('exclusion_reason_code'))}",
        f"matched_inclusion_criteria={_list_to_semicolon(row.get('matched_inclusion_criteria'))}",
        f"matched_exclusion_criteria={_list_to_semicolon(row.get('matched_exclusion_criteria'))}",
        f"labels={_list_to_semicolon(row.get('labels'))}",
        f"needs_human_check={str(_to_bool(row.get('needs_human_check'))).lower()}",
        f"reason={_clean_text(row.get('reason'))}",
        f"human_check_reason={_clean_text(row.get('human_check_reason'))}",
    ]
    return "\n".join(lines)


def _combine_notes(original_note: object, agent_note: str) -> str:
    original = _clean_text(original_note, empty_value="")
    if original:
        return f"{original}\n\n{agent_note}"
    return agent_note


def _clean_text(value: object, empty_value: str = "NA") -> str:
    if value is None or pd.isna(value):
        return empty_value
    text = str(value).strip()
    return text if text else empty_value


def _join_unique_values(values: pd.Series) -> str:
    unique_values = [str(value) for value in values.dropna().unique() if str(value).strip()]
    return ";".join(unique_values) if unique_values else "NA"


def _count_rows(df: pd.DataFrame, column: str, section: str) -> list[dict[str, object]]:
    if column not in df.columns:
        return []
    counts = df[column].fillna("NA").astype(str).value_counts(dropna=False)
    return [{"section": section, "metric": key, "value": int(value)} for key, value in counts.items()]


def _list_count_rows(df: pd.DataFrame, column: str, section: str) -> list[dict[str, object]]:
    if column not in df.columns:
        return []

    values: list[str] = []
    for value in df[column]:
        values.extend(_parse_list_value(value))

    if not values:
        return [{"section": section, "metric": "NA", "value": 0}]

    counts = pd.Series(values).value_counts()
    return [{"section": section, "metric": key, "value": int(value)} for key, value in counts.items()]
