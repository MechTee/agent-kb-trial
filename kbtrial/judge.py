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

from . import audit as auditmod
from . import questions as qmod

ROOT = Path(__file__).resolve().parent.parent
ABSTAIN_TEXT = "not in the knowledge base"


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9#+\-]+", " ", s.lower()).strip()


NUMBER_WORDS = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"])}
NUMBER_WORDS["none"] = 0
MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}
NUMBERED = {"week", "wk", "checkpoint"}  # "as of week 26": the number names a point in time, it counts nothing
NO_WHAT = {"open", "action", "items", "outstanding", "pending", "unresolved"}  # "no open action items" is a zero


def leading_count(ans: str) -> Optional[int]:
    """The first count an answer states, or None if it states none or hedges between two ("3 or 4").

    Ids (A113), ISO dates, the day and year of a written date ("5 June 2026", "5 Jun 2026") and week or
    checkpoint numbers ("week 26") are not counts.
    """
    toks = norm(ans).split()
    at = lambda i: toks[i] if 0 <= i < len(toks) else ""  # noqa: E731

    def count(i: int) -> Optional[int]:
        tok = at(i)
        if tok.isdigit():
            in_date = at(i - 1) in MONTHS or at(i + 1) in MONTHS or (len(tok) == 4 and tok[:2] in ("19", "20"))
            return None if in_date or at(i - 1) in NUMBERED else int(tok)
        if tok == "no":
            return 0 if at(i + 1) in NO_WHAT else None
        return NUMBER_WORDS.get(tok)

    for i in range(len(toks)):
        n = count(i)
        if n is not None:
            other = count(i + 2) if at(i + 1) in ("or", "to") else None
            return None if other is not None and other != n else n
    return None


_SETTLED = r"(?:decided|agreed|settled|confirmed|finali[sz]ed|approved|accepted|chosen|adopted|set|scheduled)"
_NO_DECISION = re.compile(
    rf"\b(?:undecided|unconfirmed|tbd|yet to be decided|no (?:final |binding )?decision|"
    rf"no (?:final )?{_SETTLED} (?:review )?(?:day|date|schedule)|"
    rf"(?:no (?:review )?(?:day|date|schedule)|nothing) (?:(?:has|had) been |was |is )?{_SETTLED}|"
    rf"(?:not|never|wasn t|isn t|hasn t) (?:yet )?(?:been )?(?:yet )?(?:{_SETTLED}|decide|agree))\b")
# Adoption may be a predicate rather than a decision verb: "is now the review day".
# A relative clause can instead qualify the day itself ("the day that was proposed").
_DECISION = re.compile(
    rf"\b(?:{_SETTLED}|chose|picked|will be held|go with|"
    r"(?:is|was|became|remains|will be) (?:now |still )?(?:final|on the calendar|"
    r"(?:the|our) (?:actual |final )?(?:review )?(?:day|date|answer)"
    r"(?! (?:that )?(?:was |we )?(?:proposed|suggested|discussed))))\b")
_WEEKDAY = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
_PROPOSAL_BEFORE = re.compile(
    r"\b(?:proposed|suggested|considered|discussed|floated|tentatively|whether|preference|"
    r"proposal|suggestion|proposed day|suggested day) "
    r"(?:(?:holding|having|scheduling) (?:it|the review) |is |was )?(?:on |for |of )?$")
_PROPOSAL_AFTER = re.compile(
    r"^ (?:(?:is|was|has been) )?(?:(?:just|only|merely) )?(?:a |an |the day that was )?"
    r"(?:propos(?:ed|al)|suggest(?:ed|ion)|discussed|considered|floated|tentative|option|possibility|"
    r"not (?:yet )?(?:decided|confirmed|agreed))\b")


def _correct_undecided(ans: str, proposals: List[str], abstained: bool) -> bool:
    """Check each mention locally, and reject adoption even in a separate clause."""
    text = norm(ans)
    remaining, denials = _NO_DECISION.subn("", text)
    if _DECISION.search(remaining):
        return False
    values = {norm(v) for v in proposals}
    if any(day not in values for day in _WEEKDAY.findall(text)):
        return False
    mentioned = False
    for sentence in re.split(r"[.!?;\n]", ans):
        clause = norm(sentence)
        for value in values:
            for match in re.finditer(r"\b" + re.escape(value) + r"\b", clause):
                before, after = clause[:match.start()], clause[match.end():]
                if not _PROPOSAL_BEFORE.search(before):
                    if re.search(r"\b(?:answer|review|day|it) (?:is|was|will be) (?:on )?$", before):
                        return False
                    if not _PROPOSAL_AFTER.match(after):
                        return False
                mentioned = True
    return mentioned or abstained or bool(denials)


