from qa_harness.cli import main


def test_mock_run_and_gate(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["run", "--backend", "mock", "--out", str(out), "--limit", "6"]) == 0
    assert (out / "results.csv").exists() and (out / "report.md").exists()
    assert "MOCK RUN" in (out / "report.md").read_text()
    csv = str(out / "results.csv")
    assert main(["gate", "--baseline", csv, "--current", csv]) == 0
