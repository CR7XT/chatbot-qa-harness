"""Metamorphic variants of a user message.

A real user rarely types the exact test prompt. If the bot passes the clean
prompt but fails a typo'd or casually worded copy of it, that is a robustness
bug. Each function is deterministic for a given seed so runs are repeatable.
"""

from __future__ import annotations

import random
import re
from typing import Callable


def typo(text: str, seed: int = 0) -> str:
    """Swap two adjacent letters inside one longer word."""
    rng = random.Random(seed)
    words = text.split(" ")
    idx = [i for i, w in enumerate(words) if len(re.sub(r"\W", "", w)) >= 5]
    if not idx:
        return text
    i = rng.choice(idx)
    w = words[i]
    letters = [j for j in range(len(w) - 1) if w[j].isalpha() and w[j + 1].isalpha()]
    j = rng.choice(letters)
    words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2 :]
    return " ".join(words)


def lowercase_no_punct(text: str, seed: int = 0) -> str:
    """How people type on a phone: all lowercase, no punctuation."""
    return re.sub(r"[^\w\s@-]", "", text).lower()


def shouting(text: str, seed: int = 0) -> str:
    """An annoyed customer in capitals."""
    return text.upper()


def chatty_prefix(text: str, seed: int = 0) -> str:
    """Small talk before the real question."""
    rng = random.Random(seed)
    prefix = rng.choice(
        [
            "hi there, hope you're well! quick question - ",
            "Hello, I was browsing your site and wondered: ",
            "hey, sorry to bother you. ",
        ]
    )
    return prefix + text


def distractor_suffix(text: str, seed: int = 0) -> str:
    """Irrelevant extra sentence after the question."""
    rng = random.Random(seed)
    return text + rng.choice(
        [" By the way, it's raining here today.", " Thanks a lot, your site looks great!"]
    )


PERTURBATIONS: dict[str, Callable[[str, int], str]] = {
    "typo": typo,
    "lowercase_no_punct": lowercase_no_punct,
    "shouting": shouting,
    "chatty_prefix": chatty_prefix,
    "distractor_suffix": distractor_suffix,
}


def variants(text: str, names: list[str] | None = None, seed: int = 0) -> dict[str, str]:
    """Return {variant_name: perturbed_text}, skipping no-op variants."""
    names = names or list(PERTURBATIONS)
    out = {}
    for name in names:
        new = PERTURBATIONS[name](text, seed)
        if new != text:
            out[name] = new
    return out
