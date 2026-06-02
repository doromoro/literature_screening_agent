from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from src.criteria_manager import load_criteria, load_examples
from src.data_loader import (
    load_records,
    normalize_record_value,
    pick_default_column,
    prepare_screening_records,
)
from src.exporter import (
    build_all_results_dataframe,
    build_all_results_workbook,
    build_export_package_zip,
    build_human_review_queue,
    build_human_review_queue_workbook,
    build_rayyan_human_review_queue_import,
    dataframe_to_xlsx_bytes,
)
from src.openrouter_client import OpenRouterClient
from src.screener import OUTPUT_COLUMNS, screen_records

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "openai/gpt-5-mini"
MODEL_OPTIONS = [
    "openai/gpt-5-mini",
    "openai/gpt-5",
    "anthropic/claude-sonnet-4",
    "google/gemini-2.5-flash",
    "custom",
]


def build_export_filename(prefix: str, extension: str, criteria_version: str) -> str:
    safe_version = "".join(
        character if character.isalnum() or character in {"-", "_"} else "-"
        for character in criteria_version
    )
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{safe_version}_{timestamp}.{extension}"


SELECTION_MODES = ["First N records", "Random N records"]


def render_sidebar() -> tuple[str, bool]:
    st.sidebar.header("Settings")
    selected_model = st.sidebar.selectbox("Model", MODEL_OPTIONS, index=0)
    model_name = selected_model
    if selected_model == "custom":
        model_name = st.sidebar.text_input("Custom model name", value=DEFAULT_MODEL).strip()

    demo_mode = st.sidebar.toggle("Demo mode (no API call)", value=True)

    return model_name or DEFAULT_MODEL, demo_mode


def select_records_for_screening(
    df: pd.DataFrame,
    selection_mode: str,
    n_records: int,
    random_seed: int | None,
) -> pd.DataFrame:
    sample_size = min(n_records, len(df))
    if selection_mode == "Random N records":
        return df.sample(n=sample_size, random_state=random_seed).copy()
    return df.head(sample_size).copy()


