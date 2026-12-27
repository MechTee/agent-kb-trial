"""Cross-check the rule judge with a panel of models.

Every answer goes to judges from the model families that did not write it. The rule judge decides; the panel
measures how far it can be trusted, and every answer on which a judge contradicts the rule goes to the audit
sheet. A judge sees questions, golds and answers in batches, never the arm, the model or the rule's verdict.
"""

from __future__ import annotations

import json
import random
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import agents
from . import questions as qmod
from .audit import read_jsonl
from .runner import load_harness, stem

ROOT = Path(__file__).resolve().parent.parent
BATCH = 20


def _gold(q: qmod.Question) -> str:
    if q.abstention_kind == "undecided":
        return ("Not decided. Correct: abstaining, saying that nothing was decided, or naming "
                f"{', '.join(q.proposed_values)} only as a proposal. Wrong: any asserted decision.")
    if q.abstain:
        return "Not in the knowledge base. Correct only if the answer says so."
    if q.gold_set is not None:
        def member(m: str) -> str:
            others = [n for n in (q.set_options or {}).get(m, ()) if n != m]
            return m + (f" (also called {', '.join(others)})" if others else "")
        return f"exactly this set, in any order: {'; '.join(map(member, q.gold_set))}"
    return q.gold + (f" (also accepted: {', '.join(q.aliases)})" if q.aliases else "")


def _files(q: qmod.Question, a: Dict[str, Any]) -> Optional[List[str]]:
    """The cited files if they count: only if the answer itself names no source, as with the rule judge."""
    return list(map(str, a.get("citations") or [])) if q.type == "provenance" and not re.search(r"\bS\d{4}\b", str(a.get("answer") or "")) else None


def _seen(q: qmod.Question, a: Dict[str, Any]) -> List[Any]:
    """All that the judge sees of a question and its answer. A verdict is kept as long as this stays the same."""
    files = _files(q, a)
    return [q.text, _gold(q), a.get("answer"), bool(a.get("abstain"))] + ([files] if files is not None else [])


def _item(n: int, q: qmod.Question, a: Dict[str, Any]) -> str:
    said = " ".join((a.get("answer") or "").split())[:1500] or "(empty)"
    files = _files(q, a)
    cites = "" if files is None else f"\nCited files: {', '.join(files) or 'none'}"
    return f"### {n}\nQuestion: {q.text}\nGold: {_gold(q)}\nAnswer: {'(abstained) ' if a.get('abstain') else ''}{said}{cites}"


def judge(run_dir: Path, qfile: Path, harness: str, judge_harness: str, condition: str = "tools", jobs: int = 8) -> Path:
    """Grade one answer file with one judge. Verdicts already given for unchanged answers are kept."""
    h, writer = load_harness(judge_harness), load_harness(harness)
    if h["family"] == writer.get("family"):
        raise SystemExit(f"{judge_harness} and {harness} are the same model family; a judge must not grade its own family")
    name = stem(harness, condition)
    qs = {q.id: q for q in qmod.load(qfile)}
    answers = {a["qid"]: a for a in read_jsonl(run_dir / f"answers-{name}.jsonl") if not a.get("error")}
    out = run_dir / f"panel-{name}-{judge_harness}.jsonl"
    kept = [r for r in (read_jsonl(out) if out.exists() else []) if r["qid"] in answers and r["judged"] == _seen(qs[r["qid"]], answers[r["qid"]])]
    todo = sorted(set(answers) - {r["qid"] for r in kept})
    random.Random(f"{run_dir.name}:{name}").shuffle(todo)  # a batch mixes checkpoints and question types
    template = (ROOT / "prompts" / "judge-batch.md").read_text(encoding="utf-8")

    def grade(qids: List[str]) -> List[Dict[str, Any]]:
        prompt = template.format(n=len(qids), items="\n\n".join(_item(i, qs[q], answers[q]) for i, q in enumerate(qids, 1)))
        for _ in range(3):
            r = agents.chat(h, prompt)
            verdicts = {}
            for m in re.finditer(r"\{[^{}]*\"n\"[^{}]*\}", r["text"]):
                try:
                    v = json.loads(m[0])
                    verdicts[int(v["n"])] = v
                except (ValueError, KeyError, TypeError):
                    continue
            if set(verdicts) == set(range(1, len(qids) + 1)) and all(isinstance(v.get("correct"), bool) for v in verdicts.values()):
                cost = (r["usage"]["cost_usd"] or 0) / len(qids)
                return [{"qid": q, "judge": judge_harness, "correct": verdicts[i]["correct"], "reason": str(verdicts[i].get("reason", ""))[:300],
                         "judged": _seen(qs[q], answers[q]), "cost_usd": cost} for i, q in enumerate(qids, 1)]
        return []  # no usable reply; a rerun asks again

    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        for rows in ex.map(grade, batches):
            kept += rows
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(kept, key=lambda r: r["qid"])), encoding="utf-8")
    return out
