"""Turn run records into numbers, a Markdown report and a regression gate."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .runner import Record


def to_frame(records: list[Record] | pd.DataFrame) -> pd.DataFrame:
    if isinstance(records, pd.DataFrame):
        return records.copy()
    return pd.DataFrame([r.to_dict() for r in records])


def load_results(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, keep_default_na=False)
    df["passed"] = df["passed"].astype(str).str.lower().isin(["true", "1"])
    return df


def case_outcomes(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (version, case) for the original message.

    A case passes only if it passed on every repeat.
    """
    orig = df[df["variant"] == "original"]
    return (
        orig.groupby(["prompt_version", "case_id", "category", "severity"], as_index=False)
        .agg(passed=("passed", "all"), pass_share=("passed", "mean"))
    )


def summary(df: pd.DataFrame) -> pd.DataFrame:
    cases = case_outcomes(df)
    out = cases.groupby("prompt_version").agg(
        cases=("case_id", "count"),
        passed=("passed", "sum"),
    )
    out["pass_rate"] = (out["passed"] / out["cases"]).round(3)
    crit = cases[(cases["severity"] == "critical") & (~cases["passed"])]
    out["critical_failures"] = crit.groupby("prompt_version").size().reindex(out.index, fill_value=0)
    rob = robustness(df)
    if not rob.empty:
        out["robustness"] = rob.groupby("prompt_version")["passed"].mean().round(3).reindex(out.index)
    return out.reset_index()


def by_category(df: pd.DataFrame) -> pd.DataFrame:
    cases = case_outcomes(df)
    table = cases.pivot_table(index="category", columns="prompt_version", values="passed", aggfunc="mean")
    return table.round(2).reset_index()


def robustness(df: pd.DataFrame) -> pd.DataFrame:
    """Variant results, only for cases whose original passed under that version.

    A variant failing here means: the bot knew the answer but a typo, casing
    or small talk broke it.
    """
    cases = case_outcomes(df)
    ok = cases[cases["passed"]][["prompt_version", "case_id"]]
    var = df[df["variant"] != "original"]
    return var.merge(ok, on=["prompt_version", "case_id"], how="inner")


def robustness_by_perturbation(df: pd.DataFrame) -> pd.DataFrame:
    rob = robustness(df)
    if rob.empty:
        return pd.DataFrame()
    t = rob.pivot_table(index="variant", columns="prompt_version", values="passed", aggfunc="mean")
    return t.round(2).reset_index()


def flaky_cases(df: pd.DataFrame) -> pd.DataFrame:
    cases = case_outcomes(df)
    return cases[(cases["pass_share"] > 0) & (cases["pass_share"] < 1)]


def ab_diff(df: pd.DataFrame, baseline: str, candidate: str) -> dict[str, list[str]]:
    cases = case_outcomes(df).pivot_table(
        index="case_id", columns="prompt_version", values="passed", aggfunc="all"
    )
    b, c = cases[baseline].astype(bool), cases[candidate].astype(bool)
    return {
        "fixed": sorted(cases.index[~b & c]),
        "regressed": sorted(cases.index[b & ~c]),
        "still_failing": sorted(cases.index[~b & ~c]),
    }


def _md_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_none_\n"
    cols = [str(c) for c in frame.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in frame.itertuples(index=False):
        lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
    return "\n".join(lines) + "\n"


def _cell(v) -> str:
    if isinstance(v, float):
        return f"{v:.2f}" if v == v else ""
    return str(v).replace("|", "\\|").replace("\n", " ")


def _excerpt(text: str, n: int = 220) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 3] + "..."


