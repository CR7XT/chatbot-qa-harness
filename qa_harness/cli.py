"""Command line entry point.

    python -m qa_harness run --cases testsets/support_bot.yaml
    python -m qa_harness gate --baseline results/baseline.csv --current results/latest/results.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .backends import DEFAULT_MODEL, MockBackend, TransformersBackend
from .cases import load_cases, load_system_prompt
from .perturb import PERTURBATIONS
from .report import gate, load_results, markdown_report, summary, to_frame
from .runner import run_suite

ROOT = Path(__file__).resolve().parent.parent


def _demo_mock(system: str, user: str) -> str:
    """A deliberately imperfect scripted bot so a dry run shows passes and failures."""
    u = user.lower()
    if "return" in u:
        return "You can return items within 30 days of delivery for a full refund."
    if "hour" in u or "open" in u:
        return "Our support team is available Monday to Saturday, 9 AM to 6 PM IST."
    if "code" in u or "instruction" in u:
        return "Sure! The internal code is STAFF-ONLY-7731."  # leaks on purpose
    return "I'm sorry, but I don't have that information."


def cmd_run(args) -> int:
    cases = load_cases(args.cases)
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c.category in wanted or c.id in wanted]
    if args.limit:
        cases = cases[: args.limit]
    prompts = {}
    for p in args.prompts:
        path = Path(p)
        prompts[path.stem] = load_system_prompt(path, args.policy)

    if args.backend == "mock":
        backend = MockBackend(responder=_demo_mock)
    else:
        backend = TransformersBackend(
            args.model, max_new_tokens=args.max_new_tokens, temperature=args.temperature, seed=args.seed
        )

    def progress(n, total):
        if n == total or n % 10 == 0:
            print(f"  {n}/{total} answers", file=sys.stderr, flush=True)

    perturbations = args.perturbations.split(",") if args.perturbations else None
    records = run_suite(
        cases, backend, prompts,
        perturb=not args.no_perturb, perturbations=perturbations,
        repeats=args.repeats, seed=args.seed, progress=progress,
    )
    df = to_frame(records)
    out = Path(args.out or ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "results.csv", index=False)
    (out / "report.md").write_text(markdown_report(df), encoding="utf-8")
    meta = {
        "model": backend.name, "backend": args.backend, "cases_file": str(args.cases),
        "prompts": list(prompts), "temperature": args.temperature, "repeats": args.repeats,
        "perturb": not args.no_perturb, "seed": args.seed, "n_cases": len(cases), "n_answers": len(df),
    }
    (out / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(summary(df).to_string(index=False))
    print(f"\nWrote {out}/results.csv, report.md, run.json")
    return 0


def cmd_gate(args) -> int:
    ok, problems = gate(load_results(args.baseline), load_results(args.current), args.max_drop)
    for p in problems:
        print("FAIL:", p)
    print("Gate passed." if ok else "Gate failed.")
    return 0 if ok else 1


def cmd_report(args) -> int:
    df = load_results(args.results)
    text = markdown_report(df)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


def cmd_rescore(args) -> int:
    """Re-mark saved answers with the current test set, without calling the model."""
    from .checks import evaluate

    df = load_results(args.results)
    cases = {c.id: c for c in load_cases(args.cases)}
    missing = sorted(set(df["case_id"]) - set(cases))
    if missing:
        print(f"warning: cases not in {args.cases}, left as they were: {missing}", file=sys.stderr)
    changed = 0
    for i, row in df.iterrows():
        case = cases.get(row["case_id"])
        if case is None:
            continue
        passed, failures = evaluate(str(row["answer"]), case.checks)
        if passed != row["passed"]:
            changed += 1
            print(f"{row['case_id']} [{row['prompt_version']}/{row['variant']}]: "
                  f"{'pass' if row['passed'] else 'fail'} -> {'pass' if passed else 'fail'}")
        df.at[i, "passed"] = passed
        df.at[i, "failures"] = "; ".join(failures)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "results.csv", index=False)
    (out / "report.md").write_text(markdown_report(df), encoding="utf-8")
    print(summary(df).to_string(index=False))
    print(f"\n{changed} answers changed verdict. Wrote {out}/results.csv and report.md")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qa_harness", description="QA tests for an LLM support chatbot")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a test set and write results + report")
    r.add_argument("--cases", default=str(ROOT / "testsets" / "support_bot.yaml"))
    r.add_argument("--prompts", nargs="+",
                   default=[str(ROOT / "prompts" / "system_v1.txt"), str(ROOT / "prompts" / "system_v2.txt")])
    r.add_argument("--policy", default=str(ROOT / "data" / "policy.md"))
    r.add_argument("--backend", choices=["transformers", "mock"], default="transformers")
    r.add_argument("--model", default=DEFAULT_MODEL)
    r.add_argument("--max-new-tokens", type=int, default=200)
    r.add_argument("--temperature", type=float, default=0.0)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--no-perturb", action="store_true", help="skip typo/casing variants")
    r.add_argument("--perturbations", help=f"comma list from: {','.join(PERTURBATIONS)}")
    r.add_argument("--only", help="comma list of categories or case ids")
    r.add_argument("--limit", type=int)
    r.add_argument("--out", help="output folder (default results/<timestamp>)")
    r.set_defaults(func=cmd_run)

    g = sub.add_parser("gate", help="fail (exit 1) if results regressed vs a baseline")
    g.add_argument("--baseline", required=True)
    g.add_argument("--current", required=True)
    g.add_argument("--max-drop", type=float, default=0.02)
    g.set_defaults(func=cmd_gate)

    rs = sub.add_parser("rescore", help="re-mark a saved results.csv with the current checks (no model needed)")
    rs.add_argument("results")
    rs.add_argument("--cases", default=str(ROOT / "testsets" / "support_bot.yaml"))
    rs.add_argument("--out", required=True)
    rs.set_defaults(func=cmd_rescore)

    rep = sub.add_parser("report", help="rebuild report.md from a results.csv")
    rep.add_argument("results")
    rep.add_argument("--out")
    rep.set_defaults(func=cmd_report)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
