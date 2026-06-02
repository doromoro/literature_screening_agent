from __future__ import annotations

import json
from typing import Any, Protocol

from src.output_schema import validate_model_output
from src.prompt_builder import PROMPT_VERSION, build_screening_prompt

OUTPUT_COLUMNS = [
    "record_id",
    "title",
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


class JsonCompletionClient(Protocol):
    def complete_json(self, prompt: str, model_name: str) -> str:
        ...


def make_demo_result(record: dict[str, str]) -> dict[str, Any]:
    text = f"{record.get('title', '')} {record.get('abstract', '')}".lower()
    include_terms = ["llm-as-a-judge", "language model", "judge", "judging", "evaluation"]
    agent_terms = ["agent", "agents", "agent-as-a-judge"]

    if any(term in text for term in include_terms):
        decision = "Include"
        reason = "Demo mode: title/abstract contains terms related to LLM judging or evaluation."
        matched_inclusion = ["I1", "I2"]
        matched_exclusion = []
        exclusion_code = "NA"
        exclusion_reason = "NA"
        labels = ["LLM-as-a-Judge"]
        needs_human_check = True
        human_check_reason = "Include suggestions require human review."
    elif any(term in text for term in agent_terms):
        decision = "Maybe"
        reason = "Demo mode: agent-related terms appear, but judging/evaluation relevance is uncertain."
        matched_inclusion = ["I1"]
        matched_exclusion = []
        exclusion_code = "NA"
        exclusion_reason = "NA"
        labels = ["Agent-as-a-Judge", "Unclear"]
        needs_human_check = True
        human_check_reason = "Maybe suggestions require human review."
    else:
        decision = "Exclude"
        reason = "Demo mode: no obvious LLM/agent judging relevance found."
        matched_inclusion = []
        matched_exclusion = ["E1"]
        exclusion_code = "E1"
        exclusion_reason = "Not about LLMs, agents, AI evaluation, or automated judging."
        labels = ["Unclear"]
        needs_human_check = False
        human_check_reason = "NA"

    return {
        "decision_suggestion": decision,
        "reason": reason,
        "exclusion_reason_code": exclusion_code,
        "exclusion_reason_if_any": exclusion_reason,
        "matched_inclusion_criteria": matched_inclusion,
        "matched_exclusion_criteria": matched_exclusion,
        "labels": labels,
        "needs_human_check": needs_human_check,
        "human_check_reason": human_check_reason,
    }


def parse_llm_json(raw_output: str) -> tuple[dict[str, Any], bool, str]:
    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        return {}, True, f"JSON parsing failed: {exc}"

    normalized, validation_errors = validate_model_output(parsed)
    if validation_errors:
        return normalized, True, "Schema validation failed: " + "; ".join(validation_errors)

    return normalized, False, ""


def normalize_result(
    record: dict[str, str],
    parsed: dict[str, Any],
    raw_json: str,
    model_name: str,
    criteria_version: str,
    parse_failed: bool = False,
    parse_error: str = "",
) -> dict[str, Any]:
    needs_human_check = bool(parsed.get("needs_human_check", False)) or parse_failed
    human_check_reason = parsed.get("human_check_reason", "")
    if parse_failed:
        human_check_reason = parse_error

    result = {
        "record_id": record.get("record_id", "NA"),
        "title": record.get("title", "NA"),
        "decision_suggestion": parsed.get("decision_suggestion", "Maybe" if parse_failed else "NA"),
        "reason": parsed.get("reason", "NA"),
        "exclusion_reason_code": parsed.get("exclusion_reason_code", "NA"),
        "exclusion_reason_if_any": parsed.get("exclusion_reason_if_any", "NA"),
        "matched_inclusion_criteria": parsed.get("matched_inclusion_criteria", []),
        "matched_exclusion_criteria": parsed.get("matched_exclusion_criteria", []),
        "labels": parsed.get("labels", []),
        "needs_human_check": needs_human_check,
        "human_check_reason": human_check_reason,
        "model_name": model_name,
        "criteria_version": criteria_version,
        "prompt_version": PROMPT_VERSION,
        "raw_json": raw_json,
    }

    for key in ["matched_inclusion_criteria", "matched_exclusion_criteria", "labels"]:
        if isinstance(result[key], list):
            result[key] = json.dumps(result[key], ensure_ascii=False)
        elif result[key] is None:
            result[key] = "[]"
        else:
            result[key] = str(result[key]) or "[]"

    return {column: result.get(column, "") for column in OUTPUT_COLUMNS}


def screen_record(
    record: dict[str, str],
    criteria: dict[str, Any],
    examples: list[dict[str, Any]],
    model_name: str,
    client: JsonCompletionClient | None = None,
    demo_mode: bool = False,
) -> dict[str, Any]:
    criteria_version = str(criteria.get("version", "unknown"))

    if demo_mode:
        demo_result = make_demo_result(record)
        return normalize_result(
            record=record,
            parsed=demo_result,
            raw_json=json.dumps(demo_result, ensure_ascii=False),
            model_name=f"{model_name} (demo)",
            criteria_version=criteria_version,
        )

    if client is None:
        raise ValueError("client is required when demo_mode is False.")

    prompt = build_screening_prompt(record, criteria, examples)
    raw_output = client.complete_json(prompt, model_name)
    parsed, parse_failed, parse_error = parse_llm_json(raw_output)

    return normalize_result(
        record=record,
        parsed=parsed,
        raw_json=raw_output,
        model_name=model_name,
        criteria_version=criteria_version,
        parse_failed=parse_failed,
        parse_error=parse_error,
    )


def screen_records(
    records: list[dict[str, str]],
    criteria: dict[str, Any],
    examples: list[dict[str, Any]],
    model_name: str,
    client: JsonCompletionClient | None = None,
    demo_mode: bool = False,
    progress_callback: Any | None = None,
) -> list[dict[str, Any]]:
    results = []
    total = len(records)

    for index, record in enumerate(records, start=1):
        results.append(
            screen_record(
                record=record,
                criteria=criteria,
                examples=examples,
                model_name=model_name,
                client=client,
                demo_mode=demo_mode,
            )
        )
        if progress_callback:
            progress_callback(index, total)

    return results