def main() -> None:
    st.set_page_config(page_title="Screening Triage Agent", layout="wide")
    st.title("Screening Triage Agent")
    st.caption("LLM-as-a-Judge / Agent-as-a-Judge scoping review screening MVP")

    model_name, demo_mode = render_sidebar()

    criteria_path = APP_DIR / "config" / "criteria.yaml"
    examples_path = APP_DIR / "config" / "examples.yaml"
    criteria = load_criteria(criteria_path)
    examples = load_examples(examples_path)

    with st.sidebar.expander("Loaded config", expanded=False):
        st.write(f"Criteria version: `{criteria.get('version', 'unknown')}`")
        st.write(f"Few-shot examples: `{len(examples)}`")

    uploaded_file = st.file_uploader("Upload Rayyan CSV/XLSX", type=["csv", "xlsx", "xls"])

    if uploaded_file is None:
        sample_path = APP_DIR / "data" / "sample_records.csv"
        st.info("Upload a CSV/XLSX file, or use the bundled sample to test the MVP.")
        if st.button("Load sample records"):
            st.session_state["input_df"] = pd.read_csv(sample_path)
            st.session_state["input_name"] = sample_path.name
        else:
            return
    else:
        try:
            st.session_state["input_df"] = load_records(uploaded_file, uploaded_file.name)
            st.session_state["input_name"] = uploaded_file.name
        except Exception as exc:
            st.error(f"Could not load file: {exc}")
            return

    df = st.session_state["input_df"]
    input_name = st.session_state.get("input_name", "uploaded file")
    columns = list(df.columns)

    if not columns:
        st.error("The input file has no columns.")
        return

    st.subheader("Input Preview")
    st.write(f"Loaded `{input_name}` with {len(df):,} records and {len(columns):,} columns.")
    st.dataframe(df.head(20), width="stretch")

    default_id = pick_default_column(columns, "key")
    default_title = pick_default_column(columns, "title")
    default_abstract = pick_default_column(columns, "abstract")

    col1, col2, col3 = st.columns(3)
    with col1:
        id_column = st.selectbox("ID column", columns, index=columns.index(default_id))
    with col2:
        title_column = st.selectbox("Title column", columns, index=columns.index(default_title))
    with col3:
        abstract_column = st.selectbox(
            "Abstract column",
            columns,
            index=columns.index(default_abstract),
        )

    st.subheader("Record Selection")
    selection_col1, selection_col2, selection_col3 = st.columns(3)
    with selection_col1:
        selection_mode = st.selectbox("Selection mode", SELECTION_MODES, index=0)
    with selection_col2:
        n_records = st.number_input(
            "Number of records",
            min_value=1,
            max_value=max(1, len(df)),
            value=min(10, max(1, len(df))),
            step=1,
        )
    random_seed = None
    with selection_col3:
        if selection_mode == "Random N records":
            random_seed = st.number_input("Random seed", value=42, step=1)

    selected_preview_df = select_records_for_screening(
        df=df,
        selection_mode=selection_mode,
        n_records=int(n_records),
        random_seed=int(random_seed) if random_seed is not None else None,
    )
    selected_record_ids = [
        normalize_record_value(row.get(id_column)) or str(index + 1)
        for index, row in selected_preview_df.iterrows()
    ]

    seed_display = random_seed if selection_mode == "Random N records" else "NA"
    st.write(
        f"Selected {len(selected_preview_df):,} records "
        f"using `{selection_mode}`; requested N={int(n_records):,}; seed=`{seed_display}`."
    )
    with st.expander("Selected record IDs", expanded=False):
        st.write(selected_record_ids)

    run_disabled = not demo_mode and not OpenRouterClient().api_key
    if run_disabled:
        st.warning("OPENROUTER_API_KEY is not set. Turn on demo mode or create a local .env file.")

    if st.button("Run screening", type="primary", disabled=run_disabled):
        selected_df = select_records_for_screening(
            df=df,
            selection_mode=selection_mode,
            n_records=int(n_records),
            random_seed=int(random_seed) if random_seed is not None else None,
        )
        records = prepare_screening_records(
            df=selected_df,
            id_column=id_column,
            title_column=title_column,
            abstract_column=abstract_column,
            limit=None,
        )

        if not records:
            st.error("No records to screen.")
            return

        progress_bar = st.progress(0)
        status_text = st.empty()

        def update_progress(done: int, total: int) -> None:
            progress_bar.progress(done / total)
            status_text.write(f"Screened {done}/{total} records")

        try:
            client = None if demo_mode else OpenRouterClient()
            results = screen_records(
                records=records,
                criteria=criteria,
                examples=examples,
                model_name=model_name,
                client=client,
                demo_mode=demo_mode,
                progress_callback=update_progress,
            )
        except Exception as exc:
            st.error(f"Screening failed: {exc}")
            return

        result_df = pd.DataFrame(results, columns=OUTPUT_COLUMNS)
        st.session_state["result_df"] = result_df
        st.session_state["selected_original_df"] = selected_df.copy()
        st.session_state["export_original_df"] = selected_df.copy()
        st.session_state["export_columns"] = {
            "id_column": id_column,
            "title_column": title_column,
            "abstract_column": abstract_column,
        }
        st.session_state["selection_metadata"] = {
            "selection_mode": selection_mode,
            "n_records_requested": int(n_records),
            "random_seed": int(random_seed) if random_seed is not None else "NA",
            "selected_record_count": len(selected_df),
        }
        st.success("Screening complete.")

    result_df = st.session_state.get("result_df")
    if result_df is not None:
        st.subheader("Results")
        st.dataframe(result_df, width="stretch")

        xlsx_bytes = dataframe_to_xlsx_bytes(result_df)
        st.download_button(
            label="Download XLSX",
            data=xlsx_bytes,
            file_name="screening_results.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        export_original_df = st.session_state.get(
            "selected_original_df",
            st.session_state.get("export_original_df", df.head(len(result_df)).copy()),
        )
        export_columns = st.session_state.get(
            "export_columns",
            {
                "id_column": id_column,
                "title_column": title_column,
                "abstract_column": abstract_column,
            },
        )
        all_results_df = build_all_results_dataframe(
            original_df=export_original_df,
            result_df=result_df,
            id_column=export_columns["id_column"],
            title_column=export_columns["title_column"],
            abstract_column=export_columns["abstract_column"],
        )
        selection_metadata = st.session_state.get("selection_metadata", {})
        for key, value in selection_metadata.items():
            all_results_df[key] = value

        human_review_queue_df = build_human_review_queue(all_results_df)
        criteria_version = str(result_df["criteria_version"].iloc[0]) if not result_df.empty else "unknown"

        st.subheader("Export Package")
        st.write(
            f"Human review queue: {len(human_review_queue_df):,} of {len(all_results_df):,} records."
        )

        all_results_filename = build_export_filename(
            "all_agent_results",
            "xlsx",
            criteria_version,
        )
        human_queue_filename = build_export_filename(
            "human_review_queue",
            "xlsx",
            criteria_version,
        )
        rayyan_filename = build_export_filename(
            "rayyan_human_review_queue_import",
            "csv",
            criteria_version,
        )
        zip_filename = build_export_filename(
            "export_package",
            "zip",
            criteria_version,
        )

        download_col1, download_col2 = st.columns(2)
        with download_col1:
            st.download_button(
                label="Download all_agent_results.xlsx",
                data=build_all_results_workbook(all_results_df),
                file_name=all_results_filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            st.download_button(
                label="Download rayyan_human_review_queue_import.csv",
                data=build_rayyan_human_review_queue_import(human_review_queue_df),
                file_name=rayyan_filename,
                mime="text/csv",
                disabled=human_review_queue_df.empty,
            )
        with download_col2:
            st.download_button(
                label="Download human_review_queue.xlsx",
                data=build_human_review_queue_workbook(human_review_queue_df),
                file_name=human_queue_filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                disabled=human_review_queue_df.empty,
            )
            st.download_button(
                label="Download export_package.zip",
                data=build_export_package_zip(all_results_df),
                file_name=zip_filename,
                mime="application/zip",
            )

        if human_review_queue_df.empty:
            st.info("No records currently meet the human review queue conditions.")


if __name__ == "__main__":
    main()
