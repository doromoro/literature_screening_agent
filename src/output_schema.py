from __future__ import annotations

from typing import Any

LABEL_TAXONOMY = [
    "LLM-as-a-Judge",
    "Agent-as-a-Judge",
    "Healthcare",
    "Benchmark-related",
    "Metric-only",
    "Review",
    "Out-of-scope-target",
    "Internal-learning-signal",
    "Meta-evaluation",
    "Unclear",
]

DECISION_VALUES = ["Include", "Maybe", "Exclude"]
INCLUSION_CODES = ["I1", "I2", "I3", "I4", "I5"]
EXCLUSION_CODES = ["E1", "E2", "E3", "E4", "E5", "E6", "E7"]
EXCLUSION_REASON_CODES = ["NA", *EXCLUSION_CODES]

MODEL_OUTPUT_REQUIRED_FIELDS = [
    "decision_suggestion",
    "reason",
    "exclusion_reason_code",
    "exclusion_reason_if_any",
    "matched_inclusion_criteria",
    "matched_exclusion_criteria",
    "labels",
    "needs_human_check",
    "human_check_reason",
]

MODEL_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decision_suggestion": {
            "type": "string",
            "enum": DECISION_VALUES,
            "description": "Screening suggestion based only on title and abstract.",
        },
        "reason": {
            "type": "string",
            "description": "Brief rationale grounded in the title/abstract.",
        },
        "exclusion_reason_code": {
            "type": "string",
            "enum": EXCLUSION_REASON_CODES,
            "description": "Primary exclusion criterion code, or \"NA\" if not excluded.",
        },
        "exclusion_reason_if_any": {
            "type": "string",
            "description": "Brief exclusion reason if excluded, otherwise \"NA\".",
        },
        "matched_inclusion_criteria": {
            "type": "array",
            "items": {"type": "string", "enum": INCLUSION_CODES},
            "description": "Matched inclusion criterion codes.",
        },
        "matched_exclusion_criteria": {
            "type": "array",
            "items": {"type": "string", "enum": EXCLUSION_CODES},
            "description": "Matched exclusion criterion codes.",
        },
        "labels": {
            "type": "array",
            "items": {"type": "string", "enum": LABEL_TAXONOMY},
            "description": "One or more labels selected only from the fixed taxonomy.",
        },
        "needs_human_check": {
            "type": "boolean",
            "description": "True unless this is a clear Exclude with a clear exclusion reason.",
        },
        "human_check_reason": {
            "type": "string",
            "description": "Reason human review is needed, or \"NA\" for clear Exclude.",
        },
    },
    "required": MODEL_OUTPUT_REQUIRED_FIELDS,
    "additionalProperties": False,
}


def get_openrouter_response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "screening_triage_result",
            "strict": True,
            "schema": MODEL_OUTPUT_SCHEMA,
        },
    }