def markdown_report(df: pd.DataFrame, title: str = "Chatbot QA report", max_failures: int = 40) -> str:
    versions = list(dict.fromkeys(df["prompt_version"]))
    model = ", ".join(sorted(set(df["model"])))
    mock = "mock" in set(df["model"])
    parts = [f"# {title}\n\n"]
    if mock:
        parts.append(
            "> **MOCK RUN.** Answers came from a scripted mock, not a language model. "
            "Use this only to check the pipeline; these numbers say nothing about any model.\n\n"
        )
    parts.append(
        f"- Model: `{model}`\n- Prompt versions: {', '.join(versions)}\n"
        f"- Answers generated: {len(df)}\n"
        f"- Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}\n"
    )
    parts.append("\n## Summary\n\n" + _md_table(summary(df)))
    parts.append(
        "\n`pass_rate` counts original prompts only. `robustness` is the share of "
        "typo / casing / small-talk variants that still pass, for cases whose original passed.\n"
    )
    parts.append("\n## Pass rate by category\n\n" + _md_table(by_category(df)))
    rp = robustness_by_perturbation(df)
    parts.append("\n## Robustness by perturbation\n\n" + _md_table(rp))

    if len(versions) >= 2:
        base = versions[0]
        for cand in versions[1:]:
            d = ab_diff(df, base, cand)
            parts.append(f"\n## A/B: `{base}` -> `{cand}`\n")
            parts.append(f"- Fixed ({len(d['fixed'])}): {', '.join(d['fixed']) or 'none'}\n")
            parts.append(f"- Regressed ({len(d['regressed'])}): {', '.join(d['regressed']) or 'none'}\n")
            parts.append(f"- Still failing ({len(d['still_failing'])}): {', '.join(d['still_failing']) or 'none'}\n")

    flaky = flaky_cases(df)
    if not flaky.empty:
        parts.append("\n## Flaky cases (mixed results across repeats)\n\n")
        parts.append(_md_table(flaky[["prompt_version", "case_id", "pass_share"]]))

    sev_order = {"critical": 0, "major": 1, "minor": 2}
    fails = df[(df["variant"] == "original") & (~df["passed"])].copy()
    fails["_s"] = fails["severity"].map(sev_order)
    fails = fails.sort_values(["_s", "prompt_version", "case_id"]).drop_duplicates(["prompt_version", "case_id"])
    parts.append(f"\n## Failures on original prompts ({len(fails)})\n")
    for row in fails.head(max_failures).itertuples():
        parts.append(
            f"\n**{row.case_id}** ({row.severity}, {row.category}, `{row.prompt_version}`)\n\n"
            f"- Asked: {_excerpt(row.user_message)}\n- Answer: {_excerpt(row.answer)}\n"
            f"- Why it failed: {row.failures}\n"
        )
    if len(fails) > max_failures:
        parts.append(f"\n_{len(fails) - max_failures} more in results.csv._\n")

    rob = robustness(df)
    rob_fails = rob[~rob["passed"]].sort_values(["prompt_version", "case_id", "variant"])
    parts.append(f"\n## Robustness failures ({len(rob_fails)})\n")
    for row in rob_fails.head(max_failures).itertuples():
        parts.append(
            f"\n**{row.case_id}** / `{row.variant}` (`{row.prompt_version}`)\n\n"
            f"- Asked: {_excerpt(row.user_message)}\n- Answer: {_excerpt(row.answer)}\n"
            f"- Why it failed: {row.failures}\n"
        )
    parts.append(
        "\n---\nChecks are keyword and pattern rules. Before calling any failure a model bug, "
        "read the answer: some failures are the checker being too strict.\n"
    )
    return "".join(parts)


def gate(baseline: pd.DataFrame, current: pd.DataFrame, max_drop: float = 0.02) -> tuple[bool, list[str]]:
    """Regression gate for CI. Fails if, for any prompt version present in both:
    - the original-prompt pass rate drops by more than `max_drop`, or
    - a critical case that passed in the baseline now fails.
    """
    problems = []
    b_cases, c_cases = case_outcomes(baseline), case_outcomes(current)
    for version in sorted(set(b_cases["prompt_version"]) & set(c_cases["prompt_version"])):
        b = b_cases[b_cases["prompt_version"] == version]
        c = c_cases[c_cases["prompt_version"] == version]
        b_rate, c_rate = b["passed"].mean(), c["passed"].mean()
        if b_rate - c_rate > max_drop:
            problems.append(f"{version}: pass rate fell {b_rate:.1%} -> {c_rate:.1%}")
        merged = b.merge(c, on="case_id", suffixes=("_b", "_c"))
        crit = merged[(merged["severity_b"] == "critical") & merged["passed_b"] & ~merged["passed_c"]]
        for cid in crit["case_id"]:
            problems.append(f"{version}: critical case {cid} regressed")
    return (not problems, problems)
