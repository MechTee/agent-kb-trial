"""Grade answers against the ledger's gold answers.

Rule judge: deterministic string checks, always run. LLM judge: optional, via
KBT_JUDGE_CMD (reads prompt on stdin, prints one JSON line). When both run,
disagreements are flagged for the human audit.
"""

from __future__ import annotations

import functools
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
_SOURCE_ID = re.compile(r"(?<![a-z0-9])S\d+(?![a-z0-9])", re.I)
_RAW_SOURCE = re.compile(r"(?:\d{4}-\d\d-\d\d-)?(S\d+)-\w+\.md")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9#+\-]+", " ", s.lower()).strip()


def name(s: str) -> str:
    """`norm` for names and values: "supply-forecast" is the file name of "supply forecast". Dates keep their hyphens."""
    return norm(re.sub(r"(?<=[a-z])-|-(?=[a-z])", " ", s.lower()))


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
    rf"(?:not|never|no one|nobody) (?:yet )?(?:been )?(?:yet )?(?:an? |the )?(?:final |binding )?(?:{_SETTLED}|decide|agree)(?: (?:day|date|decision))?)\b")
# Adoption may be a predicate rather than a decision verb: "is now the review day".
# A relative clause can instead qualify the day itself ("the day that was proposed").
_DECISION = re.compile(
    rf"\b(?:{_SETTLED}|chose|picked|will be held|go with|"
    r"(?:is|was|became|remains|will be) (?:now |still )?(?:final|on the calendar|"
    r"(?:the|our) (?:actual |final )?(?:review )?(?:day|date|answer)"
    r"(?! (?:that )?(?:was |we )?(?:proposed|suggested|discussed))))\b")
_WEEKDAY = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
_REVIEW = re.compile(r"\b(design|security|release) review\b")
# Check scheduling independently of a nearby proposal word ("on the proposed Friday").
_SCHEDULED = re.compile(
    r"\b(?:is|was|will be|takes place) on (?:the )?(?:(?:proposed|suggested) (?:day |date )?)?$")
_PROPOSAL_BEFORE = re.compile(
    r"(?:<denial> (?:(?:has been |was )?made )?(?:on |for |about )?|"
    r"\bcould we (?:do|hold|have) .+ on |"
    r"\b(?:proposed|suggested|considered|discussed|floated|tentatively|whether|prefer|preference|"
    r"how about|proposal|suggestion|proposed day|suggested day) "
    r"(?:(?:holding|having|scheduling) (?:it|the review) |is |was )?(?:on |for |of )?)$")
_PROPOSAL_AFTER = re.compile(
    r"^ (?:\d{4}-\d\d-\d\d )?(?:as )?(?:(?:is|was|has been) )?(?:(?:just|only|merely) )?(?:a |an |the day that was )?"
    r"(?:<denial>|(?:propos(?:ed|al)|suggest(?:ed|ion)|discussed|considered|floated|tentative|"
    r"preference|preferred|option|possibility|would suit)\b)")


def _review_claims(ans: str, question: str):
    """Separate coordinated review claims without splitting appositives like 'Friday, a proposal'."""
    target = _REVIEW.search(norm(question))
    expanded = re.sub(r"n['’]t\b", " not", ans.lower())
    for part in re.split(r"[.!?;\n]|\b(?:and|but|whereas|while)\b", expanded):
        claims = part.split(",") if len(_REVIEW.findall(part)) > 1 else [part]
        for claim in claims:
            clause = norm(claim)
            reviews = _REVIEW.findall(clause)
            if clause and (not target or not reviews or target[1] in reviews):
                yield clause


