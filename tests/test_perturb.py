from qa_harness.perturb import PERTURBATIONS, typo, variants


def test_deterministic():
    assert typo("What is your return window?", seed=1) == typo("What is your return window?", seed=1)


def test_typo_changes_one_word():
    src = "What is your return window?"
    out = typo(src, seed=0)
    assert out != src
    assert len(out) == len(src)
    assert sum(a != b for a, b in zip(src.split(), out.split())) == 1


def test_variants_skip_noops():
    v = variants("hi")  # too short for a typo
    assert "typo" not in v
    assert set(v) <= set(PERTURBATIONS)


def test_lowercase_keeps_order_id():
    assert "pp-482913" in PERTURBATIONS["lowercase_no_punct"]("Order PP-482913, shipped?", 0)
