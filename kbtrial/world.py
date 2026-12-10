"""Deterministic synthetic world and hidden fact ledger.

The ledger is the ground truth. Sources are rendered from it (render.py) and
questions are generated from it (questions.py), never from the sources.

Every ledger entry is one fact: (subject, attribute) -> value, valid from a
week on, optionally replacing an earlier entry (supersedes). Each entry names
the source document that states it.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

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
ROLES = ["engineering lead", "product owner", "data architect", "delivery manager",
         "QA lead", "security officer", "UX lead", "consultant"]
RISKS = ["vendor delay", "missing test data", "unclear scope", "budget overrun",
         "key person leaving", "licence audit", "performance issues", "legal review"]

START = dt.date(2026, 1, 5)  # a Monday


@dataclass
class Fact:
    id: str
    week: int
    date: str
    subject: str           # e.g. "project:billing migration"
    attribute: str         # e.g. "go_live"
    value: str
    source: str            # source document id
    supersedes: Optional[str] = None
    aliases: List[str] = field(default_factory=list)


@dataclass
class Source:
    id: str
    week: int
    date: str
    kind: str              # meeting | email | chat | decision | doc
    title: str
    project: Optional[str]
    people: List[str]
    facts: List[str]       # fact ids stated in this source
    noise: List[str] = field(default_factory=list)  # fact ids mentioned misleadingly (rumours)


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

    def to_json(self) -> dict:
        d = asdict(self)
        return d

    def save(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "ledger.jsonl", "w", encoding="utf-8") as f:
            for fact in self.facts:
                f.write(json.dumps(asdict(fact), ensure_ascii=True) + "\n")
        meta = {k: v for k, v in self.to_json().items() if k not in ("facts",)}
        (out / "world.json").write_text(json.dumps(meta, indent=1, ensure_ascii=True), encoding="utf-8")

    @staticmethod
    def load(path: Path) -> "World":
        meta = json.loads((path / "world.json").read_text(encoding="utf-8"))
        facts = [Fact(**json.loads(line)) for line in (path / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        sources = [Source(**s) for s in meta.pop("sources")]
        return World(facts=facts, sources=sources, **meta)


def week_date(week: int, weekday: int = 0) -> dt.date:
    return START + dt.timedelta(weeks=week - 1, days=weekday)


class _Builder:
    def __init__(self, seed: int, weeks: int, n_people: int, n_clients: int, n_projects: int):
        self.r = random.Random(seed)
        self.seed, self.weeks = seed, weeks
        names = [f"{a} {b}" for a in FIRST for b in LAST]
        self.r.shuffle(names)
        seen_first = set()
        people = []
        for n in names:  # unique first names keep questions unambiguous
            if n.split()[0] not in seen_first:
                people.append(n)
                seen_first.add(n.split()[0])
            if len(people) == n_people:
                break
        self.people = {p: {"role": self.r.choice(ROLES)} for p in people}
        self.clients = {c: {} for c in self.r.sample(CLIENTS, n_clients)}
        self.projects: Dict[str, Dict[str, str]] = {}
        for pname in self.r.sample(PROJECT_WORDS, n_projects):
            self.projects[pname] = {"client": self.r.choice(list(self.clients))}
        self.facts: List[Fact] = []
        self.sources: List[Source] = []
        self.current: Dict[tuple, Fact] = {}
        self.n_fact = 0
        self.n_src = 0

    # -- primitives -------------------------------------------------------
    def source(self, week: int, kind: str, title: str, project: Optional[str], people: List[str], weekday: int) -> Source:
        self.n_src += 1
        d = week_date(week, weekday).isoformat()
        s = Source(id=f"S{self.n_src:04d}", week=week, date=d, kind=kind, title=title,
                   project=project, people=people, facts=[])
        self.sources.append(s)
        return s

    def fact(self, src: Source, subject: str, attribute: str, value: str, aliases: Optional[List[str]] = None) -> Fact:
        self.n_fact += 1
        prev = self.current.get((subject, attribute))
        f = Fact(id=f"F{self.n_fact:05d}", week=src.week, date=src.date, subject=subject,
                 attribute=attribute, value=value, source=src.id,
                 supersedes=prev.id if prev else None, aliases=aliases or [])
        self.facts.append(f)
        self.current[(subject, attribute)] = f
        src.facts.append(f.id)
        return f

    def team(self, k: int) -> List[str]:
        return self.r.sample(list(self.people), k)

    # -- world ------------------------------------------------------------
    def build(self) -> World:
        r = self.r
        projects = list(self.projects)
        # Week 1: kickoff docs establish stable facts for every project.
        for i, p in enumerate(projects):
            members = self.team(4)
            src = self.source(1 + i % 2, "doc", f"Project charter: {p}", p, members, weekday=i % 5)
            self.fact(src, f"project:{p}", "client", self.projects[p]["client"])
            self.fact(src, f"project:{p}", "owner", members[0])
            self.fact(src, f"project:{p}", "tech_stack", r.choice(TECH))
            self.fact(src, f"project:{p}", "cloud", r.choice(CLOUD))
            go = week_date(r.randint(14, 30), 4)
            self.fact(src, f"project:{p}", "go_live", go.isoformat(), aliases=[go.strftime("%d %B %Y").lstrip("0")])
            self.fact(src, f"project:{p}", "status", "active")
            self.projects[p]["members"] = ", ".join(members)
        for c in self.clients:
            src = self.source(1, "email", f"Introduction: {c}", None, self.team(2), weekday=r.randint(0, 4))
            contact = r.choice(list(self.people))
            self.fact(src, f"client:{c}", "account_lead", contact)

        action_counter = 0
        for week in range(1, self.weeks + 1):
            for p in r.sample(projects, k=min(len(projects), r.randint(4, 7))):
                attendees = self.team(r.randint(3, 6))
                owner = self.current[(f"project:{p}", "owner")].value
                if owner not in attendees:
                    attendees[0] = owner
                src = self.source(week, "meeting", f"{p} weekly sync", p, attendees, weekday=r.randint(0, 4))
                roll = r.random()
                if roll < 0.18 and week > 3:
                    go = week_date(min(self.weeks + 8, week + r.randint(6, 20)), 4)
                    self.fact(src, f"project:{p}", "go_live", go.isoformat(), aliases=[go.strftime("%d %B %Y").lstrip("0")])
                elif roll < 0.28 and week > 5:
                    self.fact(src, f"project:{p}", "owner", r.choice([a for a in attendees if a != owner] or attendees))
                elif roll < 0.40:
                    self.fact(src, f"project:{p}", "top_risk", r.choice(RISKS))
                elif roll < 0.48 and week > 4:
                    self.fact(src, f"project:{p}", "cloud", r.choice(CLOUD))
                # action items: open some, close some
                for _ in range(r.randint(0, 2)):
                    action_counter += 1
                    aid = f"A{action_counter:03d}"
                    who = r.choice(attendees)
                    self.fact(src, f"action:{aid}", "item", f"{who.split()[0]} to {r.choice(['send the estimate', 'update the test plan', 'book the workshop', 'review the contract', 'fix the build', 'draft the cutover plan', 'clarify the data model'])}")
                    self.fact(src, f"action:{aid}", "project", p)
                    self.fact(src, f"action:{aid}", "state", "open")
                open_items = [k[0] for k, f in self.current.items()
                              if k[1] == "state" and f.value == "open" and self.current[(k[0], "project")].value == p]
                for subj in r.sample(open_items, k=min(len(open_items), r.randint(0, 2))):
                    self.fact(src, subj, "state", "done")
            # a few emails per week with person-level facts
            for _ in range(r.randint(2, 4)):
                who = r.choice(list(self.people))
                src = self.source(week, r.choice(["email", "chat"]), f"Note about {who.split()[0]}", None, [who] + self.team(1), weekday=r.randint(0, 4))
                attr = r.choice(["role", "location", "role"])
                if attr == "role":
                    self.fact(src, f"person:{who}", "role", r.choice(ROLES))
                else:
                    self.fact(src, f"person:{who}", "location", r.choice(["Munich", "Hamburg", "Berlin", "Stuttgart", "remote", "Frankfurt"]))
            # occasional project close
            if week > self.weeks * 0.6 and r.random() < 0.15:
                p = r.choice(projects)
                if self.current[(f"project:{p}", "status")].value == "active":
                    src = self.source(week, "decision", f"Decision record: close {p}", p, self.team(2), weekday=4)
                    self.fact(src, f"project:{p}", "status", "done", aliases=["closed"])

        never = [{"subject": f"client:{c}", "attribute": "budget"} for c in self.clients]
        never += [{"subject": f"project:{p}", "attribute": "sponsor"} for p in projects[:4]]
        return World(seed=self.seed, weeks=self.weeks, people=self.people, clients=self.clients,
                     projects=self.projects, facts=self.facts, sources=self.sources, never_stated=never)


def generate(seed: int = 1, weeks: int = 26, n_people: int = 40, n_clients: int = 6, n_projects: int = 12) -> World:
    return _Builder(seed, weeks, n_people, n_clients, n_projects).build()


def value_at(world: World, subject: str, attribute: str, week: int) -> Optional[Fact]:
    """Latest fact for (subject, attribute) valid at the end of `week`."""
    best = None
    for f in world.facts:
        if f.subject == subject and f.attribute == attribute and f.week <= week:
            if best is None or (f.date, f.id) >= (best.date, best.id):
                best = f
    return best