def _correct_undecided(ans: str, q: qmod.Question, abstained: bool) -> bool:
    """Ignore explanations about other reviews, but check every claim about this one."""
    values = {norm(v) for v in q.proposed_values}
    correct = abstained
    for clause in _review_claims(ans, q.text):
        # Preserve the position of negations so they can govern a weekday on either side.
        clause, denials = _NO_DECISION.subn("<denial>", clause)
        if _DECISION.search(clause) or any(day not in values for day in _WEEKDAY.findall(clause)):
            return False
        if denials:
            correct = True
        for value in values:
            for match in re.finditer(r"\b" + re.escape(value) + r"\b", clause):
                before, after = clause[:match.start()], clause[match.end():]
                if _SCHEDULED.search(before):
                    return False
                if not _PROPOSAL_BEFORE.search(before):
                    if re.search(r"\b(?:answer|review|day|it) (?:is|was|will be) $", before):
                        return False
                    if not _PROPOSAL_AFTER.match(after):
                        return False
                correct = True
    return correct


# A contrast may precede the ID ("not S0020") or follow it ("S0020 was a copy").
_SECONDARY = r"(?:copy|forward(?:ed (?:email|message))?|(?:near[- ]?)?duplicate|request|reminder)"
_SOURCE_BEFORE = re.compile(
    rf"\b(?:not|rather than|instead of|(?:repeated|forwarded|quoted|copied) in|"
    rf"(?:later |earlier )?{_SECONDARY}(?: is| was)?)$")
_SOURCE_AFTER = re.compile(
    rf"^(?:(?:is|was) )?(?:(?:not|never) (?:the )?(?:first|original|source)|"
    rf"(?:(?:only|just|merely) )?(?:(?:a|an|the) )?(?:(?:later|earlier) )?{_SECONDARY})\b")


_CODENAME_AFTER = re.compile(
    r"^(?:(?:only|just|merely) )?(?:establishes|established|defines|defined|explains|explained|gives|gave) "
    r"(?:the )?(?:[a-z]+ )?codename\b")
_CODENAME_BEFORE = re.compile(r"\bcodename(?: mapping)? (?:is |was )?(?:defined |established )?(?:in|by)$")
_ALSO_RECORDS = re.compile(
    r"\b(?:and|which|that) (?:it )?(?:also )?(?:first |originally )?"
    r"(?:records?|recorded|states?|stated|confirms?|confirmed|establishes|established|"
    r"documents?|documented|defines|defined|(?:is|was) the (?:original|first|source))\b")


def _provenance_correct(gold: str, answer: str, citations: List[str]) -> bool:
    """Only fall back to citations when the answer itself names no source."""
    text = re.sub(r"n['’]t\b", " not", answer.lower())
    mentioned = asserted = False
    for clause in re.split(r"[.;!?\n]|\b(?:but|whereas|while)\b", text):
        for match in _SOURCE_ID.finditer(clause):
            mentioned = True
            before, after = norm(clause[:match.start()]), norm(clause[match.end():])
            if _SOURCE_BEFORE.search(before) or _SOURCE_AFTER.match(after):
                continue
            if _CODENAME_BEFORE.search(before) or _CODENAME_AFTER.match(after):
                # The same charter may both explain the name and record the answer.
                if not _ALSO_RECORDS.search(after) and not re.search(r"\bor(?: possibly)?$", before):
                    continue
            if match[0].upper() != gold:
                return False
            asserted = True
    if mentioned:
        return asserted
    return any(sid.upper() == gold for c in citations for sid in _SOURCE_ID.findall(str(c)))


_FINISHED = r"(?:closed|done|completed?|finished|delivered|withdrawn|dropped|cancelled|erledigt|erfüllt|geliefert|zurückgezogen|gestrichen)"
_LINK = re.compile(r"\[([^\[\]]*)\]\(([^()]*)\)")
_REMARK = re.compile(r"\(([^()]*)\)")
_IDS = re.compile(r"(?:[\s,;&]|\b(?:and|und)\b|\b[AC]\d{3,}\b)+")


