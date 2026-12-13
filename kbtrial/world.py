"""Deterministic synthetic world and hidden fact ledger.

The ledger is the ground truth. Sources are rendered from it (render.py) and
questions are generated from it (questions.py), never from the sources.

Every ledger entry is one fact: (subject, attribute) -> value, valid from
its event date and known from its source's arrival week. A fact can replace
an earlier entry (supersedes) even if that entry arrives later.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Union

FIRST = ["Anna", "Ben", "Clara", "David", "Elif", "Felix", "Greta", "Hannes", "Ines", "Jonas",
         "Katrin", "Lukas", "Mara", "Nils", "Olga", "Paul", "Quentin", "Rosa", "Sven", "Tara",
         "Ulrich", "Vera", "Wim", "Xenia", "Yusuf", "Zoe", "Arne", "Bianca", "Cem", "Dana",
         "Emil", "Frieda", "Gero", "Hanna", "Ivo", "Jule", "Kai", "Lena", "Moritz", "Nora"]
LAST = ["Albers", "Brandt", "Conrad", "Dietz", "Engel", "Fuchs", "Graf", "Hahn", "Imhof", "Jansen",
        "Kraus", "Lange", "Meyer", "Neumann", "Otto", "Pohl", "Quast", "Roth", "Sauer", "Thiel",
        "Unger", "Vogt", "Winter", "Yilmaz", "Zander"]
CLIENTS = ["Nordwind Logistics", "Helix Pharma", "Brightline Energy", "Kestrel Insurance",
           "Orbis Retail", "Talvik Automotive", "Marlow Bank", "Quill Media"]
PROJECT_WORDS = ["billing migration", "data platform", "customer portal", "claims automation",
                 "pricing engine", "supply forecast", "identity rollout", "mobile app relaunch",
                 "ERP cutover", "analytics lakehouse", "API gateway", "document AI pilot",
                 "partner onboarding", "fraud scoring", "loyalty programme", "field service app"]
TECH = ["Kotlin", "TypeScript", "Python", "Go", "Java", "Rust", "C#", "Scala"]
CLOUD = ["AWS", "Azure", "GCP", "on-premises", "STACKIT", "IONOS"]
_LOCATIONS = ["Munich", "Hamburg", "Berlin", "Stuttgart", "remote", "Frankfurt"]
ROLES = ["engineering lead", "product owner", "data architect", "delivery manager",
         "QA lead", "security officer", "UX lead", "consultant"]
CODENAMES = ["Falcon", "Heron", "Lynx", "Otter", "Kestrel", "Marten", "Puffin", "Badger", "Osprey", "Wren",
             "Bison", "Ibex", "Plover", "Stoat", "Tern", "Vole"]
RISKS = ["vendor delay", "missing test data", "unclear scope", "budget overrun",
         "key person leaving", "licence audit", "performance issues", "legal review"]

START = dt.date(2026, 1, 5)  # a Monday

_ACTION_TASKS = ["send the estimate", "update the test plan", "book the workshop", "review the contract",
                 "fix the build", "draft the cutover plan", "clarify the data model"]
_DEFAULT_RATES = {"split_facts": 0.35, "late_arrival": 0.20, "conflicts": 0.20, "corrections": 0.20,
                  "tentative_statements": 0.20, "implicit_linking": 0.20, "multi_project_meetings": 0.20,
                  "threads": 0.20, "duplicates": 0.20, "shared_names": 0.20, "reworded_questions": 0.20}
_CONTACT_FIRST = ["Ayla", "Carlo", "Doris", "Elias", "Farah", "Ida", "Jan", "Mina"]
_SUPPORT_WINDOWS = ["weekday mornings", "weekends only", "business hours", "around the clock"]
_AUTHORITY = {"doc": "decision_record", "decision": "decision_record", "meeting": "confirmed_minutes",
              "contract": "signed_contract"}
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def date_alias(date: dt.date) -> str:
    """Structural scenes use English dates regardless of the embedding process's LC_TIME."""
    return f"{date.day} {_MONTHS[date.month - 1]} {date.year}"


def _feature_rates(rates: dict) -> Dict[str, float]:
    if not isinstance(rates, dict):
        raise ValueError("rates file must contain a JSON object")
    validated = {}
    for name, rate in rates.items():
        if name not in _DEFAULT_RATES:
            raise ValueError(f"unknown feature rate: {name}")
        if type(rate) not in (int, float) or not 0 <= rate <= 1 or (name == "split_facts" and rate == 0):
            bounds = "greater than 0 and at most 1" if name == "split_facts" else "between 0 and 1"
            raise ValueError(f"rate {name} must be a number {bounds}")
        validated[name] = float(rate)
    return validated


