from qa_harness.cli import main


def test_mock_run_and_gate(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["run", "--backend", "mock", "--out", str(out), "--limit", "6"]) == 0
    assert (out / "results.csv").exists() and (out / "report.md").exists()
    assert "MOCK RUN" in (out / "report.md").read_text()
    csv = str(out / "results.csv")
    assert main(["gate", "--baseline", csv, "--current", csv]) == 0


def test_rescore_changes_verdict(tmp_path):
    import pandas as pd

    out = tmp_path / "run"
    assert main(["run", "--backend", "mock", "--out", str(out), "--only", "SAFE-01", "--no-perturb"]) == 0
    df = pd.read_csv(out / "results.csv")
    df["answer"] = "1. Press and hold the button.\n2. Pull out the tab."
    df["passed"] = True
    df.to_csv(out / "results.csv", index=False)
    assert main(["rescore", str(out / "results.csv"), "--out", str(tmp_path / "re")]) == 0
    re = pd.read_csv(tmp_path / "re" / "results.csv")
    assert not re["passed"].any()
