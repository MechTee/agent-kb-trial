"""Generate questions with gold answers from the ledger only.

Each question is tied to a checkpoint week: it is asked against the store
snapshot taken at the end of that week. Only arrived facts are known;
their event dates determine what was true on the date in question.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from itertools import chain
from pathlib import Path
from typing import Dict, List, Optional

from .world import Fact, World, date_alias, value_at, week_date

TYPES = {  # share of the question set, from the trial design
    "single": 0.20,
    "multi_hop": 0.15,
    "temporal": 0.15,
    "update": 0.15,
    "aggregation": 0.10,
    "provenance": 0.15,
    "abstention": 0.10,
}

ATTR_TEXT = {
    "client": "Which client is the {name} project for?",
    "owner": "Who owns the {name} project?",
    "cr_role": "What does CR mean on the {name} project?",
    "cr_contact": "Who is the CR on the {name} project?",
    "tech_stack": "Which programming language is the {name} project built in?",
    "support_window": "What is the support window for the {name} project?",
    "review_day": "What day is the {name}?",
    "cloud": "Where does the {name} project run (cloud or hosting)?",
    "go_live": "What is the go-live date of the {name} project?",
    "status": "Is the {name} project still active or closed?",
    "top_risk": "What is the biggest risk on the {name} project?",
    "account_lead": "Who is our account lead for {name}?",
    "role": "What is {name}'s role?",
    "location": "Where is {name} based?",
}


@dataclass
class Question:
    id: str
    type: str
    checkpoint: int
    text: str
    gold: str
    aliases: List[str] = field(default_factory=list)
    gold_sources: List[str] = field(default_factory=list)
    abstain: bool = False
    distractors: List[str] = field(default_factory=list)  # competing values, including rejected scene options
    abstention_kind: str = ""
    proposed_values: List[str] = field(default_factory=list)
    copy_sources: Optional[List[str]] = None  # structural value questions only; copies available at checkpoint

    def to_json(self) -> dict:
        row = asdict(self)
        if self.copy_sources is None:
            del row["copy_sources"]
        if not self.abstention_kind:
            del row["abstention_kind"], row["proposed_values"]
        return row


VALUE_TYPES = ("single", "multi_hop", "temporal", "update")  # the gold is one value of a ledger attribute


def add_distractors(qs: List[Question], facts) -> List[Question]:
    """Give each value question the other values its attribute takes anywhere in the ledger.

    The judge uses them to tell "Azure (moved from GCP)" from "GCP, or possibly Azure". `facts` are Fact
    objects or ledger rows; the attribute is found by the gold value, so old question files can be filled too.
    A competing value counts under every name the gold would be accepted under: its ledger aliases, and its
    first name where the question accepts the gold's ("Arne, or possibly Ines" names Arne Thiel).
    """
    values: Dict[str, set] = defaultdict(set)
    alias: Dict[str, set] = defaultdict(set)
    for f in facts:
        attr, value, al = ((f["attribute"], f["value"], f.get("aliases") or []) if isinstance(f, dict)
                           else (f.attribute, f.value, f.aliases))
        if attr in ATTR_TEXT:
            values[attr].add(value)
            alias[value].update(al)
    for x in qs:
        if x.type in VALUE_TYPES and not x.distractors:
            same = set().union(*[v for v in values.values() if x.gold in v]) - {x.gold}
            names = set(same).union(*[alias[v] for v in same])
            if " " in x.gold and x.gold.split()[0] in x.aliases:  # hard corpora accept a person's first name
                names |= {v.split()[0] for v in same if " " in v}
            x.distractors = sorted(names - {x.gold} - set(x.aliases))
    return qs


def _history(world: World) -> Dict[tuple, List[Fact]]:
    h: Dict[tuple, List[Fact]] = defaultdict(list)
    for f in world.facts:
        h[(f.subject, f.attribute)].append(f)
    for v in h.values():
        v.sort(key=lambda f: (f.date, f.id))
    return h


def _known_history(hist: List[Fact], checkpoint: int, structural: bool) -> List[Fact]:
    """Unambiguous history, in event order. Legacy modes exclude repeated weeks globally."""
    known = [f for f in hist if f.week <= checkpoint]
    times = Counter(f.date for f in known) if structural else Counter(f.week for f in hist)
    return [] if any(c > 1 for c in times.values()) else known


def _prefer(picked, by_cp, matches, protect=None):
    """Cover a feature without changing the mix or displacing another feature's only question."""
    if any(map(matches, picked)):
        return True
    sole = protect and sum(map(protect, picked)) == 1

    def replace_one(predicate, skip):
        for i, x in enumerate(picked):
            if i == skip:
                continue
            pool = by_cp[x.checkpoint]
            for j, candidate in enumerate(pool):
                if predicate(candidate):
                    picked[i], pool[j] = candidate, x
                    return True
        return False

    slot = next(i for i, x in enumerate(picked) if protect(x)) if sole else None
    if replace_one(matches, skip=slot):
        return True
    if slot is None:
        return False
    # The only eligible conflict slot may hold our only split. Move the
    # split to another slot first, keeping both checkpoint quotas intact.
    pool = by_cp[picked[slot].checkpoint]
    candidate = next((x for x in pool if matches(x)), None)
    if candidate is None or not replace_one(protect, skip=slot):
        return False
    picked[slot] = candidate
    return True


