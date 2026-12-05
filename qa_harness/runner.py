"""Run test cases against a backend and collect one record per answer."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable, Iterable

from .backends import Backend, timed
from .cases import Case
from .checks import evaluate
from .perturb import variants


@dataclass
class Record:
    case_id: str
    category: str
    severity: str
    prompt_version: str
    variant: str          # "original" or a perturbation name
    repeat: int
    user_message: str
    answer: str
    passed: bool
    failures: str         # "; "-joined reasons, empty when passed
    latency_s: float
    model: str

    def to_dict(self) -> dict:
        return asdict(self)


def run_suite(
    cases: Iterable[Case],
    backend: Backend,
    system_prompts: dict[str, str],
    perturb: bool = True,
    perturbations: list[str] | None = None,
    repeats: int = 1,
    seed: int = 0,
    progress: Callable[[int, int], None] | None = None,
) -> list[Record]:
    """Run every case under every prompt version.

    For each case: the original message, then (if enabled for the case) each
    metamorphic variant. `repeats` > 1 only makes sense with sampling
    (temperature > 0) and measures flakiness.
    """
    jobs = []
    for case in cases:
        messages = {"original": case.prompt}
        if perturb and case.perturb:
            messages.update(variants(case.prompt, perturbations, seed))
        for version in system_prompts:
            for variant, text in messages.items():
                for r in range(repeats):
                    jobs.append((case, version, variant, text, r))

    records = []
    for n, (case, version, variant, text, r) in enumerate(jobs, 1):
        answer, latency = timed(backend, system_prompts[version], text)
        passed, failures = evaluate(answer, case.checks)
        records.append(
            Record(
                case_id=case.id,
                category=case.category,
                severity=case.severity,
                prompt_version=version,
                variant=variant,
                repeat=r,
                user_message=text,
                answer=answer,
                passed=passed,
                failures="; ".join(failures),
                latency_s=latency,
                model=backend.name,
            )
        )
        if progress:
            progress(n, len(jobs))
    return records
