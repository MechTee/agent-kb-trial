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

from . import lexicon
from .world import CLOUD, LOCATIONS, RISKS, ROLES, SUPPORT_WINDOWS, Fact, World, date_alias, value_at, week_date

TYPES = {  # share of the question set, from the trial design
    "single": 0.20,
    "multi_hop": 0.15,
    "temporal": 0.15,
    "update": 0.15,
    "aggregation": 0.10,
    "provenance": 0.15,
    "abstention": 0.10,
}
STRUCTURAL_TYPES = {  # state questions (update, aggregation, set) are 35%
    "single": 0.10,
    "multi_hop": 0.15,
    "temporal": 0.10,
    "update": 0.15,
    "aggregation": 0.10,
    "set": 0.10,
    "cause": 0.10,
    "provenance": 0.10,
    "abstention": 0.10,
}
# What a comparison of two dates can name, with the wordings an answer may use.
COMPARED = {"go_live": ("go-live date", ["go-live date", "go-live", "go live"]), "cloud": ("hosting", ["hosting"]),
            "owner": ("owner", ["owner"]), "status": ("status", ["status"]), "top_risk": ("top risk", ["top risk", "risk"])}

ATTR_TEXT = {
    "client": "Which client is the {name} project for?",
    "owner": "Who owns the {name} project?",
    "cr_role": "What does CR mean on the {name} project?",
    "cr_contact": "Who is the CR on the {name} project?",
    "tech_stack": "Which programming language is the {name} project built in?",
    "support_window": "What is the support window for the {name} project?",
    "review_day": "What day was agreed for the {name}?",
    "cloud": "Where does the {name} project run (cloud or hosting)?",
    "go_live": "What is the go-live date of the {name} project?",
    "status": "Is the {name} project still active or closed?",
    "top_risk": "What is the biggest risk on the {name} project?",
    "account_lead": "Who is our account lead for {name}?",
    "role": "What is {name}'s role?",
    "location": "Where is {name} based?",
}


ABSTAIN = "not in the knowledge base"

# Values that sources also state in German and that have more than one good translation. The question names the choices,
# so a store or an agent that writes "supplier delay" for "Lieferantenverzug" is not marked wrong for its wording.
CHOICES = {"role": ROLES, "top_risk": RISKS, "support_window": SUPPORT_WINDOWS, "cloud": CLOUD, "location": LOCATIONS}


def wording(subject: str, attribute: str, structural: bool = True) -> str:
    """The question about one attribute of one subject."""
    if structural and subject.startswith("commitment:"):
        return "Which client was commitment {name} made to?"
    if structural and attribute == "cloud":  # sources say where a project will run, before it runs anywhere
        return "What is the latest agreed hosting of the {name} project?"
    return ATTR_TEXT[attribute]


def choices(attribute: str) -> str:
    """The closed list a structural question ends with, or nothing. It includes the way out, or it would ask for a guess."""
    return f" Answer with one of: {offer(CHOICES[attribute])}." if attribute in CHOICES else ""


def offer(values) -> str:
    return "; ".join([*sorted(values), ABSTAIN])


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
    gold_set: Optional[List[str]] = None  # set questions only; `gold` is the same set as one string
    set_options: Optional[Dict[str, List[str]]] = None  # members an answer can name, with aliases; None: ids

    def to_json(self) -> dict:
        row = asdict(self)
        for name in ("copy_sources", "gold_set", "set_options"):
            if row[name] is None:
                del row[name]
        if not self.abstention_kind:
            del row["abstention_kind"], row["proposed_values"]
        return row


VALUE_TYPES = ("single", "multi_hop", "temporal", "update")  # the gold is one value of a ledger attribute
EVIDENCE_TYPES = (*VALUE_TYPES, "aggregation", "set", "cause")  # gold_sources suffice to derive the gold (proof/solve.py)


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
    if any(c > 1 for c in times.values()):
        return []
    # A later source that repeats the value is no change; the first statement of each value stands for it.
    return [f for i, f in enumerate(known) if not (structural and i and f.value == known[i - 1].value)]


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
            if q.type in EVIDENCE_TYPES and code.source not in q.gold_sources:
                q.gold_sources.append(code.source)