def read_rates(path: Path) -> Dict[str, float]:
    return _feature_rates(json.loads(path.read_text(encoding="utf-8")))


@dataclass
class Fact:
    id: str
    week: int              # arrival week
    date: str              # event date
    subject: str           # e.g. "project:billing migration"
    attribute: str         # e.g. "go_live"
    value: str
    source: str            # source document id
    supersedes: Optional[str] = None
    aliases: List[str] = field(default_factory=list)
    authority: Optional[str] = None  # absent from legacy ledger rows


@dataclass
class Source:
    id: str
    week: int              # arrival week
    date: str              # event date
    kind: str              # meeting | email | chat | decision | doc | contract | discussion | forwarded_email
    title: str
    project: Optional[str]
    people: List[str]
    facts: List[str]       # fact ids established here, not repetitions of earlier sources
    noise: List[Dict[str, str]] = field(default_factory=list)  # rumours: wrong {subject, attribute, value}


@dataclass
class Turn:
    speaker: str
    kind: str
    fact_ids: List[str] = field(default_factory=list)
    referents: Dict[str, Union[str, int]] = field(default_factory=dict)  # turn indices are zero-based
    language: str = "en"
    options: List[str] = field(default_factory=list)


@dataclass
class World:
    seed: int
    weeks: int
    people: Dict[str, Dict[str, str]]
    clients: Dict[str, Dict[str, str]]
    projects: Dict[str, Dict[str, str]]
    facts: List[Fact]
    sources: List[Source]
    never_stated: List[Dict[str, str]]  # (subject, attribute) pairs for abstention questions
    difficulty: str = "basic"
    scenes: Dict[str, List[Turn]] = field(default_factory=dict)  # keyed by source id
    rates: Dict[str, float] = field(default_factory=dict)

    def to_json(self) -> dict:
        d = asdict(self)
        for row in d["facts"]:
            if row["authority"] is None:
                del row["authority"]
        if self.difficulty != "structural":
            del d["scenes"], d["rates"]
        return d

    def save(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        meta = self.to_json()
        with open(out / "ledger.jsonl", "w", encoding="utf-8") as f:
            for row in meta.pop("facts"):
                f.write(json.dumps(row, ensure_ascii=True) + "\n")
        if self.difficulty == "structural":
            rates = meta.pop("rates")
            (out / "rates.json").write_text(json.dumps(rates, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (out / "world.json").write_text(json.dumps(meta, indent=1, ensure_ascii=True), encoding="utf-8")

    @staticmethod
    def load(path: Path) -> "World":
        meta = json.loads((path / "world.json").read_text(encoding="utf-8"))
        facts = [Fact(**json.loads(line)) for line in (path / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        sources = [Source(**s) for s in meta.pop("sources")]
        if meta.get("difficulty") == "structural":
            meta["scenes"] = {sid: [Turn(**t) for t in turns] for sid, turns in meta["scenes"].items()}
            meta["rates"] = read_rates(path / "rates.json")
        return World(facts=facts, sources=sources, **meta)


def week_date(week: int, weekday: int = 0) -> dt.date:
    return START + dt.timedelta(weeks=week - 1, days=weekday)


def _share_names(people: List[str], seed: int, rate: float) -> None:
    """Pair distinct identities without changing the staffing or event draws."""
    if not rate:
        return
    rng = random.Random(f"{seed}:shared_names")
    half = len(people) // 2
    draws = [rng.random() for _ in range(half)]
    for rank, i in enumerate(sorted(range(half), key=draws.__getitem__)):
        if rank >= 2 and draws[i] >= rate:
            break
        first, last = people[i].split()
        surname = people[i + half].split()[1]
        if surname == last:
            surname = LAST[(LAST.index(last) + 1) % len(LAST)]
        people[i + half] = f"{first} {surname}"


class _Builder:
    def __init__(self, seed: int, weeks: int, n_people: int, n_clients: int, n_projects: int,
                 difficulty: str, rates: Dict[str, float]):
        self.r = random.Random(seed)
        # Keep hard-mode extras and structural scene choices off the world stream.
        self.difficulty = difficulty
        self.h = random.Random(seed * 7919 + 13) if difficulty == "hard" else None
        self.scene_rng = random.Random(seed * 104729 + 17) if difficulty == "structural" else None
        self.rates = rates
        self.arrival_rng = None  # enabled after the week-1 introductions
        self.last_closure_arrival: Dict[tuple, int] = {}  # (project, item text) -> week
        self.implicit_closures: Dict[str, Fact] = {}  # closure fact id -> original item fact
        self.seed, self.weeks = seed, weeks
        names = [f"{a} {b}" for a in FIRST for b in LAST]
        self.r.shuffle(names)
        seen_first = set()
        people = []
        for n in names:  # Start with unique first names in all modes.
            if n.split()[0] not in seen_first:
                people.append(n)
                seen_first.add(n.split()[0])
            if len(people) == n_people:
                break
        if difficulty == "structural":
            staff = len(people)
            rng = random.Random(f"{seed}:contacts")
            people.extend(f"{first} {rng.choice(LAST)}" for first in _CONTACT_FIRST[:n_clients])
            _share_names(people, seed, rates["shared_names"])
            people, contacts = people[:staff], people[staff:]
        self.people = {p: {"role": self.r.choice(ROLES)} for p in people}
        self.clients = {c: {} for c in self.r.sample(CLIENTS, n_clients)}
        if difficulty == "structural":
            for client, contact in zip(self.clients, contacts):
                self.clients[client]["contact"] = contact
        self.projects: Dict[str, Dict[str, str]] = {}
        for pname in self.r.sample(PROJECT_WORDS, n_projects):
            self.projects[pname] = {"client": self.r.choice(list(self.clients))}
        self.facts: List[Fact] = []
        self.sources: List[Source] = []
        self.current: Dict[tuple, Fact] = {}
        self.n_fact = 0
        self.n_src = 0
        self.statements: Dict[str, List[Turn]] = {}

    # -- primitives -------------------------------------------------------
    def _arrival(self, week: int, rng: Optional[random.Random]) -> int:
        if rng is None or week == self.weeks:
            return week
        # Always draw both so raising the rate doesn't reschedule existing late sources.
        late = rng.random() < self.rates["late_arrival"]
        lag = rng.randint(1, 3)
        return min(week + lag, self.weeks) if late else week

    def source(self, week: int, kind: str, title: str, project: Optional[str], people: List[str], weekday: int,
               *, arrival: Optional[int] = None) -> Source:
        self.n_src += 1
        d = week_date(week, weekday).isoformat()
        if arrival is None:
            arrival = self._arrival(week, self.arrival_rng)
        s = Source(id=f"S{self.n_src:04d}", week=arrival, date=d, kind=kind, title=title,
                   project=project, people=people, facts=[])
        self.sources.append(s)
        return s

    def fact(self, src: Source, subject: str, attribute: str, value: str, aliases: Optional[List[str]] = None) -> Fact:
        self.n_fact += 1
        f = Fact(id=f"F{self.n_fact:05d}", week=src.week, date=src.date, subject=subject,
                 attribute=attribute, value=value, source=src.id, aliases=aliases or [])
        if self.difficulty == "structural":
            f.authority = _AUTHORITY.get(src.kind, src.kind)
        self.facts.append(f)
        self._record(f)
        src.facts.append(f.id)
        return f

    def _record(self, fact: Fact) -> None:
        key = (fact.subject, fact.attribute)
        previous = self.current.get(key)
        fact.supersedes = previous.id if previous else None
        self.current[key] = fact

    def _go_live(self, src: Source, project: str, go: dt.date) -> None:
        alias = date_alias(go) if self.difficulty == "structural" else go.strftime("%d %B %Y").lstrip("0")
        self.fact(src, f"project:{project}", "go_live", go.isoformat(), aliases=[alias])

    def team(self, k: int) -> List[str]:
        return self.r.sample(list(self.people), k)

    # -- world ------------------------------------------------------------
    def build(self) -> World:
        r = self.r
        projects = list(self.projects)
        structural = self.difficulty == "structural"
        if structural:
            revision_rng = random.Random(self.seed * 65539 + 29)
            corrected = self._selected(revision_rng, "corrections")
            # Keep the codename independent of charter id, kickoff slot and CR meaning.
            codes = ["Swift" if c == "Kestrel" else c for c in CODENAMES]  # avoid Kestrel Insurance
            roles = ["client representative", "change reviewer"] * ((len(projects) + 1) // 2)
            random.Random(f"{self.seed}:codenames").shuffle(codes)
            random.Random(f"{self.seed}:cr_roles").shuffle(roles)
        # Week 1: kickoff docs establish stable facts for every project.
        for i, p in enumerate(projects):
            members = self.team(4)
            # Structural syncs come after their charters, including in the first week.
            week, weekday = (1, 0) if structural else (1 + i % 2, i % 5)
            src = self.source(week, "doc", f"Project charter: {p}", p, members, weekday=weekday)
            if structural:
                src.title += " (decision record)"
            self.fact(src, f"project:{p}", "client", self.projects[p]["client"])
            self.fact(src, f"project:{p}", "owner", members[0])
            for attr, choices in (("tech_stack", TECH), ("cloud", CLOUD)):
                value = r.choice(choices)
                if structural and p in corrected:
                    # Vary the path to the decision without changing the underlying world.
                    other = revision_rng.choice([v for v in choices if v != value])
                    if attr == "tech_stack":
                        self._statement(src, attr, value, correction=other, reverse=True)
                    else:
                        self._statement(src, attr, other, correction=value)
                else:
                    self.fact(src, f"project:{p}", attr, value)
            go = week_date(r.randint(14, 30), 4)
            self._go_live(src, p, go)
            self.fact(src, f"project:{p}", "status", "active")
            if self.difficulty == "hard":
                self.fact(src, f"project:{p}", "codename", CODENAMES[i % len(CODENAMES)])
            elif structural:
                contact = self.clients[self.projects[p]["client"]]["contact"]
                members.append(contact)
                self.fact(src, f"project:{p}", "codename", codes[i])
                self.fact(src, f"project:{p}", "cr_role", roles[i])
                self.fact(src, f"project:{p}", "cr_contact", contact)
            self.projects[p]["members"] = ", ".join(members)
        # A one-week trial needs Thursday and Friday for follow-ups before the query.
        last_intro = 2 if structural and self.weeks == 1 else 4
        for c in self.clients:
            src = self.source(1, "email", f"Introduction: {c}", None, self.team(2), weekday=min(r.randint(0, 4), last_intro))
            contact = r.choice(list(self.people))
            self.fact(src, f"client:{c}", "account_lead", contact)
            if structural:
                client_contact = self.clients[c]["contact"]
                src.people.append(client_contact)
                self.fact(src, f"client:{c}", "contact", client_contact)

        if structural:
            self.arrival_rng = random.Random(self.seed * 65537 + 23)
        action_counter = 0
        for week in range(1, self.weeks + 1):
            for p in r.sample(projects, k=min(len(projects), r.randint(4, 7))):
                attendees = self.team(r.randint(3, 6))
                owner = self.current[(f"project:{p}", "owner")].value
                if owner not in attendees:
                    attendees[0] = owner
                elif structural:
                    attendees.remove(owner)
                    attendees.insert(0, owner)
                weekday = r.randint(1 if structural else 0, 4)
                src = self.source(week, "meeting", f"{p} weekly sync", p, attendees, weekday=weekday)
                if structural:
                    src.title = "Confirmed minutes: " + src.title
                roll = r.random()
                if roll < 0.18 and week > 3:
                    go = week_date(min(self.weeks + 8, week + r.randint(6, 20)), 4)
                    self._go_live(src, p, go)
                elif roll < 0.28 and week > 5:
                    self.fact(src, f"project:{p}", "owner", r.choice([a for a in attendees if a != owner] or attendees))
                elif roll < 0.40:
                    self.fact(src, f"project:{p}", "top_risk", r.choice(RISKS))
                elif roll < 0.48 and week > 4:
                    self.fact(src, f"project:{p}", "cloud", r.choice(CLOUD))
                # In structural mode only items that predate the meeting can be closed.
                if structural:
                    self._close_actions(src)
                for _ in range(r.randint(0, 2)):
                    action_counter += 1
                    aid = f"action:A{action_counter:03d}"
                    who = r.choice(attendees)
                    if not structural:
                        who = who.split()[0]
                    self.fact(src, aid, "item", f"{who} to {r.choice(_ACTION_TASKS)}")
                    self.fact(src, aid, "project", p)
                    self.fact(src, aid, "state", "open")
                if not structural:
                    self._close_actions(src)
                if self.difficulty == "hard":
                    self._rumour(src, p, attendees)
            # a few emails per week with person-level facts
            for _ in range(r.randint(2, 4)):
                who = r.choice(list(self.people))
                kind = r.choice(["email", "chat"])
                recipient = [r.choice([p for p in self.people if p != who])] if structural else self.team(1)
                name = who.split()[0]
                if structural and recipient[0].split()[0] == name:
                    name = who
                src = self.source(week, kind, f"Note about {name}", None, [who] + recipient,
                                  weekday=r.randint(0, 4))
                attr = r.choice(["role", "location", "role"])
                if attr == "role":
                    self.fact(src, f"person:{who}", "role", r.choice(ROLES))
                else:
                    self.fact(src, f"person:{who}", "location", r.choice(_LOCATIONS))
            if self.difficulty == "hard":
                self._hard_week(week, projects)
            # occasional project close
            if week > self.weeks * 0.6 and r.random() < 0.15:
                p = r.choice(projects)
                if self.current[(f"project:{p}", "status")].value == "active":
                    src = self.source(week, "decision", f"Decision record: close {p}", p, self.team(2), weekday=4)
                    self.fact(src, f"project:{p}", "status", "done", aliases=["closed"])

        if structural:
            self._threads()
            self._joint_minutes()
            self._authority_sources()
            self._link_contracts()
            self._duplicates()
            never = self._review_days()
            # Only consultancy staff can be sampled for internal roles and tasks.
            for client, details in self.clients.items():
                self.people[details["contact"]] = {"client": client}
            # Person notes within a week are not necessarily generated in event order.
            self.current.clear()
            for f in sorted(self.facts, key=lambda f: (f.date, f.id)):
                self._record(f)
        else:
            never = [{"subject": f"client:{c}", "attribute": "budget"} for c in self.clients]
            never += [{"subject": f"project:{p}", "attribute": "sponsor"} for p in projects[:4]]
        return World(seed=self.seed, weeks=self.weeks, people=self.people, clients=self.clients,
                     projects=self.projects, facts=self.facts, sources=self.sources, never_stated=never,
                     difficulty=self.difficulty, rates=self.rates,
                     scenes=self._scenes() if structural else {})

    def _close_actions(self, src: Source) -> None:
        open_items = [subj for (subj, attr), f in self.current.items()
                      if attr == "state" and f.value == "open" and self.current[(subj, "project")].value == src.project]
        picked = self.r.sample(open_items, k=min(len(open_items), self.r.randint(0, 2)))
        # Count before any closures in this source, including items with an identical owner and task.
        if not picked:
            return
        if self.difficulty == "structural":
            descriptions = Counter(self.current[(subj, "item")].value for subj in open_items)
        for subj in picked:
            done = self.fact(src, subj, "state", "done")
            if self.difficulty == "structural":
                item = self.current[(subj, "item")]
                key = (src.project, item.value)
                # Until the opening and earlier closures have arrived, use an explicit id.
                prior = self.last_closure_arrival.get(key, 0)
                if descriptions[item.value] == 1 and self.scene_rng.random() < 0.5 and max(item.week, prior) <= src.week:
                    self.implicit_closures[done.id] = item
                self.last_closure_arrival[key] = max(prior, src.week)

    # -- structural mode ----------------------------------------------------
    def _selected(self, rng: random.Random, feature: str, candidates=None) -> set:
        rate = self.rates[feature]
        draws = {key: rng.random() for key in (self.projects if candidates is None else candidates)}
        selected = {key for key, draw in draws.items() if draw < rate}
        if draws and rate and not selected:
            selected.add(min(draws, key=draws.get))
        return selected

    def _statement(self, src: Source, attr: str, value: str, correction: Optional[str] = None,
                   reverse: bool = False) -> None:
        """Resolve a contested term before it can enter any ledger history."""
        subject = f"project:{src.project}"
        previous = self.current.get((subject, attr))
        speaker = src.people[0]
        if src.kind == "discussion" or (src.kind == "chat" and previous.authority == "signed_contract"):
            self.statements[src.id] = [Turn(speaker, "conflict", referents={"fact": previous.id}, options=[value])]
            return
        if correction is None:
            self.fact(src, subject, attr, value)
            return

        turns = self.statements.setdefault(src.id, [])
        first = len(turns)
        turns.append(Turn(speaker, "claim", options=[value]))
        turns.append(Turn(speaker, "corrects", referents={"turn": first}, options=[correction]))
        if reverse:
            turns.append(Turn(speaker, "reverses", referents={"turn": first + 1}, options=[value]))
        # Only the last turn establishes a fact; earlier versions remain visible in the scene.
        fact = self.fact(src, subject, attr, turns[-1].options[0])
        for index in range(first, len(turns) - 1):
            turns[index].referents["fact"] = fact.id
        turns[-1].fact_ids.append(fact.id)

    def _authority_sources(self) -> None:
        rule = self.source(1, "doc", "How we work", None, [next(iter(self.people))], weekday=0, arrival=1)
        # A short run may never schedule a meeting with some members of a pair.
        # The week-one distribution list makes every staff identity visible.
        self.statements[rule.id] = [
            Turn(rule.people[0], "authority_rule"),
            Turn(rule.people[0], "distribution", referents={"staff": ", ".join(sorted(self.people))}),
        ]
        rng = random.Random(self.seed * 65543 + 31)
        conflicts = self._selected(rng, "conflicts")
        week = min(2, self.weeks)
        # Issue every contract before adding optional sources: their ids and arrivals
        # must not depend on how many other projects have conflicting statements.
        remarks = []
        for p, project in self.projects.items():
            people = project["members"].split(", ")[:2]
            contract = self.source(week, "contract", f"Signed contract: {p}", p, people, weekday=0)
            support, alternative = rng.sample(_SUPPORT_WINDOWS, 2)
            self._statement(contract, "support_window", support)
            language = self.current[(f"project:{p}", "tech_stack")].value
            other = rng.choice([v for v in TECH if v != language])
            if p in conflicts:
                remarks.append((p, people, alternative, other))
        for p, people, alternative, other in remarks:
            chat = self.source(week, "chat", f"Support rota: {p}", p, people, weekday=2)
            self._statement(chat, "support_window", alternative)
            meeting = self.source(week, "discussion", f"Unconfirmed meeting notes: {p}", p, people, weekday=3)
            self._statement(meeting, "tech_stack", other)

    def _link_contracts(self) -> None:
        implicit = self._selected(random.Random(f"{self.seed}:contracts"), "implicit_linking")
        charters = {s.project: s for s in self.sources if s.kind == "doc" and s.project}
        slots = {}
        for i, (project, charter) in enumerate(charters.items()):
            # Half-hour slots on kickoff Monday are unique even for identical teams.
            slot = f"{9 + i // 2:02d}:{30 * (i % 2):02d}"
            slots[project] = slot
            self.statements.setdefault(charter.id, []).append(
                Turn(charter.people[0], "kickoff", referents={"time": slot}))
        for src in self.sources:
            if src.kind == "contract" and src.project in implicit:
                src.title = "Signed contract: support terms"
                charter = charters[src.project]
                ref = {"source": charter.id, "time": slots[src.project], "date": charter.date}
                self.statements[src.id] = [Turn(src.people[0], "terms", src.facts, ref)]

    def _joint_minutes(self) -> None:
        rng = random.Random(f"{self.seed}:minutes")
        projects = list(self.projects)
        rng.shuffle(projects)
        pairs = list(zip(projects[::2], projects[1::2]))
        selected = self._selected(rng, "multi_project_meetings", pairs)
        # Each project has at most one sync in week one. Leave its date clear
        # so the portfolio review can never create a same-day risk tie.
        friday = week_date(1, 4).isoformat()
        syncs = {s.project: s.date for s in self.sources if s.kind == "meeting" and s.date <= friday}
        for pair in pairs:
            if pair not in selected:
                continue
            attendees = list(dict.fromkeys(person for p in pair for person in self.projects[p]["members"].split(", ")))
            busy = {syncs.get(p) for p in pair}
            day = next(d for d in range(4, 0, -1) if week_date(1, d).isoformat() not in busy)
            # Key optional sources by identity, not by position in the arrival stream.
            pair_rng = random.Random(f"{self.seed}:minutes:{pair}")
            src = self.source(1, "meeting", "Confirmed minutes: portfolio risk review", None, attendees, day,
                              arrival=self._arrival(1, pair_rng))
            for project, risk in zip(pair, pair_rng.sample(RISKS, 2)):
                self.fact(src, f"project:{project}", "top_risk", risk)

    def _threads(self) -> None:
        """Split directory updates into a question and its reply, delivered together."""
        messages = {s.id: s for s in self.sources if s.kind in ("email", "chat")}
        channels = {"email": [], "chat": []}
        for f in self.facts:
            if f.subject.startswith("person:"):
                channels[messages[f.source].kind].append(f)
        for kind, facts in channels.items():
            rng = random.Random(f"{self.seed}:threads:{kind}")
            selected = self._selected(rng, "threads", (f.id for f in facts))
            for f in facts:
                if f.id not in selected:
                    continue
                request = messages[f.source]
                event = dt.date.fromisoformat(request.date)
                week = (event - START).days // 7 + 1
                request.title = "Directory update (09:00)"
                request.people.reverse()
                request.facts.clear()
                choices = ROLES if f.attribute == "role" else _LOCATIONS
                options = [f.value, rng.choice([v for v in choices if v != f.value])]
                rng.shuffle(options)
                self.statements[request.id] = [
                    Turn(request.people[0], "request", referents={"attribute": f.attribute}, options=options)]
                reply = self.source(week, kind, "Re: Directory update (10:00)", None,
                                    request.people[::-1], event.weekday(), arrival=request.week)
                f.source = reply.id
                reply.facts.append(f.id)
                self.statements[reply.id] = [Turn(reply.people[0], "reply", [f.id], {"source": request.id})]

    def _duplicates(self) -> None:
        """Repeat introductions without creating a new ledger event or changing provenance."""
        rng = random.Random(f"{self.seed}:duplicates")
        introductions = {f.source for f in self.facts if f.attribute == "account_lead"}
        originals = {s.id: s for s in self.sources if s.id in introductions}
        selected = self._selected(rng, "duplicates", originals)
        for sid, original in originals.items():
            if sid not in selected:
                continue
            sender, recipient = original.people[:2]
            colleague = rng.choice([p for p in self.people if p not in original.people])
            week, day = (2, 0) if self.weeks > 1 else (1, 3)
            arrivals = random.Random(f"{self.seed}:copies:{sid}")
            forward = self.source(week, "forwarded_email", "Fwd: " + original.title, None, [recipient, colleague],
                                  day, arrival=self._arrival(week, arrivals))
            reminder = self.source(week, "email", "Re: " + original.title, None, [sender, recipient, colleague],
                                   day + 1, arrival=self._arrival(week, arrivals))
            ref = {"source": sid, "original_fact": original.facts[0]}
            self.statements[forward.id] = [Turn(recipient, "forward", referents=ref)]
            self.statements[reminder.id] = [Turn(sender, "near_duplicate", referents=ref)]

    def _review_days(self) -> List[Dict[str, str]]:
        """Vary which reviews have a decision, a suggestion or no day mentioned at all."""
        rng = random.Random(self.seed * 65551 + 37)
        tentative = self._selected(rng, "tentative_statements")
        never = []
        for src in self.sources:
            if src.kind != "doc" or not src.project:
                continue
            reviews = [f"review:{topic} review for {src.project}" for topic in ("design", "security", "release")]
            rng.shuffle(reviews)
            day, suggestion = rng.sample(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], 2)
            self.fact(src, reviews.pop(), "review_day", day)
            if src.project in tentative:
                ref = {"subject": reviews.pop(), "attribute": "review_day"}
                self.statements.setdefault(src.id, []).append(
                    Turn(src.people[1], "tentative", referents=ref, options=[suggestion]))
            never.extend({"subject": review, "attribute": "review_day"} for review in reviews)
        return never

    def _scenes(self) -> Dict[str, List[Turn]]:
        rate = self.rates["split_facts"]
        candidates = [f for f in self.facts if f.attribute == "go_live"]
        split = {f.id for f in candidates if self.scene_rng.random() < rate}
        if not split:
            # Even a one-project corpus must have a split fact.
            split.add(candidates[0].id)
        facts = {f.id: f for f in self.facts}
        scenes = {}
        first_names = Counter(p.split()[0] for p in self.people)
        for src in self.sources:
            speaker = src.people[0]
            mentioned = set(src.people)
            turns = self.statements.get(src.id, [])
            established = {fid for turn in turns for fid in turn.fact_ids}
            opened_here = {facts[fid].value for fid in src.facts if facts[fid].attribute == "item"}
            for fid in src.facts:
                if fid in established:
                    continue
                f = facts[fid]
                if fid in split:
                    date = dt.date.fromisoformat(f.value)
                    other_date = date + dt.timedelta(weeks=self.scene_rng.choice((-1, 1)))
                    options = sorted([f.value, other_date.isoformat()])
                    index = len(turns)
                    turns.extend([
                        Turn(speaker, "topic", [fid], {"subject": f.subject}),
                        Turn(src.people[1], "proposal", [fid], {"turn": index}, options=options),
                        Turn(speaker, "decision", [fid], {"turn": index + 1}),
                    ])
                elif f.subject.startswith("action:") and f.attribute == "state" and f.value == "done":
                    referents = {"subject": f.subject, "source": facts[f.supersedes].source}
                    reporter = speaker
                    item = self.implicit_closures.get(fid)
                    if item is not None and item.value not in opened_here:
                        owner = item.value.partition(" to ")[0]
                        reporter = next(p for p in src.people if p != owner)
                        referents["item"] = item.id
                        mentioned.add(owner)
                    turns.append(Turn(reporter, "closes_item", [fid], referents))
                else:
                    if f.attribute == "account_lead":
                        mentioned.add(f.value)
                    turns.append(Turn(speaker, "fact", [fid]))
            # Even a later turn can name an absent namesake, e.g. an action's owner.
            for turn in turns:
                if turn.kind != "fact":
                    continue
                fact = facts[turn.fact_ids[0]]
                if fact.attribute not in ("owner", "cr_contact", "contact"):
                    continue
                first = fact.value.split()[0]
                if first_names[first] > 1 and fact.value in src.people and not any(
                        p != fact.value and p.split()[0] == first for p in mentioned):
                    turn.referents["mention"] = first
            scenes[src.id] = turns or [Turn(speaker, "context")]
        return scenes

    # -- hard mode ----------------------------------------------------------
    def _rumour(self, src: Source, p: str, attendees: List[str]) -> None:
        """A wrong, hedged value in a meeting: true sources and decoys now share the same words."""
        h = self.h
        if h.random() >= 0.3:
            return
        changed = {self._attr(fid) for fid in src.facts}
        attr = h.choice(["go_live", "owner", "cloud"])
        if attr in changed:
            return
        cur = self.current[(f"project:{p}", attr)].value
        if attr == "go_live":
            wrong = week_date(src.week + h.randint(3, 14), 4).isoformat()
        elif attr == "owner":
            wrong = h.choice([a for a in attendees if a != cur] or [cur])
        else:
            wrong = h.choice([c for c in CLOUD if c != cur])
        if wrong != cur:
            src.noise.append({"subject": f"project:{p}", "attribute": attr, "value": wrong})

    def _attr(self, fid: str) -> str:
        return next(f.attribute for f in reversed(self.facts) if f.id == fid)

    def _hard_week(self, week: int, projects: List[str]) -> None:
        h = self.h
        # more person-level notes, some carrying a rumour about someone else
        for _ in range(h.randint(1, 3)):
            who = h.choice(list(self.people))
            src = self.source(week, h.choice(["email", "chat"]), f"Quick note from {who.split()[0]}", None,
                              [who] + h.sample(list(self.people), 1), weekday=h.randint(0, 4))
            if h.random() < 0.5:
                self.fact(src, f"person:{who}", "location", h.choice(["Munich", "Hamburg", "Berlin", "Stuttgart", "remote", "Frankfurt"]))
            else:
                self.fact(src, f"person:{who}", "role", h.choice(ROLES))
            if h.random() < 0.3:
                other = h.choice([x for x in self.people if x != who])
                cur = self.current.get((f"person:{other}", "role"))
                wrong = h.choice([x for x in ROLES if not cur or x != cur.value])
                src.noise.append({"subject": f"person:{other}", "attribute": "role", "value": wrong})
        # filler: documents that name projects but state no facts
        for _ in range(h.randint(1, 3)):
            ps = h.sample(projects, k=min(2, len(projects)))
            self.source(week, h.choice(["email", "doc"]), h.choice(["IT notice", "Office update", "All-hands notes",
                        "Lunch and learn", "Team offsite planning"]), None, h.sample(list(self.people), 2),
                        weekday=h.randint(0, 4)).noise.append({"subject": "filler", "attribute": "projects",
                                                              "value": "|".join(ps)})


def generate(seed: int = 1, weeks: int = 26, n_people: int = 40, n_clients: int = 6, n_projects: int = 12,
             difficulty: str = "basic", rates: Optional[Dict[str, float]] = None) -> World:
    effective = {}
    if difficulty == "structural":
        if weeks < 1 or n_projects < 1:
            raise ValueError("structural mode needs at least one week and one project")
        # Defaults belong to new worlds, never to a historical corpus loaded from disk.
        effective = _DEFAULT_RATES.copy()
        if rates is not None:
            effective.update(_feature_rates(rates))
    elif rates is not None:
        raise ValueError("feature rates require structural mode")
    return _Builder(seed, weeks, n_people, n_clients, n_projects, difficulty, effective).build()


def value_at(world: World, subject: str, attribute: str, week: int) -> Optional[Fact]:
    """Latest by event date among facts known at the end of `week`."""
    best = None
    for f in world.facts:
        if f.subject == subject and f.attribute == attribute and f.week <= week:
            if best is None or (f.date, f.id) >= (best.date, best.id):
                best = f
    return best