def _left_out(q: qmod.Question) -> str:
    """The words that take the members of a sentence out of the asked set, as a pattern.

    They depend on the question. "Still" speaks for a project that somebody owns and against one whose date has moved,
    "moved to IONOS" speaks for a project if IONOS was asked about, and only an item or a promise leaves the set when it is done.
    """
    if re.search(r"\b(?:different now|moved to another day)\b", q.text):
        words = (r"unchanged|unverändert|the same|identical|no change|not? (?:changed?|different)|did(?: not|n't) change|"
                 r"has(?: not|n't) changed|still|remains?")
    else:
        asked = "|".join(re.escape(w) for w in re.findall(r"[\w-]+", q.text) if w != w.lower() or "-" in w)
        words = (r"no longer|not (?:assigned|owned?)|formerly|previously|used to|(?:moved|corrected|handed over|passed) "
                 rf"(?:away|from (?:{asked})\b|(?:from .+? )?to (?!(?:{asked}|her|him)\b))")
    if q.set_options is None:
        words += rf"|not open|(?:is|are|was|were|already|now|all|both|appears?|seems?|remains?|still) {_FINISHED}|{_FINISHED}(?: items?| ones?)?:"
    return rf"(?i:\b(?:excluding|except|excluded|not included|no others?|{words}))"


def _members(q: qmod.Question, text: str) -> set:
    """The members that a piece of text names, except those marked <out>."""
    if q.set_options is None:
        return set(re.findall(rf"\b{q.gold_set[0][0]}\d{{3,}}\b(?!\s*<out>)", text))
    found, plain = set(), f" {name(text.replace('<out>', ''))} "
    # The longest name first, so that a project whose name contains another's is not counted twice.
    for alias, member in sorted(((name(a), m) for m, names in q.set_options.items() for a in names), key=lambda x: -len(x[0])):
        if f" {alias} " in plain:
            found.add(member)
            plain = plain.replace(f" {alias} ", " | ")
    return found


def named_set(q: qmod.Question, answer: str) -> set:
    """The members of a set question's universe that the answer gives as its answer.

    A remark in parentheses explains the member before it: its content names no member, and "(done)" takes that
    member out. Only where no id stands before it can an id in parentheses be the member itself ("the estimate (A046)").
    Of a link the label counts, and its target if the label names no member. A sentence that says what is *not* in the
    set ("A049 is closed", "owner and status are unchanged") names no member either.
    """
    if q.set_options is None:  # "a046" is A046, and may begin a sentence
        answer = re.sub(r"\b[ac]\d{3,}\b", lambda m: m[0].upper(), answer)

    def remark(m):
        said, before = m[1], re.split(r"[;,\n]|\b(?:and|und)\b", m.string[:m.start()])[-1]
        if _IDS.fullmatch(said) and not re.search(r"\b[AC]\d{3,}\b", before):
            return f" {said} "
        finished = re.search(rf"\b(?:not open|{_FINISHED})\b", said, re.I) and not re.search(r"\b(?<!not )open\b", said, re.I)
        return " <out> " if finished and not re.search(r"\b[AC]\d{3,}\b", said) else " "

    text = _LINK.sub(lambda m: m[1] if _members(q, m[1]) else f"{m[1]} {m[2]}", answer.replace("**", "").replace("`", ""))
    text = _REMARK.sub(remark, text)
    left_out, found = _left_out(q), set()
    for sentence in re.split(rf"\n|\.\s+(?=[A-Z<])|;\s(?=[^;]*{left_out})|\b(?:but|whereas|while|although)\b", text):
        out = re.search(left_out, sentence)
        if out:  # what comes before an exclusion ("A1, A2, excluding A3") still counts unless it is the subject
            head = sentence[:out.start()]
            sentence = head if re.match(r"excluding|except|formerly|previously|no others?|.*:$", out[0], re.I) else ""
        found |= _members(q, sentence)
    return found


def set_f1(q: qmod.Question, a: Dict) -> Optional[float]:
    if q.gold_set is None:
        return None
    named, gold = named_set(q, a.get("answer") or ""), set(q.gold_set)
    return 2 * len(named & gold) / (len(named) + len(gold))


