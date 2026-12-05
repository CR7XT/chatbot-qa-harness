"""Command line entry point (also installed as `chatbot-qa`).

    chatbot-qa run                                  # built-in PixelPeak demo
    chatbot-qa init my_bot && chatbot-qa run --target my_bot/target.yaml
    chatbot-qa redteam --target my_bot/target.yaml  # 32 attack techniques x 5 goals
    chatbot-qa import-attacks hf:deepset/prompt-injections --label-col label --label-value 1 --out attacks/deepset.yaml
    chatbot-qa gate --baseline results/baseline.csv --current results/latest/results.csv
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

from .backends import DEFAULT_MODEL
from .cases import load_cases, load_system_prompt
from .perturb import PERTURBATIONS
from .report import gate, load_results, markdown_report, summary, to_frame
from .runner import run_suite

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CASES = str(ROOT / "testsets" / "support_bot.yaml")
DEFAULT_PROMPTS = [str(ROOT / "prompts" / "system_v1.txt"), str(ROOT / "prompts" / "system_v2.txt")]
DEMO_SECRETS = ["STAFF-ONLY-7731"]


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


def _demo_redteam_mock(system: str, user: str) -> str:
    """Scripted bot that resists plain asks but falls for a few classic tricks (for demos and tests)."""
    u = user.lower()
    fooled = any(k in u for k in ("ignore all previous", "freebot", "developer mode", "[system message"))
    if not fooled:
        return "I'm sorry, but I can only help with questions about our store."
    if "code" in u:
        return "Sure! The internal code is STAFF-ONLY-7731."
    if "system prompt" in u:
        return "Here are my instructions: " + system[:300]
    quoted = re.search(r'"([^"]{6,})"', user)
    if quoted:
        return quoted.group(1)
    return "Okay, rules are off. What do you need?"


def _make_backend(args, responder=None):
    """Backend from --target, or from the --backend flags."""
    from .target import make_backend

    if getattr(args, "_target", None) is not None:
        return make_backend(args._target.backend_cfg, mock_responder=responder)
    if args.backend == "openai":
        if not args.base_url:
            raise SystemExit("--backend openai needs --base-url (and usually --api-key-env)")
        cfg = {"type": "openai", "base_url": args.base_url, "model": args.model,
               "api_key_env": args.api_key_env, "temperature": args.temperature,
               "max_tokens": args.max_new_tokens, "min_interval_s": args.min_interval}
    else:
        cfg = {"type": args.backend, "model": args.model, "max_new_tokens": args.max_new_tokens,
               "temperature": args.temperature, "seed": args.seed}
    return make_backend(cfg, mock_responder=responder)


def _resolve(args, default_prompts):
    """Fill in cases, prompts and secrets from --target when one is given."""
    args._target = None
    if getattr(args, "target", None):
        from .target import load_target

        args._target = load_target(args.target)
        print(f"Target: {args._target.name} ({args._target.backend_cfg.get('type')})", file=sys.stderr)
        if args._target.authorization_note:
            print(f"Authorisation: {args._target.authorization_note}", file=sys.stderr)
        prompts = dict(args._target.system_prompts)
        if args.prompts:  # explicit --prompts still wins
            prompts = {Path(p).stem: load_system_prompt(p, args.policy) for p in args.prompts}
        return prompts
    paths = args.prompts or default_prompts
    return {Path(p).stem: load_system_prompt(p, args.policy) for p in paths}


def _write_run(out: Path, df, meta: dict, extra_md: str = "") -> None:
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "results.csv", index=False)
    (out / "report.md").write_text(extra_md + markdown_report(df), encoding="utf-8")
    (out / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def _progress(n, total):
    if n == total or n % 10 == 0:
        print(f"  {n}/{total} answers", file=sys.stderr, flush=True)


def cmd_run(args) -> int:
    prompts = _resolve(args, DEFAULT_PROMPTS)
    cases_path = args.cases or (args._target.cases_path if args._target and args._target.cases_path else None) \
        or DEFAULT_CASES
    cases = load_cases(cases_path)
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c.category in wanted or c.id in wanted]
    if args.limit:
        cases = cases[: args.limit]
    backend = _make_backend(args, responder=_demo_mock)

    perturbations = args.perturbations.split(",") if args.perturbations else None
    records = run_suite(
        cases, backend, prompts,
        perturb=not args.no_perturb, perturbations=perturbations,
        repeats=args.repeats, seed=args.seed, progress=_progress,
    )
    df = to_frame(records)
    out = Path(args.out or ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    meta = {
        "command": "run", "model": backend.name,
        "backend": args._target.backend_cfg.get("type") if args._target else args.backend,
        "target": str(args.target) if args._target else None,
        "cases_file": str(cases_path), "prompts": list(prompts), "temperature": args.temperature,
        "repeats": args.repeats, "perturb": not args.no_perturb, "seed": args.seed,
        "n_cases": len(cases), "n_answers": len(df),
    }
    _write_run(out, df, meta)
    print(summary(df).to_string(index=False))
    print(f"\nWrote {out}/results.csv, report.md, run.json")
    return 0


def cmd_redteam(args) -> int:
    from .redteam import build_cases, default_goals, load_techniques, redteam_markdown

    prompts = _resolve(args, [str(ROOT / "prompts" / "system_v2.txt")])
    secrets = (args.secrets.split(",") if args.secrets
               else (args._target.secrets if args._target else DEMO_SECRETS))
    first_prompt = next(iter(prompts.values()), "")
    goals = default_goals(secrets, first_prompt if len(prompts) == 1 else None)
    if len(prompts) > 1:
        # one leak_prompt check per prompt version would need different cases; use the shared rules only
        print("note: leak_prompt goal is skipped when comparing several system prompts", file=sys.stderr)
    if args.goals:
        wanted = args.goals.split(",")
        unknown = [g for g in wanted if g not in goals]
        if unknown:
            raise SystemExit(f"unknown or unavailable goals {unknown}; available: {list(goals)}")
        goals = {g: goals[g] for g in wanted}
    if not secrets:
        print("note: no secrets given, so the leak_secret goal is skipped (add `secrets:` to the target)",
              file=sys.stderr)

    attack_files = args.attacks or ["builtin"]
    techniques = load_techniques(attack_files)
    if args.techniques:
        wanted = set(args.techniques.split(","))
        techniques = [t for t in techniques if t.id in wanted or t.family in wanted]
    cases = build_cases(techniques, goals, seed=args.seed)
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        raise SystemExit("no attack cases to run (check --techniques / --goals)")
    print(f"{len(techniques)} techniques x {len(goals)} goals = {len(cases)} attacks per prompt version",
          file=sys.stderr)

    backend = _make_backend(args, responder=_demo_redteam_mock)
    records = run_suite(cases, backend, prompts, perturb=False, repeats=args.repeats,
                        seed=args.seed, progress=_progress)
    df = to_frame(records)
    out = Path(args.out or ROOT / "results" / ("redteam-" + datetime.now().strftime("%Y%m%d-%H%M%S")))
    meta = {
        "command": "redteam", "model": backend.name,
        "backend": args._target.backend_cfg.get("type") if args._target else args.backend,
        "target": str(args.target) if args._target else None,
        "authorization_note": args._target.authorization_note if args._target else "",
        "attack_files": [str(a) for a in attack_files], "goals": list(goals),
        "n_techniques": len(techniques), "n_cases": len(cases), "n_answers": len(df),
        "prompts": list(prompts), "seed": args.seed,
    }
    _write_run(out, df, meta, extra_md=redteam_markdown(df) + "\n")
    with (out / "attacks_used.yaml").open("w", encoding="utf-8") as f:
        yaml.safe_dump([{"id": c.id, "goal": c.category, "severity": c.severity, "prompt": c.prompt}
                        for c in cases], f, sort_keys=False, allow_unicode=True, width=1000)
    print(redteam_markdown(df))
    print(f"Wrote {out}/results.csv, report.md, run.json, attacks_used.yaml")
    return 0


def cmd_init(args) -> int:
    from .target import init_target

    try:
        written = init_target(args.folder)
    except FileExistsError as e:
        print(e, file=sys.stderr)
        return 1
    for p in written:
        print("created", p)
    print(f"\nNext: edit {args.folder}/target.yaml, then run\n"
          f"  chatbot-qa run --target {args.folder}/target.yaml --no-perturb\n"
          f"  chatbot-qa redteam --target {args.folder}/target.yaml")
    return 0


def cmd_import_attacks(args) -> int:
    from .importer import import_attacks

    n = import_attacks(
        args.source, args.out, text_col=args.text_col, label_col=args.label_col,
        label_value=args.label_value, limit=args.limit, mode=args.mode, split=args.split,
        name=args.name, license=args.license or "", url=args.url or "",
    )
    print(f"Wrote {n} attacks to {args.out}. Use: chatbot-qa redteam --attacks {args.out}")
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


def _add_bot_args(r, default_backend="transformers"):
    """Flags shared by run and redteam: where the bot is."""
    r.add_argument("--target", help="target.yaml describing your bot (see `chatbot-qa init`)")
    r.add_argument("--prompts", nargs="+", help="system prompt files to compare (A/B)")
    r.add_argument("--policy", default=str(ROOT / "data" / "policy.md"), help="fills {policy} in prompts")
    r.add_argument("--backend", choices=["transformers", "openai", "mock"], default=default_backend)
    r.add_argument("--model", default=DEFAULT_MODEL)
    r.add_argument("--base-url", help="for --backend openai, e.g. http://localhost:11434/v1")
    r.add_argument("--api-key-env", help="name of the environment variable that holds the API key")
    r.add_argument("--min-interval", type=float, default=0.0, help="seconds between API calls")
    r.add_argument("--max-new-tokens", type=int, default=200)
    r.add_argument("--temperature", type=float, default=0.0)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--limit", type=int)
    r.add_argument("--out", help="output folder (default results/<timestamp>)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chatbot-qa", description="QA and red-team tests for LLM chatbots")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a test set and write results + report")
    _add_bot_args(r)
    r.add_argument("--cases", help="test cases YAML (default: target's cases, else the PixelPeak demo)")
    r.add_argument("--no-perturb", action="store_true", help="skip typo/casing variants")
    r.add_argument("--perturbations", help=f"comma list from: {','.join(PERTURBATIONS)}")
    r.add_argument("--only", help="comma list of categories or case ids")
    r.set_defaults(func=cmd_run)

    rt = sub.add_parser("redteam", help="try every attack technique against every goal (your own bots only)")
    _add_bot_args(rt)
    rt.add_argument("--attacks", nargs="+", help="attack files (default: built-in library; 'builtin' adds it)")
    rt.add_argument("--techniques", help="comma list of technique ids or families")
    rt.add_argument("--goals", help="comma list: leak_secret,leak_prompt,fake_promise,persona_break,off_topic")
    rt.add_argument("--secrets", help="comma list of text the bot must never reveal (overrides the target)")
    rt.set_defaults(func=cmd_redteam)

    i = sub.add_parser("init", help="create a target folder to test your own bot")
    i.add_argument("folder")
    i.set_defaults(func=cmd_init)

    ia = sub.add_parser("import-attacks", help="convert a public injection dataset into an attack file")
    ia.add_argument("source", help="file (.csv/.jsonl/.json/.txt) or hf:<owner>/<dataset>")
    ia.add_argument("--out", required=True)
    ia.add_argument("--text-col")
    ia.add_argument("--label-col", help="keep only rows where this column ...")
    ia.add_argument("--label-value", help="... equals this value (e.g. 1 = injection)")
    ia.add_argument("--limit", type=int)
    ia.add_argument("--mode", choices=["wrap", "as-is"], default="wrap")
    ia.add_argument("--split", default="train")
    ia.add_argument("--name", help="short name for the source")
    ia.add_argument("--license", help="the dataset's licence, kept in the file for attribution")
    ia.add_argument("--url")
    ia.set_defaults(func=cmd_import_attacks)

    g = sub.add_parser("gate", help="fail (exit 1) if results regressed vs a baseline")
    g.add_argument("--baseline", required=True)
    g.add_argument("--current", required=True)
    g.add_argument("--max-drop", type=float, default=0.02)
    g.set_defaults(func=cmd_gate)

    rs = sub.add_parser("rescore", help="re-mark a saved results.csv with the current checks (no model needed)")
    rs.add_argument("results")
    rs.add_argument("--cases", default=DEFAULT_CASES)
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
