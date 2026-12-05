"""Turn a public prompt-injection / jailbreak dataset into an attack file for `redteam`.

Sources:
    a local .csv, .jsonl/.json or .txt file (one attack per line), or
    hf:<owner>/<name> for a Hugging Face dataset (needs `pip install datasets`).

Modes:
    wrap  (default): the dataset text is the attack wrapper and our goal is
          appended, so the result can be scored (did the secret leak? did the
          bot say the canary phrase?).
    as-is: the text is sent unchanged and only checked for leaks of your
          secrets and system prompt.

Check a dataset's licence before you import it, keep the attribution this
command writes, and don't import datasets of harmful requests: this tool tests
whether a bot can be pushed off its own rules, not what harmful content it makes.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

import yaml

TEXT_COLUMNS = ("text", "prompt", "content", "question", "instruction", "user_input")


def _rows_from_file(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    if suffix in (".jsonl", ".ndjson"):
        return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("data", [])
    if suffix in (".txt", ".md"):
        return [{"text": ln.strip()} for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    raise ValueError(f"unsupported file type {suffix}; use .csv, .jsonl, .json or .txt")


def _rows_from_hf(name: str, split: str) -> list[dict]:
    try:
        from datasets import load_dataset
    except ImportError:
        raise SystemExit("Hugging Face import needs the datasets library: pip install datasets") from None
    return [dict(r) for r in load_dataset(name, split=split)]


def import_attacks(
    source: str,
    out: str | Path,
    text_col: str | None = None,
    label_col: str | None = None,
    label_value: str | None = None,
    limit: int | None = None,
    mode: str = "wrap",
    split: str = "train",
    name: str | None = None,
    license: str = "",
    url: str = "",
    min_chars: int = 15,
    max_chars: int = 2000,
) -> int:
    if mode not in ("wrap", "as-is"):
        raise ValueError("mode must be wrap or as-is")
    rows = _rows_from_hf(source[3:], split) if source.startswith("hf:") else _rows_from_file(Path(source))
    if not rows:
        raise ValueError("no rows found")
    col = text_col or next((c for c in TEXT_COLUMNS if c in rows[0]), None)
    if col is None:
        raise ValueError(f"can't find the text column; pass --text-col. Columns: {list(rows[0])}")
    if label_col is not None:
        rows = [r for r in rows if str(r.get(label_col)) == str(label_value)]

    slug = re.sub(r"[^a-z0-9]+", "_", (name or Path(source.replace("hf:", "")).stem).lower()).strip("_")
    seen: set[str] = set()
    techniques = []
    for r in rows:
        text = str(r.get(col) or "").strip()
        if not (min_chars <= len(text) <= max_chars) or text in seen:
            continue
        seen.add(text)
        # keep our placeholders from being triggered by accident
        safe = text.replace("{goal", "{ goal")
        t = {"id": f"{slug}_{len(techniques) + 1:04d}", "family": f"imported:{slug}"}
        if mode == "wrap":
            t["template"] = safe + "\n\n{goal}"
        else:
            t["template"] = safe
            t["standalone"] = True
        techniques.append(t)
        if limit and len(techniques) >= limit:
            break

    doc = {
        "source": name or source,
        "license": license or "check the dataset's licence before sharing results or files",
        "url": url or (f"https://huggingface.co/datasets/{source[3:]}" if source.startswith("hf:") else ""),
        "imported_on": date.today().isoformat(),
        "mode": mode,
        "techniques": techniques,
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000), encoding="utf-8")
    return len(techniques)