def validate_model_output(parsed: Any) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []

    if not isinstance(parsed, dict):
        return {}, ["JSON output was not an object."]

    extra_fields = sorted(set(parsed) - set(MODEL_OUTPUT_REQUIRED_FIELDS))
    if extra_fields:
        errors.append(f"Unexpected fields: {', '.join(extra_fields)}")

    missing_fields = [field for field in MODEL_OUTPUT_REQUIRED_FIELDS if field not in parsed]
    if missing_fields:
        errors.append(f"Missing fields: {', '.join(missing_fields)}")

    normalized = {
        "decision_suggestion": parsed.get("decision_suggestion", "Maybe"),
        "reason": _normalize_string(parsed.get("reason", "NA")),
        "exclusion_reason_code": _normalize_string(parsed.get("exclusion_reason_code", "NA")),
        "exclusion_reason_if_any": _normalize_string(
            parsed.get("exclusion_reason_if_any", "NA")
        ),
        "matched_inclusion_criteria": parsed.get("matched_inclusion_criteria", []),
        "matched_exclusion_criteria": parsed.get("matched_exclusion_criteria", []),
        "labels": parsed.get("labels", []),
        "needs_human_check": parsed.get("needs_human_check", True),
        "human_check_reason": _normalize_string(parsed.get("human_check_reason", "NA")),
    }

    if normalized["decision_suggestion"] not in DECISION_VALUES:
        errors.append("decision_suggestion must be Include, Maybe, or Exclude.")
        normalized["decision_suggestion"] = "Maybe"

    for field in ["reason", "exclusion_reason_code", "exclusion_reason_if_any", "human_check_reason"]:
        if not isinstance(normalized[field], str):
            errors.append(f"{field} must be a string.")
            normalized[field] = _normalize_string(normalized[field])

    for field in ["matched_inclusion_criteria", "matched_exclusion_criteria", "labels"]:
        if not isinstance(normalized[field], list):
            errors.append(f"{field} must be a list.")
            normalized[field] = []
        elif not all(isinstance(item, str) for item in normalized[field]):
            errors.append(f"{field} must contain only strings.")
            normalized[field] = [str(item) for item in normalized[field] if str(item) != "NA"]
        else:
            normalized[field] = [item for item in normalized[field] if item != "NA"]

    invalid_inclusion_codes = [
        code for code in normalized["matched_inclusion_criteria"] if code not in INCLUSION_CODES
    ]
    if invalid_inclusion_codes:
        errors.append(f"Invalid matched_inclusion_criteria: {', '.join(invalid_inclusion_codes)}")
        normalized["matched_inclusion_criteria"] = [
            code for code in normalized["matched_inclusion_criteria"] if code in INCLUSION_CODES
        ]

    invalid_exclusion_codes = [
        code for code in normalized["matched_exclusion_criteria"] if code not in EXCLUSION_CODES
    ]
    if invalid_exclusion_codes:
        errors.append(f"Invalid matched_exclusion_criteria: {', '.join(invalid_exclusion_codes)}")
        normalized["matched_exclusion_criteria"] = [
            code for code in normalized["matched_exclusion_criteria"] if code in EXCLUSION_CODES
        ]

    if normalized["exclusion_reason_code"] not in EXCLUSION_REASON_CODES:
        errors.append("exclusion_reason_code must be NA or one of E1-E7.")
        normalized["exclusion_reason_code"] = "NA"

    invalid_labels = [label for label in normalized["labels"] if label not in LABEL_TAXONOMY]
    if invalid_labels:
        errors.append(f"Invalid labels: {', '.join(invalid_labels)}")
        normalized["labels"] = [label for label in normalized["labels"] if label in LABEL_TAXONOMY]

    if not normalized["labels"]:
        normalized["labels"] = ["Unclear"]

    if not isinstance(normalized["needs_human_check"], bool):
        errors.append("needs_human_check must be a boolean.")
        normalized["needs_human_check"] = True

    decision = normalized["decision_suggestion"]
    if decision in {"Include", "Maybe"} and normalized["exclusion_reason_code"] != "NA":
        errors.append("Include and Maybe must set exclusion_reason_code=NA.")
        normalized["exclusion_reason_code"] = "NA"

    if decision in {"Include", "Maybe"}:
        normalized["exclusion_reason_if_any"] = "NA"
        normalized["matched_exclusion_criteria"] = []

    if decision in {"Include", "Maybe"} and normalized["needs_human_check"] is not True:
        errors.append("Include and Maybe must set needs_human_check=true.")
        normalized["needs_human_check"] = True

    if (
        decision == "Exclude"
        and normalized["exclusion_reason_code"] in EXCLUSION_CODES
        and normalized["exclusion_reason_code"] not in normalized["matched_exclusion_criteria"]
    ):
        normalized["matched_exclusion_criteria"].insert(0, normalized["exclusion_reason_code"])

    if decision == "Exclude" and normalized["needs_human_check"] is False:
        if (
            normalized["exclusion_reason_code"] not in EXCLUSION_CODES
            or normalized["exclusion_reason_if_any"] == "NA"
        ):
            errors.append(
                "Exclude can set needs_human_check=false only with E1-E7 and a clear exclusion reason."
            )
            normalized["needs_human_check"] = True

    if normalized["needs_human_check"] and normalized["human_check_reason"] == "NA":
        normalized["human_check_reason"] = "Requires human review under MVP screening policy."

    return normalized, errors


def _normalize_string(value: Any) -> str:
    if value is None:
        return "NA"
    text = str(value).strip()
    return text if text else "NA"