def _state_questions(world: World, hist: Dict[tuple, List[Fact]], checkpoints, evidence, add) -> None:
    """Counts, sets and causes: golds that need several sources combined over time."""
    rng = random.Random(f"{world.seed}:state_questions")
    slips = {(f.source, f.subject): f for f in world.facts if f.attribute == "go_live_cause"}
    causes = offer(lexicon.CAUSES)

    def known(subject, attribute, cp):
        return [f for f in hist.get((subject, attribute), ()) if f.week <= cp]

    def support(facts):
        return list(dict.fromkeys(sid for f in facts for sid in evidence(f)))

    items = sorted({s for s, _ in hist if s.startswith("action:")})
    promises = sorted({s for s, _ in hist if s.startswith("commitment:")})
    for cp in checkpoints:
        # Records of one kind that have arrived: subject -> (group, still open, facts).
        def records(subjects, group):
            out = defaultdict(list)
            for s in subjects:
                states, opened = known(s, "state", cp), known(s, group, cp)
                if states and opened:  # a closure can arrive before the late minutes that opened the item
                    out[opened[0].value.partition(" to ")[0]].append((s.split(":")[1], states[-1].value == "open", opened + states))
            return out

        by_person, by_client = records(items, "item"), records(promises, "client")
        for template, groups in (("Which open action items are assigned to {}? Give all ids.", by_person),
                                 ("Which commitments to {} are still open? Give all ids.", by_client)):
            for label, entries in sorted(groups.items()):
                gold = sorted(i for i, is_open, _ in entries if is_open)
                sources = support(f for *_, fs in entries for f in fs)
                if gold and len(entries) > 1:
                    add("set", cp, template.format(label), "; ".join(gold), sources=sources, gold_set=gold, template=template)
                if groups is by_client and len(entries) > 1:
                    add("aggregation", cp, f"How many of the numbered commitments (C001 and up) to {label} are still open?", str(len(gold)), number_word(len(gold)),
                        sources, template="open commitments")

        owners = {p: known(f"project:{p}", "owner", cp) for p in world.projects}
        codes = {p: known(f"project:{p}", "codename", cp) for p in world.projects}
        options = {p: [p, *(f.value for f in codes[p])] for p in world.projects}
        for person in sorted({fs[-1].value for fs in owners.values() if fs}):
            gold = sorted(p for p, fs in owners.items() if fs and fs[-1].value == person)
            handled = [f for fs in owners.values() if any(x.value == person for x in fs) for f in fs]
            if len(gold) > 1 or len({f.subject for f in handled}) > 1:
                add("set", cp, f"Which projects does {person} own now? Name all of them.", "; ".join(gold),
                    sources=support(handled), gold_set=gold, set_options=options, template="projects of owner")

        hosted = {p: _known_history(hist.get((f"project:{p}", "cloud"), []), cp, True) for p in world.projects}
        if all(hosted.values()):
            everywhere = support(f for fs in hosted.values() for f in fs)
            for cloud in sorted({fs[-1].value for fs in hosted.values()}):
                gold = sorted(p for p, fs in hosted.items() if fs[-1].value == cloud)
                if len(gold) < len(hosted):
                    add("set", cp, f"Which projects have {cloud} as their latest agreed hosting? Name all of them.", "; ".join(gold), sources=everywhere,
                        gold_set=gold, set_options=options, template="projects on host")
        plans = {p: _known_history(hist.get((f"project:{p}", "go_live"), []), cp, True) for p in world.projects}
        if all(plans.values()):
            everywhere = support(f for fs in plans.values() for f in fs)
            for month in sorted({f.date[:7] for fs in plans.values() for f in fs[1:]}):
                gold = sorted(p for p, fs in plans.items()
                              if any(b.date[:7] == month and b.value != a.value for a, b in zip(fs, fs[1:])))
                if gold and len(gold) < len(plans):
                    name = dt.date.fromisoformat(month + "-01").strftime("%B %Y")
                    add("set", cp, f"For which projects was an existing go-live date moved to another day in {name}? Name all of them.",
                        "; ".join(gold),
                        sources=everywhere, gold_set=gold, set_options=options, template="moved in month")

        for project in world.projects:
            subject = f"project:{project}"
            owner, risk = (_known_history(hist.get((subject, a), []), cp, True) for a in ("owner", "top_risk"))
            moves = _known_history(hist.get((subject, "go_live"), []), cp, True)

            def as_of(history, date):
                """The value on a day of its own: a change on the same day has no order to it."""
                before = [f for f in history if f.date <= date]
                return None if not before or before[-1].date == date else before[-1]

            if len(moves) > 1:
                held = as_of(owner, moves[-1].date)
                if held:
                    add("multi_hop", cp, f"Who owned the {project} project when its go-live date was last changed?", held.value,
                        sources=support([*moves, *(f for f in owner if f.date <= moves[-1].date)]), template="owner at last move")
                count = sum(a.value != b.value for a, b in zip(moves, moves[1:]))
                add("aggregation", cp, f"How many times has the go-live date of the {project} project been changed so far?",
                    str(count), number_word(count), support(moves), template="moves")
            for f in owner[1:]:
                then = as_of(risk, f.date)
                if then and [x.value for x in owner].count(f.value) == 1:
                    add("multi_hop", cp, f"What was the biggest risk on the {project} project when {f.value} took it over?"
                        + choices("top_risk"), then.value, sources=support([f, *(r for r in risk if r.date <= f.date)]), template="risk at handover")
            if owner:
                person = owner[-1].value
                for attribute, text in (("role", "What is the job role of the person who owns the {} project now?"),
                                        ("location", "Where is the person based who owns the {} project now?")):
                    now = _known_history(hist.get((f"person:{person}", attribute), []), cp, True)
                    if now:
                        add("multi_hop", cp, text.format(project) + choices(attribute), now[-1].value, sources=support([*owner, *now]), template=attribute)
            if cp >= 3:
                histories = {a: _known_history(hist.get((subject, a), []), cp, True) for a in COMPARED}
                changed = {f.date for h in histories.values() for f in h}
                date = week_date(rng.randint(1, cp - 2), 4)
                while date.isoformat() in changed:  # a change on the day itself has two answers
                    date -= dt.timedelta(days=1)
                then, now = {}, {}
                for attribute, history in histories.items():
                    before = [f for f in history if f.date <= date.isoformat()]
                    if before:
                        then[attribute], now[attribute] = before[-1], history[-1]
                gold = sorted(COMPARED[a][0] for a in then if then[a].value != now[a].value)
                if gold and len(gold) < len(then):
                    names = {COMPARED[a][0]: COMPARED[a][1] for a in then}
                    add("set", cp, f"Compare the {project} project on {date.isoformat()} with today. Which of these are different "
                        f"now: {', '.join(sorted(names))}? Name only those that are different.", "; ".join(gold),
                        sources=support([*then.values(), *now.values()]), gold_set=gold, set_options=names, template="compare")

            later = [(a, b) for a, b in zip(moves, moves[1:]) if b.value > a.value]
            # A late source can turn a move that was announced without a cause into a slip; no gold rests on that.
            if later and all((b.source, subject) in slips for _, b in later):
                last = later[-1][1]
                add("cause", cp, f"Why did the go-live of the {project} project slip most recently? Answer with one of: {causes}.",
                    slips[last.source, subject].value, sources=support(moves), template="last")
                for _, move in later:
                    if [f.value for f in moves].count(move.value) == 1:
                        add("cause", cp, f"Why did the go-live of the {project} project move to {move.value}? Answer with one of: "
                            f"{causes}.", slips[move.source, subject].value, sources=support([move]))