def _reword(world: World, questions: List[Question], seed: int) -> None:
    """Use arrived charter names after sampling, without changing question ids or golds."""
    rate = world.rates.get("reworded_questions", 0)
    if not rate:
        return
    charters = {f.subject.split(":", 1)[1]: f for f in world.facts if f.attribute == "codename"}
    rng = random.Random(f"{world.seed}:{seed}:reworded_questions")
    eligible = []
    for q in questions:
        for project, code in charters.items():
            if code.week <= q.checkpoint and project in q.text:
                eligible.append((rng.random(), q, project, code))
                break
    if not eligible:
        return
    cutoff = min(draw for draw, *_ in eligible)
    for draw, q, project, code in eligible:
        if draw < rate or draw == cutoff:
            q.text = q.text.replace(project, code.value)
            if q.type in VALUE_TYPES and code.source not in q.gold_sources:
                q.gold_sources.append(code.source)


def generate(world: World, n: int = 300, checkpoints=(4, 12, 26), seed: int = 0) -> List[Question]:
    r = random.Random(world.seed * 1000 + seed)
    hist = _history(world)
    checkpoints = [c for c in checkpoints if c <= world.weeks] or [world.weeks]
    pools: Dict[str, List[Question]] = defaultdict(list)

    first_names = Counter(p.split()[0] for p in world.people) if world.difficulty == "hard" else None
    structural = world.difficulty == "structural"
    split_options = {fid: turn.options for turns in world.scenes.values() for turn in turns
                     if turn.kind == "proposal" and turn.options for fid in turn.fact_ids}
    split_evidence = set()
    conflict_week = {}
    context_by_fact = {}
    copies = defaultdict(list)
    rejected = defaultdict(set)
    rule_source = None
    tentative = []
    if structural:
        facts = {f.id: f for f in world.facts}
        for fid, options in split_options.items():
            f = facts[fid]
            split_evidence.add((f.source, f.value))
            for option in options:
                if option != f.value:
                    rejected[f.attribute].update((option, date_alias(dt.date.fromisoformat(option))))
        for src in world.sources:
            for t in world.scenes[src.id]:
                if t.kind in ("forward", "near_duplicate"):
                    copies[t.referents["source"]].append(src)
                if t.kind in ("terms", "reply"):
                    context_by_fact[t.fact_ids[0]] = t.referents["source"]
                if t.kind == "request":
                    rejected[t.referents["attribute"]].update(t.options)
                if t.kind == "authority_rule":
                    rule_source = src.id
                if t.kind == "tentative":
                    tentative.append((src, t))
                    rejected[t.referents["attribute"]].update(t.options)
                if "fact" not in t.referents:
                    continue
                f = facts[t.referents["fact"]]
                if t.kind == "conflict":
                    conflict_week[f.id] = src.week
                if t.options[0] != f.value:
                    rejected[f.attribute].add(t.options[0])

    def evidence(f):
        sources = [f.source]
        if f.id in context_by_fact:
            sources.append(context_by_fact[f.id])
        return sources

    def q(t, cp, text, gold, aliases=(), sources=(), abstain=False, kind="", proposals=()):
        aliases = list(aliases)
        if first_names and gold in world.people:
            first = gold.split()[0]
            if first_names[first] == 1:
                aliases.append(first)
        pools[t].append(Question(id="", type=t, checkpoint=cp, text=text, gold=gold,
                                 aliases=aliases, gold_sources=list(sources), abstain=abstain,
                                 abstention_kind=kind, proposed_values=list(proposals)))

    for (subj, attr), h in hist.items():
        if attr not in ATTR_TEXT:
            continue
        name = subj.split(":", 1)[1]
        for cp in checkpoints:
            known = _known_history(h, cp, structural)
            if not known:
                continue
            cur = known[-1]
            text = ATTR_TEXT[attr].format(name=name)
            if len(known) == 1 and (structural or len(h) == 1):
                sources = evidence(cur)
                if cur.id in conflict_week and conflict_week[cur.id] <= cp:
                    sources.insert(1, rule_source)
                q("single", cp, text, cur.value, cur.aliases, sources)
            elif len(known) >= 2:
                q("update", cp, text + " (current value)", cur.value, cur.aliases, evidence(cur))
                # Preserve a historical split before sampling discards all but one past date.
                split_history = [f for f in known[:-1] if f.id in split_options] if attr == "go_live" and split_options else []
                old = r.choice(split_history) if split_history else known[r.randrange(len(known) - 1)]
                asked = old.date
                if structural:
                    # Ask just before the change, so late minutes can revise the same past answer.
                    nxt = known[known.index(old) + 1]
                    asked = (dt.date.fromisoformat(nxt.date) - dt.timedelta(days=1)).isoformat()
                q("temporal", cp, f"{text[:-1]} as of {asked}?", old.value, old.aliases, evidence(old))
            # provenance: which document first stated the current value
            first = next(f for f in known if f.value == cur.value)
            q("provenance", cp, f"Which source document first recorded that the answer to \"{text}\" is {cur.value}? Give its id or file.",
              first.source, [], [first.source])

    # multi-hop: person -> project they own -> client
    for cp in checkpoints:
        for p in world.projects:
            o = value_at(world, f"project:{p}", "owner", cp)
            c = value_at(world, f"project:{p}", "client", cp)
            if not o:
                continue
            owners = [value_at(world, f"project:{pp}", "owner", cp) for pp in world.projects]
            owned = [x for x in owners if x and x.value == o.value]
            if c and len(owned) == 1 and _known_history(hist[(f"project:{p}", "owner")], cp, structural):
                q("multi_hop", cp, f"Which client is the project owned by {o.value} for?", c.value, [], [o.source, c.source])
            lead = value_at(world, f"client:{c.value}", "account_lead", cp) if c else None
            if lead:
                q("multi_hop", cp, f"Who is the account lead of the client behind the {p} project?", lead.value, [], [c.source, lead.source])

    # aggregation: open action items per project at checkpoint
    for cp in checkpoints:
        for p in world.projects:
            open_n = 0
            for (subj, attr), h in hist.items():
                if attr != "project" or not subj.startswith("action:"):
                    continue
                pf = value_at(world, subj, "project", cp)
                st = value_at(world, subj, "state", cp)
                if pf and st and pf.value == p and st.value == "open":
                    open_n += 1
            words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
            q("aggregation", cp, f"How many action items are open on the {p} project?", str(open_n),
              [words[open_n]] if open_n < len(words) else [])

    # abstention
    for cp in checkpoints:
        for ns in world.never_stated:
            name = ns["subject"].split(":", 1)[1]
            if ns["attribute"] in ATTR_TEXT:
                q("abstention", cp, ATTR_TEXT[ns["attribute"]].format(name=name),
                  "not in the knowledge base", abstain=True, kind="never_mentioned")
            else:
                label = "budget" if ns["attribute"] == "budget" else "executive sponsor"
                q("abstention", cp, f"What is the {label} of {name}?", "not in the knowledge base", abstain=True)
        for src, turn in tentative:
            if src.week <= cp:
                ref = turn.referents
                name = ref["subject"].split(":", 1)[1]
                q("abstention", cp, ATTR_TEXT[ref["attribute"]].format(name=name), "not in the knowledge base",
                  sources=[src.id], abstain=True, kind="undecided", proposals=turn.options)

    # Prefer one question about a split fact without changing the mix or checkpoint counts.
    # The scene identifies coverage; the pool and all golds still come from the ledger.
    def uses_split(x):
        return any((sid, x.gold) in split_evidence for sid in x.gold_sources)

    need_split = bool(split_evidence)

    total = sum(TYPES.values())
    out: List[Question] = []
    for t, share in TYPES.items():
        want = round(n * share / total)
        pool = pools[t]
        r.shuffle(pool)
        # spread over checkpoints
        by_cp = defaultdict(list)
        for x in pool:
            by_cp[x.checkpoint].append(x)
        picked: List[Question] = []
        while len(picked) < want and any(by_cp.values()):
            for cp in checkpoints:
                if by_cp[cp] and len(picked) < want:
                    picked.append(by_cp[cp].pop())
        if need_split and t in VALUE_TYPES:
            need_split = not _prefer(picked, by_cp, uses_split)
        if t == "single" and conflict_week:
            _prefer(picked, by_cp, lambda x: rule_source in x.gold_sources, protect=uses_split)
        if t == "provenance" and copies:
            _prefer(picked, by_cp, lambda x: any(s.week <= x.checkpoint for s in copies.get(x.gold, ())))
        if t == "abstention" and tentative:
            def undecided(x):
                return x.abstention_kind == "undecided"

            _prefer(picked, by_cp, undecided)
            _prefer(picked, by_cp, lambda x: not undecided(x), protect=undecided)
        out.extend(picked)
    r.shuffle(out)
    out.sort(key=lambda x: (x.checkpoint, x.type, x.text))
    if structural:
        _reword(world, out, seed)
    for i, x in enumerate(out):
        x.id = f"Q{i + 1:04d}"
        if structural and x.type in VALUE_TYPES:
            x.copy_sources = [s.id for sid in x.gold_sources for s in copies.get(sid, ()) if s.week <= x.checkpoint]
    # A rejected option competes across the attribute, but never enters the ledger.
    alternatives = ({"attribute": attr, "value": v} for attr, values in rejected.items() for v in values)
    if len(out) >= 10000:
        out.sort(key=lambda x: x.id)  # Legacy files use lexical order: Q1000, Q10000, Q1001.
    add_distractors(out, chain(world.facts, alternatives))
    if structural:
        by_first = defaultdict(set)
        for person in world.people:
            by_first[person.split()[0]].add(person)
        for x in out:
            if x.type in VALUE_TYPES and x.gold in world.people:
                # A namesake can be a competing answer even without holding this role.
                others = by_first[x.gold.split()[0]] - {x.gold}
                if others:
                    x.distractors = sorted(others.union(x.distractors))
    return out


def check_recorded(qs: Dict[str, Question], rows, run_dir: Path, qfile: Path) -> None:
    """Check all reused rows before modifying a run or invoking a paid harness."""
    require_text = None
    for row in rows:
        q = qs.get(row["qid"])
        if "question" not in row and require_text is None:
            # Old pilot results lack wording. Do not extend that exception to
            # structural corpora which can change wording under the same id.
            meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
            require_text = meta.get("requires_question_text") or any(
                path.is_file() and "reworded_questions" in json.loads(path.read_text(encoding="utf-8"))
                for path in {Path(meta["corpus"]) / "rates.json", qfile.parent / "rates.json"})
        if (q is None or row.get("checkpoint") != q.checkpoint
                or ("question" in row and row["question"] != q.text)
                or ("question" not in row and require_text)):
            raise SystemExit(f"{run_dir}: {row['qid']}: question wording or checkpoint cannot be matched; "
                             "use the original questions or start a new run directory")


def save(qs: List[Question], path: Path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for x in qs:
            f.write(json.dumps(x.to_json(), ensure_ascii=True) + "\n")


def load(path: Path) -> List[Question]:
    return [Question(**json.loads(l)) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