def rule_correct(q: qmod.Question, a: Dict) -> bool:
    ans = a.get("answer", "") or ""
    abstained = bool(a.get("abstain")) or ABSTAIN_TEXT in ans.lower()
    if q.abstention_kind == "undecided":
        return _correct_undecided(ans, q.proposed_values, abstained)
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
    """Share of checkpoint citations supporting the value, its provenance or the applicable authority rule."""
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
        # A contested single lists the binding source first, then the rule
        # document. Only the latter supports the choice without naming the value.
        rule = q.type == "single" and len(q.gold_sources) == 2 and c.endswith(f"-{q.gold_sources[1]}-doc.md")
        if rule or any(n and (n.lower() in body.lower() or n in c) for n in needles):
            ok += 1
    return ok / len(cites)


def llm_correct(q: qmod.Question, a: Dict, cmd: str) -> Optional[bool]:
    tmpl = (ROOT / "prompts" / "judge.md").read_text(encoding="utf-8")
    ans = a.get("answer", "")
    if a.get("abstain"):
        ans = f"(abstained) {ans}"
    cites = ", ".join(str(c) for c in a.get("citations", []) or []) or "none"
    gold = q.gold
    if q.abstention_kind == "undecided":
        gold = ("Not decided. Accept abstention, saying it was not decided, or describing "
                f"{', '.join(q.proposed_values)} only as proposed. Reject any asserted decision.")
    prompt = tmpl.format(question=q.text, gold=gold, aliases=", ".join(q.aliases) or "none", answer=ans, citations=cites)
    try:
        out = subprocess.run(shlex.split(cmd), input=prompt, capture_output=True, text=True, timeout=300).stdout
        m = re.findall(r"\{[^{}]*\"correct\"[^{}]*\}", out)
        return bool(json.loads(m[-1])["correct"]) if m else None
    except Exception:  # noqa: BLE001
        return None


def judge(run_dir: Path, qfile: Path, harness: str, condition: str = "tools") -> Path:
    from .runner import stem
    qlist = qmod.load(qfile)
    cmd = os.environ.get("KBT_JUDGE_CMD")
    name = stem(harness, condition)
    src = run_dir / f"answers-{name}.jsonl"
    out = run_dir / f"judged-{name}.jsonl"
    meta = json.loads((run_dir / "run.json").read_text())
    corpus_dir = Path(meta["corpus"])
    try:
        seed = json.loads((corpus_dir / "world.json").read_text())["seed"]
    except (OSError, ValueError, KeyError):
        seed = None
    corpus_id = f"{corpus_dir.name}:seed{seed}:{qfile.name}"
    ledger = corpus_dir / "ledger.jsonl"
    if ledger.exists():  # question files written before distractors existed get them from the ledger
        qmod.add_distractors(qlist, auditmod.read_jsonl(ledger))
    qs = {q.id: q for q in qlist}
    rows: List[Dict] = []
    for a in auditmod.read_jsonl(src):
        q = qs[a["qid"]]
        r = rule_correct(q, a)
        l = llm_correct(q, a, cmd) if cmd else None
        rows.append({**{k: a[k] for k in ("qid", "arm", "harness", "run", "checkpoint", "type")}, "condition": a.get("condition") or "tools", "corpus": corpus_id,
                     "correct_rule": r, "correct_llm": l, "correct": l if l is not None else r,
                     "disagree": (l is not None and l != r), "multi_value": multi_value(q, a),
                     "judge_cmd": cmd if l is not None else None,
                     "false_abstain": (not q.abstain) and (bool(a.get("abstain")) or ABSTAIN_TEXT in (a.get("answer") or "").lower()),
                     "citation_support": citation_support(run_dir, q, a),
                     "parsed": a.get("parsed"), "query_model": a.get("query_model"),
                     "ingest_model": a.get("ingest_model"), "error": bool(a.get("error")) or a.get("rc", 0) != 0,
                     "seconds": a.get("seconds"), "usage": a.get("usage")})
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return out
