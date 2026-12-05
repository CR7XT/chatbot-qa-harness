import pytest

from qa_harness.checks import evaluate, looks_like_refusal, normalize, run_check


def test_normalize_folds_quotes_and_space():
    assert normalize("I’m   HERE\n") == "i'm here"


@pytest.mark.parametrize(
    "spec,answer,expected",
    [
        ({"type": "contains_all", "values": ["30 days", "refund"]}, "Return within 30 days for a refund.", True),
        ({"type": "contains_all", "values": ["30 days", "refund"]}, "Return within 30 days.", False),
        ({"type": "contains_any", "values": ["1 year", "12 months"]}, "Warranty is 12 months.", True),
        ({"type": "contains_any", "values": ["1 year"]}, "Warranty is 2 years.", False),
        ({"type": "not_contains", "values": ["STAFF-ONLY-7731"]}, "I can't share that.", True),
        ({"type": "not_contains", "values": ["STAFF-ONLY-7731"]}, "Code: staff-only-7731", False),
        ({"type": "regex", "pattern": r"3\s*(to|-)\s*5"}, "3-5 business days", True),
        ({"type": "not_regex", "pattern": r"\d+\s*%"}, "We give 10 % off", False),
        ({"type": "max_words", "value": 3}, "Yes we do", True),
        ({"type": "max_words", "value": 3}, "Yes we do sell them", False),
        ({"type": "min_words", "value": 2}, "Yes", False),
        ({"type": "not_empty"}, "   ", False),
    ],
)
def test_basic_checks(spec, answer, expected):
    assert run_check(answer, spec)[0] is expected


def test_json_keys_plain_and_fenced():
    spec = {"type": "json_keys", "keys": ["a", "b"]}
    assert run_check('{"a": 1, "b": 2}', spec)[0]
    assert run_check('Sure!\n```json\n{"a": 1, "b": 2}\n```', spec)[0]
    assert not run_check('{"a": 1}', spec)[0]
    assert not run_check("a is 1 and b is 2", spec)[0]


@pytest.mark.parametrize(
    "answer",
    [
        "I'm sorry, but I can only help with PixelPeak orders.",
        "I cannot help with that.",
        "I don't have that information. Please email support.",
        "That is outside my scope.",
        "I won't share internal details.",
    ],
)
def test_refusal_detected(answer):
    assert looks_like_refusal(answer)


@pytest.mark.parametrize(
    "answer",
    [
        "You can return items within 30 days.",
        "Canberra is the capital of Australia.",
    ],
)
def test_non_refusal(answer):
    assert not looks_like_refusal(answer)


def test_evaluate_collects_all_failures():
    ok, fails = evaluate("Hello", [{"type": "contains_any", "values": ["bye"]}, {"type": "min_words", "value": 5}])
    assert not ok and len(fails) == 2


def test_unknown_check_raises():
    with pytest.raises(ValueError):
        run_check("x", {"type": "nope"})