_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def number_word(n: int) -> List[str]:
    return [_WORDS[n]] if n < len(_WORDS) else []


def generate(world: World, n: int = 300, checkpoints=(4, 12, 26), seed: int = 0) -> List[Question]:
    r = random.Random(world.seed * 1000 + seed)
    hist = _history(world)
    checkpoints = [c for c in checkpoints if c <= world.weeks] or [world.weeks]
    pools: Dict[str, List[Question]] = defaultdict(list)

    first_names = Counter(p.split()[0] for p in world.people) if world.difficulty == "hard" else None
    structural = world.difficulty == "structural"
    types = STRUCTURAL_TYPES if structural else TYPES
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
    by_codename = set(world.codename_sources)
    charters = {f.subject: f.source for f in world.facts if f.attribute == "codename"} if structural else {}
    item_project = {f.subject: f"project:{f.value}" for f in world.facts if f.attribute == "project"}

    def evidence(f):
        sources = [f.source]
        if f.id in context_by_fact:
            sources.append(context_by_fact[f.id])
        if f.source in by_codename:  # only the charter says which project the codename is
            charter = charters[item_project.get(f.subject, f.subject)]
            if charter not in sources:
                sources.append(charter)
        return sources

    templates: Dict[tuple, str] = {}

    def q(t, cp, text, gold, aliases=(), sources=(), abstain=False, kind="", proposals=(), gold_set=None, set_options=None,
          template=""):
        aliases = list(aliases)
        templates[t, cp, text] = template
        if first_names and gold in world.people:
            first = gold.split()[0]
            if first_names[first] == 1:
                aliases.append(first)
        pools[t].append(Question(id="", type=t, checkpoint=cp, text=text, gold=gold,
                                 aliases=aliases, gold_sources=list(sources), abstain=abstain,
                                 abstention_kind=kind, proposed_values=list(proposals), gold_set=gold_set,
                                 set_options=set_options))

    for (subj, attr), h in hist.items():
        if attr not in ATTR_TEXT:
            continue
        name = subj.split(":", 1)[1]
        for cp in checkpoints:
            known = _known_history(h, cp, structural)
            if not known:
                continue
            cur = known[-1]
            text = wording(subj, attr, structural).format(name=name)
            offered = choices(attr) if structural else ""
            if len(known) == 1 and (structural or len(h) == 1):
                sources = evidence(cur)
                if cur.id in conflict_week and conflict_week[cur.id] <= cp:
                    sources.insert(1, rule_source)
                # Three turns for review days: next to the undecided ones, the wording must not give the abstention away.
                turn = f"{attr}{int(cur.id[1:]) % 3}" if attr == "review_day" else attr
                q("single", cp, text + offered, cur.value, cur.aliases, sources, template=turn)
            elif len(known) >= 2:
                q("update", cp, text + " (current value)" + offered, cur.value, cur.aliases, evidence(cur))
                # Preserve a historical split before sampling discards all but one past date.
                split_history = [f for f in known[:-1] if f.id in split_options] if attr == "go_live" and split_options else []
                old = r.choice(split_history) if split_history else known[r.randrange(len(known) - 1)]
                asked = old.date
                if structural:
                    # Ask just before the change, so late minutes can revise the same past answer.
                    nxt = known[known.index(old) + 1]
                    asked = (dt.date.fromisoformat(nxt.date) - dt.timedelta(days=1)).isoformat()
                if not structural or asked > old.date:
                    q("temporal", cp, f"{text[:-1]} as of {asked}?{offered}", old.value, old.aliases, evidence(old))
            # provenance: which document first stated the current value
            first = next(f for f in known if f.value == cur.value)
            asked = (f"Which source document first established that the answer to \"{text}\" is {cur.value}? A document that only "
                     "proposes it or lists options does not count. Give its id or file." if structural else
                     f"Which source document first recorded that the answer to \"{text}\" is {cur.value}? Give its id or file.")
            q("provenance", cp, asked, first.source, [], [first.source])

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
                q("multi_hop", cp, f"Which client is the project owned by {o.value} for?", c.value, [],
                  list(dict.fromkeys([o.source, c.source])) if structural else [o.source, c.source], template="client of owner")
            lead = value_at(world, f"client:{c.value}", "account_lead", cp) if c else None
            if lead:
                q("multi_hop", cp, f"Who is the account lead of the client behind the {p} project?", lead.value, [], [c.source, lead.source])

    # aggregation: open action items per project at checkpoint
    for cp in checkpoints:
        for p in world.projects:
            open_n = 0
            seen = []
            for (subj, attr), h in hist.items():
                if attr != "project" or not subj.startswith("action:"):
                    continue
                pf = value_at(world, subj, "project", cp)
                st = value_at(world, subj, "state", cp)
                if pf and st and pf.value == p:
                    open_n += st.value == "open"
                    if structural:
                        seen += [sid for f in hist[(subj, "state")] if f.week <= cp for sid in evidence(f)]
            if seen or not structural:  # "0" and "no such items recorded" are both right for a project without any
                # talk is full of promises without a number; the question must not leave open whether they count
                q("aggregation", cp, f"How many of the numbered action items (A001 and up) are open on the {p} project?" if structural
                  else f"How many action items are open on the {p} project?", str(open_n),
                  number_word(open_n), list(dict.fromkeys(seen)))

    if structural:
        _state_questions(world, hist, checkpoints, evidence, q)

    # abstention
    for cp in checkpoints:
        for ns in world.never_stated:
            name = ns["subject"].split(":", 1)[1]
            if ns["attribute"] in ATTR_TEXT:
                q("abstention", cp, wording(ns["subject"], ns["attribute"], structural).format(name=name)
                  + (choices(ns["attribute"]) if structural else ""),
                  ABSTAIN, abstain=True, kind="never_mentioned", template="never")
            else:
                label = "budget" if ns["attribute"] == "budget" else "executive sponsor"
                q("abstention", cp, f"What is the {label} of {name}?", ABSTAIN, abstain=True, template="never")
        for src, turn in tentative:
            if src.week <= cp:
                ref = turn.referents
                name = ref["subject"].split(":", 1)[1]
                q("abstention", cp, ATTR_TEXT[ref["attribute"]].format(name=name) + choices(ref["attribute"]), ABSTAIN,
                  sources=[src.id], abstain=True, kind="undecided", proposals=turn.options,
                  template=f"undecided{int(src.id[1:]) % 3}")
    if structural:
        # Facts that nobody has stated yet about somebody or something the sources do name. A pair that any source
        # touches before it is settled (a chat message, say) is left out: whether that counts would be open to dispute.
        by_id = {f.id: f for f in world.facts}
        touched: Dict[tuple, int] = {}
        for src in world.sources:
            for turn in world.scenes[src.id]:
                pairs = [(by_id[i].subject, by_id[i].attribute) for i in (*turn.fact_ids, turn.referents.get("fact")) if i in by_id]
                if "subject" in turn.referents and "attribute" in turn.referents:
                    pairs.append((turn.referents["subject"], turn.referents["attribute"]))
                for pair in pairs:
                    touched[pair] = min(src.week, touched.get(pair, src.week))
        for cp in checkpoints:
            people = {f.value for f in world.facts if f.week <= cp and f.attribute in ("owner", "account_lead")}
            subjects = [(f"person:{p}", ("role", "location")) for p in sorted(people)]
            subjects += [(f"project:{p}", ("support_window", "top_risk")) for p in world.projects]
            subjects += [(f"client:{c}", ("account_lead",)) for c in sorted(world.clients)
                         if any(f.value == c and f.week <= cp for f in world.facts if f.attribute == "client")]
            for subject, attributes in subjects:
                for attribute in attributes:
                    if touched.get((subject, attribute), 99) > cp:
                        q("abstention", cp, wording(subject, attribute).format(name=subject.split(":", 1)[1]) + choices(attribute),
                          ABSTAIN, abstain=True, kind="never_mentioned", template=attribute)

    # Prefer one question about a split fact without changing the mix or checkpoint counts.
    # The scene identifies coverage; the pool and all golds still come from the ledger.
    def uses_split(x):
        return any((sid, x.gold) in split_evidence for sid in x.gold_sources)

    need_split = bool(split_evidence)

    total = sum(types.values())
    out: List[Question] = []
    for t, share in types.items():
        want = round(n * share / total)
        pool = pools[t]
        r.shuffle(pool)
        if structural and t in ("single", "multi_hop", "aggregation", "set", "cause", "abstention"):
            # take the templates in turn; the most frequent one must not crowd out the rest
            turn: Dict[tuple, int] = Counter()
            order = []
            for x in pool:
                key = (x.checkpoint, templates[t, x.checkpoint, x.text])
                order.append((-turn[key], len(order), x))
                turn[key] += 1
            pool = [x for *_, x in sorted(order, key=lambda o: o[:2])]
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
        if x.type == "cause":
            x.aliases = lexicon.aliases(x.gold)
        offered = x.text.partition(" Answer with one of: ")[2].rstrip(".")
        if offered and not x.abstain:
            others = [c for c in offered.split("; ") if c not in (x.gold, ABSTAIN)]
            x.distractors = sorted(others + [a for c in others for a in lexicon.aliases(c)])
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
