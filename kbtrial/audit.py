"""Human audit of the judge: which graded answers a person re-checks, and what they found.

The draft pre-registration asks for a hand check of every answer the rule judge and the LLM judge disagree on, plus a
random 10% of all graded answers. `write_sheet` writes those rows to `audit-<harness>.jsonl` in the run
directory; the reviewer sets `"human"` to true or false on each line. `load` reads the verdicts back for the
report.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Dict, List

from . import questions as qmod

FRACTION = 0.10


def _jsonl(path: Path) -> List[Dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_sheet(run_dir: Path, qfile: Path, harness: str, fraction: float = FRACTION, seed: int = 0) -> Path:
    """Write (or refresh) the audit sheet. The random sample depends only on run, harness and seed; verdicts
    already entered are kept."""
    qs = {q.id: q for q in qmod.load(qfile)}
    answers = {a["qid"]: a for a in _jsonl(run_dir / f"answers-{harness}.jsonl")}
    judged = [r for r in _jsonl(run_dir / f"judged-{harness}.jsonl") if not r.get("error")]
    out = run_dir / f"audit-{harness}.jsonl"
    done = {r["qid"]: r.get("human") for r in _jsonl(out) if r.get("human") is not None} if out.exists() else {}

    ids = sorted(r["qid"] for r in judged)
    rnd = random.Random(f"{seed}:{run_dir.name}:{harness}")
    sampled = set(rnd.sample(ids, min(len(ids), math.ceil(fraction * len(ids))))) if ids else set()
    rows = []
    for r in sorted(judged, key=lambda r: r["qid"]):
        reasons = (["disagreement"] if r.get("disagree") else []) + (["random"] if r["qid"] in sampled else [])
        if not reasons and r["qid"] in done:  # no longer in the sample (the judges now agree), but a person checked it
            reasons = ["checked"]
        if not reasons:
            continue
        q, a = qs[r["qid"]], answers[r["qid"]]
        rows.append({"qid": r["qid"], "run": r.get("run"), "harness": harness, "arm": r.get("arm"), "type": r.get("type"), "reasons": reasons,
                     "question": q.text, "gold": q.gold, "aliases": q.aliases, "answer": a.get("answer"),
                     "abstain": bool(a.get("abstain")), "citations": a.get("citations", []),
                     "correct_rule": r.get("correct_rule"), "correct_llm": r.get("correct_llm"),
                     "human": done.get(r["qid"])})
    with open(out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return out


def load(run_dirs: List[Path]) -> List[Dict]:
    """All audit rows of these runs. `human` must be true, false or null: a typo must not count as a verdict."""
    rows: List[Dict] = []
    for d in run_dirs:
        for f in sorted(d.glob("audit-*.jsonl")):
            for r in _jsonl(f):
                if r.get("human") not in (True, False, None):
                    raise SystemExit(f"{f}: {r['qid']}: \"human\" must be true, false or null, not {r['human']!r}")
                rows.append(r)
    return rows