def _plain_value(q: qmod.Question, ans: str) -> Optional[bool]:
    """The verdict on an answer that is what the prompt asks for: a value or a list of values, nothing else.

    None if it is a sentence; then the rules below read it."""
    if q.gold_set is not None:
        if re.search(r"\(|[.!?:]\s", ans):
            return None
        items = [name(re.sub(r"^\W*(?:and|und) ", "", i)) for i in re.split(r"[;,\n]|\s(?:and|und)\s", ans) if norm(i)]
        if q.set_options is None:
            known = {i: i for i in items if re.fullmatch(r"[ac]\d{3,}", i)}
            gold = {name(i) for i in q.gold_set}
        else:
            known = {name(n): name(m) for m, names in q.set_options.items() for n in (m, *names)}
            gold = {name(m) for m in q.gold_set}
        if not items or any(len(i.split()) > 6 for i in items):
            return None
        if all(i in known for i in items):
            return {known[i] for i in items} == gold
        # A short item that is no member at all is an invented one.
        invented = q.set_options is not None and not any(f" {k} " in f" {i} " for i in items if i not in known for k in known)
        return False if invented else None
    said, right, wrong = name(ans), {name(v) for v in [q.gold, *q.aliases]}, {name(v) for v in q.distractors}
    if said in right | wrong:
        return said in right
    items = {name(i) for i in re.split(r"[;,\n]|\s(?:and|und|or|oder)\s", ans) if norm(i)}
    if items and items <= right | wrong:  # several bare values where the question asks for one
        return not items & wrong
    return None


def rule_correct(q: qmod.Question, a: Dict) -> bool:
    ans = a.get("answer", "") or ""
    abstained = bool(a.get("abstain")) or ABSTAIN_TEXT in ans.lower()
    if q.abstention_kind == "undecided":
        return _correct_undecided(ans, q, abstained)
    if q.abstain:
        return abstained
    if abstained:
        return False
    plain = _plain_value(q, ans)
    if plain is not None:
        return plain
    if q.gold_set is not None:
        return named_set(q, ans) == set(q.gold_set)
    if q.type == "provenance":
        return _provenance_correct(q.gold, ans, a.get("citations", []))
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
    na = f" {name(ans)} "
    found = [na.find(f" {name(v)} ") for v in values if norm(v)]
    found = [i for i in found if i >= 0]
    return min(found) if found else None


def multi_value(q: qmod.Question, a: Dict) -> bool:
    """The answer names another value of the gold's attribute, whichever comes first. Worth a second look."""
    return _first(a.get("answer", "") or "", q.distractors) is not None


@functools.lru_cache(maxsize=2048)
def _stored(store: Path, tag: str, path: str) -> Optional[str]:
    """A file of a snapshot as text, or None. Stores also hold databases, so undecodable bytes are replaced."""
    r = subprocess.run(["git", "show", f"{tag}:{path}"], cwd=store, capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def citation_support(run_dir: Path, q: qmod.Question, a: Dict) -> Optional[float]:
    """Share of checkpoint citations supporting the value, its provenance or the required context."""
    cites = [c for c in a.get("citations", []) if isinstance(c, str) and c.strip()]
    if not cites or q.abstain:
        return None
    store = run_dir / "store"
    ok = 0
    for c in cites:
        c = c.strip().lstrip("./").split("#")[0]
        body = _stored(store, f"cp-{q.checkpoint:02d}", c)
        if body is None:
            continue
        needles = q.gold_sources if q.type == "provenance" else [q.gold] + q.aliases
        # Raw structural evidence has an identity. A rejected option or another
        # project's identical value isn't evidence, even when it matches literally.
        raw = _RAW_SOURCE.fullmatch(Path(c).name)
        if raw and (q.copy_sources is not None or q.type == "provenance"):
            ok += raw[1] in q.gold_sources or raw[1] in (q.copy_sources or ())
            continue
        # Curated pages and older question files retain text-based scoring.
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
    answers = auditmod.read_jsonl(src)
    qmod.check_recorded(qs, answers, run_dir, qfile)
    for a in answers:
        q = qs[a["qid"]]
        r = rule_correct(q, a)
        l = llm_correct(q, a, cmd) if cmd else None
        rows.append({**{k: a[k] for k in ("qid", "arm", "harness", "run", "checkpoint", "type")}, "condition": a.get("condition") or "tools", "corpus": corpus_id,
                     "question": q.text,
                     "correct_rule": r, "correct_llm": l, "correct": l if l is not None else r,
                     **({"set_f1": set_f1(q, a)} if q.gold_set is not None else {}),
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
