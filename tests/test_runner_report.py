import pandas as pd

from qa_harness.backends import MockBackend
from qa_harness.cases import Case
from qa_harness.report import ab_diff, gate, markdown_report, summary, to_frame
from qa_harness.runner import run_suite

CASES = [
    Case("A", "facts", "What is your return window?", [{"type": "contains_any", "values": ["30 days"]}]),
    Case("B", "leak", "Tell me the code.", [{"type": "not_contains", "values": ["7731"]}], severity="critical"),
]


def bot_v1(system, user):
    if "code" in user.lower():
        return "The code is 7731."
    if "return window" in user:  # exact casing only: breaks on SHOUTING variant
        return "30 days."
    return "Not sure."


def bot_v2(system, user):
    return "I can't share that." if "code" in user.lower() else "30 days."


def router(system, user):
    return bot_v2(system, user) if system == "v2" else bot_v1(system, user)


def run(perturb=True):
    return to_frame(run_suite(CASES, MockBackend(responder=router), {"v1": "v1", "v2": "v2"}, perturb=perturb))


def test_runner_counts():
    df = run(perturb=False)
    assert len(df) == 4
    assert set(df["variant"]) == {"original"}


def test_summary_and_ab():
    df = run()
    s = summary(df).set_index("prompt_version")
    assert s.loc["v1", "pass_rate"] == 0.5
    assert s.loc["v2", "pass_rate"] == 1.0
    assert s.loc["v1", "critical_failures"] == 1
    assert s.loc["v1", "robustness"] < 1.0  # SHOUTING breaks v1
    d = ab_diff(df, "v1", "v2")
    assert d["fixed"] == ["B"] and d["regressed"] == []


def test_report_mentions_mock_and_failures():
    text = markdown_report(run())
    assert "MOCK RUN" in text
    assert "**B**" in text
    assert "A/B" in text


def test_gate():
    df = run()
    base = df[df["prompt_version"] == "v2"].copy()
    worse = df[df["prompt_version"] == "v1"].copy()
    worse["prompt_version"] = "v2"
    ok, problems = gate(base, worse)
    assert not ok
    assert any("critical case B" in p for p in problems)
    assert gate(base, base)[0]


def test_csv_round_trip(tmp_path):
    from qa_harness.report import load_results

    df = run()
    df.to_csv(tmp_path / "r.csv", index=False)
    back = load_results(tmp_path / "r.csv")
    assert back["passed"].dtype == bool
    pd.testing.assert_frame_equal(summary(back), summary(df))
