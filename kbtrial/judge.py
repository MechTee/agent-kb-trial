"""Grade answers against the ledger's gold answers.

Rule judge: deterministic string checks, always run. LLM judge: optional, via
KBT_JUDGE_CMD (reads prompt on stdin, prints one JSON line). When both run,
disagreements are flagged for the human audit.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from . import questions as qmod

ROOT = Path(__file__).resolve().parent.parent
ABSTAIN_TEXT = "not in the knowledge base"


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9#+\-]+", " ", s.lower()).strip()


NUMBER_WORDS = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"])}
NUMBER_WORDS.update({"none": 0, "no": 0})  # "no open action items"


def leading_count(ans: str) -> Optional[int]:
    """The first count an answer states: a bare number or number word, not an id (A113) or a date."""
    for tok in norm(ans).split():
        if tok.isdigit():
            return int(tok)
        if tok in NUMBER_WORDS:
            return NUMBER_WORDS[tok]
    return None


def rule_correct(q: qmod.Question, a: Dict) -> bool:
    ans = a.get("answer", "") or ""
    abstained = bool(a.get("abstain")) or ABSTAIN_TEXT in ans.lower()
    if q.abstain:
        return abstained
    if abstained:
        return False
    if q.type == "provenance":
        hay = " ".join([ans] + [str(c) for c in a.get("citations", [])])
        return q.gold in hay
    if q.type == "aggregation" and q.gold.isdigit():
        # the answer's own count decides; the gold number in a later remark ("3 open; 1 is ambiguous") does not
        return leading_count(ans) == int(q.gold)
    gold_at = _first(ans, [q.gold] + q.aliases)
    other_at = _first(ans, q.distractors)
    # the gold has to be the first value of its attribute the answer names: "Azure (moved from GCP)" passes,
    # "GCP, or possibly Azure" does not
    return gold_at is not None and (other_at is None or gold_at < other_at)


def _first(ans: str, values: List[str]) -> Optional[int]:
    """Position of the earliest of `values` in the answer, as whole tokens ("one" is not in "none")."""
    na = f" {norm(ans)} "
    found = [na.find(f" {norm(v)} ") for v in values if norm(v)]
    found = [i for i in found if i >= 0]
    return min(found) if found else None


def multi_value(q: qmod.Question, a: Dict) -> bool:
    """The answer names another value of the gold's attribute, whichever comes first. Worth a second look."""
    return _first(a.get("answer", "") or "", q.distractors) is not None


def citation_support(run_dir: Path, q: qmod.Question, a: Dict) -> Optional[float]:
    """Share of cited files that exist at the checkpoint and contain the gold value (or are the gold source)."""
    cites = [c for c in a.get("citations", []) if isinstance(c, str) and c.strip()]
    if not cites or q.abstain:
        return None
    store = run_dir / "store"
    ok = 0
    for c in cites:
        c = c.strip().lstrip("./").split("#")[0]
        try:
            body = subprocess.run(["git", "show", f"cp-{q.checkpoint:02d}:{c}"], cwd=store, capture_output=True,
                                  text=True, check=True).stdout
        except subprocess.CalledProcessError:
            continue
        needles = q.gold_sources if q.type == "provenance" else [q.gold] + q.aliases
        if any(n and (n.lower() in body.lower() or n in c) for n in needles):
            ok += 1
    return ok / len(cites)


def llm_correct(q: qmod.Question, a: Dict, cmd: str) -> Optional[bool]:
    tmpl = (ROOT / "prompts" / "judge.md").read_text(encoding="utf-8")
    ans = a.get("answer", "")
    if a.get("abstain"):
        ans = f"(abstained) {ans}"
    cites = ", ".join(str(c) for c in a.get("citations", []) or []) or "none"
    prompt = tmpl.format(question=q.text, gold=q.gold, aliases=", ".join(q.aliases) or "none", answer=ans, citations=cites)
    try:
        out = subprocess.run(shlex.split(cmd), input=prompt, capture_output=True, text=True, timeout=300).stdout
        m = re.findall(r"\{[^{}]*\"correct\"[^{}]*\}", out)
        return bool(json.loads(m[-1])["correct"]) if m else None
    except Exception:  # noqa: BLE001
        return None


def judge(run_dir: Path, qfile: Path, harness: str) -> Path:
    qlist = qmod.load(qfile)
    cmd = os.environ.get("KBT_JUDGE_CMD")
    src = run_dir / f"answers-{harness}.jsonl"
    out = run_dir / f"judged-{harness}.jsonl"
    meta = json.loads((run_dir / "run.json").read_text())
    corpus_dir = Path(meta["corpus"])
    try:
        seed = json.loads((corpus_dir / "world.json").read_text())["seed"]
    except (OSError, ValueError, KeyError):
        seed = None
    corpus_id = f"{corpus_dir.name}:seed{seed}:{qfile.name}"
    ledger = corpus_dir / "ledger.jsonl"
    if ledger.exists():  # question files written before distractors existed get them from the ledger
        qmod.add_distractors(qlist, [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()])
    qs = {q.id: q for q in qlist}
    rows: List[Dict] = []
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        a = json.loads(line)
        q = qs[a["qid"]]
        r = rule_correct(q, a)
        l = llm_correct(q, a, cmd) if cmd else None
        rows.append({**{k: a[k] for k in ("qid", "arm", "harness", "run", "checkpoint", "type")}, "corpus": corpus_id,
                     "correct_rule": r, "correct_llm": l, "correct": l if l is not None else r,
                     "disagree": (l is not None and l != r), "multi_value": multi_value(q, a),
                     "false_abstain": (not q.abstain) and (bool(a.get("abstain")) or ABSTAIN_TEXT in (a.get("answer") or "").lower()),
                     "citation_support": citation_support(run_dir, q, a),
                     "parsed": a.get("parsed"), "query_model": a.get("query_model"),
                     "ingest_model": a.get("ingest_model"), "error": bool(a.get("error")) or a.get("rc", 0) != 0,
                     "seconds": a.get("seconds"), "usage": a.get("usage")})
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return out
