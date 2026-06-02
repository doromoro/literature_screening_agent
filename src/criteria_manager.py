from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def load_yaml_file(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}

    if not isinstance(data, dict):
        raise ValueError(f"YAML file must contain a mapping: {path}")

    return data


def load_criteria(path: str | Path = "config/criteria.yaml") -> dict[str, Any]:
    criteria = load_yaml_file(path)
    criteria.setdefault("version", "unknown")
    criteria.setdefault("inclusion_criteria", [])
    criteria.setdefault("exclusion_criteria", [])
    criteria.setdefault("decision_guidance", {})
    return criteria


def load_examples(path: str | Path = "config/examples.yaml") -> list[dict[str, Any]]:
    data = load_yaml_file(path)
    examples = data.get("examples", [])

    if examples is None:
        return []
    if not isinstance(examples, list):
        raise ValueError("examples.yaml must contain an 'examples' list.")

    return examples
