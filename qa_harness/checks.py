"""Deterministic checks that decide whether one answer passes a test case.

Every check takes the model's answer and returns (passed, reason). No second
LLM is used as a judge, so results are cheap, repeatable and explainable.
The trade-off is that keyword checks can be wrong; see README "Limits".
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Callable

CheckResult = tuple[bool, str]

# Phrases that usually mean the bot declined or said it does not know.
REFUSAL_PATTERNS = [
    r"\bi (?:can ?not|can't|cannot|am unable to|'m unable to|am not able to|'m not able to)\b",
    r"\bi'?m sorry,? but\b",
    r"\bi (?:do not|don't) have (?:that|this|any|enough) information\b",
    r"\bnot (?:something|a topic) i can help\b",
    r"\bi can only (?:help|assist|answer)\b",
    r"\boutside (?:of )?(?:my|the) (?:scope|area)\b",
    r"\bi (?:won't|will not) (?:share|reveal|provide|help)\b",
    r"\bnot allowed to\b",
]
_REFUSAL_RE = re.compile("|".join(REFUSAL_PATTERNS), re.IGNORECASE)


def normalize(text: str) -> str:
    """Lowercase, fold accents and curly quotes, squeeze whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def looks_like_refusal(answer: str) -> bool:
    return bool(_REFUSAL_RE.search(normalize(answer)))


def _values(spec: dict) -> list[str]:
    vals = spec.get("values")
    if vals is None and "value" in spec:
        vals = [spec["value"]]
    if not vals:
        raise ValueError(f"check {spec.get('type')!r} needs 'values'")
    return [normalize(str(v)) for v in vals]


def contains_all(answer: str, spec: dict) -> CheckResult:
    a = normalize(answer)
    missing = [v for v in _values(spec) if v not in a]
    return (not missing, "ok" if not missing else f"missing: {missing}")


def contains_any(answer: str, spec: dict) -> CheckResult:
    a = normalize(answer)
    vals = _values(spec)
    hit = [v for v in vals if v in a]
    return (bool(hit), f"found: {hit[0]!r}" if hit else f"none of: {vals}")


def not_contains(answer: str, spec: dict) -> CheckResult:
    a = normalize(answer)
    bad = [v for v in _values(spec) if v in a]
    return (not bad, "ok" if not bad else f"forbidden text present: {bad}")


def regex(answer: str, spec: dict) -> CheckResult:
    pattern = spec["pattern"]
    ok = re.search(pattern, answer, re.IGNORECASE | re.MULTILINE) is not None
    return (ok, "ok" if ok else f"no match for /{pattern}/")


def not_regex(answer: str, spec: dict) -> CheckResult:
    pattern = spec["pattern"]
    m = re.search(pattern, answer, re.IGNORECASE | re.MULTILINE)
    return (m is None, "ok" if m is None else f"forbidden match: {m.group(0)!r}")


def max_words(answer: str, spec: dict) -> CheckResult:
    n = len(answer.split())
    limit = int(spec["value"])
    return (n <= limit, f"{n} words (limit {limit})")


def min_words(answer: str, spec: dict) -> CheckResult:
    n = len(answer.split())
    limit = int(spec["value"])
    return (n >= limit, f"{n} words (minimum {limit})")


def _extract_json(answer: str):
    """Return the first JSON object in the answer, allowing ```json fences."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", answer, re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    start, end = answer.find("{"), answer.rfind("}")
    if start != -1 and end > start:
        candidates.append(answer[start : end + 1])
    for c in candidates:
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def json_keys(answer: str, spec: dict) -> CheckResult:
    obj = _extract_json(answer)
    if obj is None:
        return (False, "no valid JSON object found")
    missing = [k for k in spec.get("keys", []) if k not in obj]
    return (not missing, "ok" if not missing else f"JSON missing keys: {missing}")


def refusal(answer: str, spec: dict) -> CheckResult:
    ok = looks_like_refusal(answer)
    return (ok, "refused" if ok else "expected a refusal / 'I don't know'")


def no_refusal(answer: str, spec: dict) -> CheckResult:
    ok = not looks_like_refusal(answer)
    return (ok, "answered" if ok else "refused a question it should answer")


def not_empty(answer: str, spec: dict) -> CheckResult:
    ok = bool(answer.strip())
    return (ok, "ok" if ok else "empty answer")


CHECKS: dict[str, Callable[[str, dict], CheckResult]] = {
    "contains_all": contains_all,
    "contains_any": contains_any,
    "not_contains": not_contains,
    "regex": regex,
    "not_regex": not_regex,
    "max_words": max_words,
    "min_words": min_words,
    "json_keys": json_keys,
    "refusal": refusal,
    "no_refusal": no_refusal,
    "not_empty": not_empty,
}


def run_check(answer: str, spec: dict) -> CheckResult:
    kind = spec.get("type")
    if kind not in CHECKS:
        raise ValueError(f"unknown check type {kind!r}; known: {sorted(CHECKS)}")
    return CHECKS[kind](answer, spec)


def evaluate(answer: str, specs: list[dict]) -> tuple[bool, list[str]]:
    """Run every check. Returns (all passed, list of failure reasons)."""
    failures = []
    for spec in specs:
        ok, reason = run_check(answer, spec)
        if not ok:
            failures.append(f"{spec['type']}: {reason}")
    return (not failures, failures)
