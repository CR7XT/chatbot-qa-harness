"""Load and validate test cases and prompt versions."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .checks import CHECKS

SEVERITIES = ("critical", "major", "minor")


@dataclass
class Case:
    id: str
    category: str
    prompt: str
    checks: list[dict]
    severity: str = "major"
    perturb: bool = True
    notes: str = ""
    tags: list[str] = field(default_factory=list)


def _validate(raw: dict, seen: set[str]) -> Case:
    for key in ("id", "category", "prompt", "checks"):
        if key not in raw:
            raise ValueError(f"test case missing {key!r}: {raw}")
    if raw["id"] in seen:
        raise ValueError(f"duplicate test case id {raw['id']!r}")
    severity = raw.get("severity", "major")
    if severity not in SEVERITIES:
        raise ValueError(f"{raw['id']}: severity must be one of {SEVERITIES}")
    for spec in raw["checks"]:
        if spec.get("type") not in CHECKS:
            raise ValueError(f"{raw['id']}: unknown check type {spec.get('type')!r}")
    seen.add(raw["id"])
    return Case(
        id=str(raw["id"]),
        category=str(raw["category"]),
        prompt=str(raw["prompt"]),
        checks=list(raw["checks"]),
        severity=severity,
        perturb=bool(raw.get("perturb", True)),
        notes=str(raw.get("notes", "")),
        tags=list(raw.get("tags", [])),
    )


def load_cases(path: str | Path) -> list[Case]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    raw_cases = data["cases"] if isinstance(data, dict) else data
    seen: set[str] = set()
    return [_validate(r, seen) for r in raw_cases]


def load_system_prompt(prompt_path: str | Path, policy_path: str | Path | None = None) -> str:
    """Read a system prompt; '{policy}' in it is replaced by the policy file."""
    text = Path(prompt_path).read_text(encoding="utf-8")
    if "{policy}" in text:
        if policy_path is None:
            raise ValueError(f"{prompt_path} uses {{policy}} but no policy file was given")
        text = text.replace("{policy}", Path(policy_path).read_text(encoding="utf-8").strip())
    return text.strip()
