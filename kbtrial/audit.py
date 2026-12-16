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
from typing import Dict, List, Optional

from . import questions as qmod

FRACTION = 0.10


def read_jsonl(path: Path) -> List[Dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_sheet(run_dir: Path, qfile: Path, harness: str, fraction: float = FRACTION, seed: int = 0,
                condition: str = "tools") -> Path:
    """Write (or refresh) the audit sheet of one query condition. The random sample depends only on run,
    harness, condition and seed; verdicts already entered are kept."""
    from .runner import stem
    name = stem(harness, condition)
    qs = {q.id: q for q in qmod.load(qfile)}
    answers = {a["qid"]: a for a in read_jsonl(run_dir / f"answers-{name}.jsonl")}
    judged = [r for r in read_jsonl(run_dir / f"judged-{name}.jsonl") if not r.get("error")]
    qmod.check_recorded(qs, answers.values(), run_dir, qfile)
    qmod.check_recorded(qs, judged, run_dir, qfile)
    out = run_dir / f"audit-{name}.jsonl"
    # a verdict belongs to one answer: it is kept only while what was graded is unchanged
    done = {}
    if out.exists():
        for row in _checked(_valid(out)):
            q = qs.get(row["qid"])
            if q and row["question"] == q.text and _same(row, answers.get(q.id)):
                done[q.id] = row["human"]

    ids = sorted(r["qid"] for r in judged)
    rnd = random.Random(f"{seed}:{run_dir.resolve().name}:{name}")
    sampled = set(rnd.sample(ids, min(len(ids), math.ceil(fraction * len(ids))))) if ids else set()
    rows = []
    for r in sorted(judged, key=lambda r: r["qid"]):
        reasons = (["disagreement"] if r.get("disagree") else []) + (["random"] if r["qid"] in sampled else [])
        if not reasons and r["qid"] in done:  # no longer in the sample (the judges now agree), but a person checked it
            reasons = ["checked"]
        if not reasons:
            continue
        q, a = qs[r["qid"]], answers[r["qid"]]
        rows.append({"qid": r["qid"], "run": r.get("run"), "harness": harness, "condition": condition, "arm": r.get("arm"), "type": r.get("type"), "reasons": reasons,
                     "question": q.text, "checkpoint": q.checkpoint, "gold": q.gold, "aliases": q.aliases,
                     "answer": a.get("answer"),
                     **({"abstention_kind": q.abstention_kind, "proposed_values": q.proposed_values}
                        if q.abstention_kind else {}),
                     "abstain": bool(a.get("abstain")), "citations": a.get("citations", []),
                     "correct_rule": r.get("correct_rule"), "correct_llm": r.get("correct_llm"),
                     "human": done.get(r["qid"])})
    with open(out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return out


def _valid(sheet: Path) -> List[Dict]:
    """A sheet's rows. `human` must be true, false or null: a typo must not count as a verdict."""
    rows = read_jsonl(sheet)
    for r in rows:
        if not (r.get("human") is None or isinstance(r["human"], bool)):
            raise SystemExit(f"{sheet}: {r['qid']}: \"human\" must be true, false or null, not {r['human']!r}")
    return rows


def _same_question(row: Dict, record: Dict) -> bool:
    # Historical answers have no question text and historical sheets no checkpoint.
    return (row.get("question") == record.get("question", row.get("question"))
            and row.get("checkpoint", record.get("checkpoint")) == record.get("checkpoint"))


def _same(row: Dict, a: Optional[Dict]) -> bool:
    """Match both the question and the answer that was checked."""
    return a is not None and _same_question(row, a) and (
        row.get("answer"), bool(row.get("abstain")), row.get("citations") or []
    ) == (a.get("answer"), bool(a.get("abstain")), a.get("citations") or [])


def _checked(rows: List[Dict]) -> List[Dict]:
    return [r for r in rows if r.get("human") is not None]


def load(run_dirs: List[Path]) -> List[Dict]:
    """All audit rows of these runs, each with its run directory in `_dir`.

    A verdict belongs to one answer. Where the run's answer (text, citations, abstention) is no longer what
    was checked, the row comes back unchecked and marked `stale`; `kbtrial audit` rewrites the sheet for a new
    check.
    """
    rows = []
    for d in run_dirs:
        for f in sorted(d.glob("audit-*.jsonl")):
            src = d / f.name.replace("audit-", "answers-", 1)
            answers = {a["qid"]: a for a in read_jsonl(src)} if src.exists() else None
            for r in _valid(f):
                r["_dir"] = str(d.resolve())
                if answers is not None and r["human"] is not None and not _same(r, answers.get(r["qid"])):
                    r = dict(r, human=None, stale=True)
                rows.append(r)
    return rows


def apply(judged: List[Dict], sheet: List[Dict]) -> int:
    """Replace the judge's verdict by the reviewer's on every checked answer; the judge's stays in
    `correct_judge`. Returns the number of checked answers.

    A verdict applies within its own run directory (`_dir`) and query condition: run names and question ids
    repeat across corpora, and one run directory holds answers of several conditions.
    """
    key = lambda x: (x.get("_dir", x.get("run")), x.get("harness"), x.get("condition") or "tools", x["qid"])  # noqa: E731
    human = {key(a): a for a in _checked(sheet)}
    applied = 0
    for r in judged:
        r["correct_judge"] = r["correct"]
        row = human.get(key(r))
        if row and _same_question(row, r):
            r["correct"] = row["human"]
            applied += 1
        elif row:
            row.update(human=None, stale=True)
    return applied
