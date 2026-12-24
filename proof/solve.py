#!/usr/bin/env python3
"""Prove the golds of a structural corpus from its documents alone.

    python3 proof/solve.py CORPUS [--out proof.jsonl]

This program does not import the generator and never opens world.json or ledger.jsonl. It reads what an agent
reads (the files under sources/, by arrival week) and the text of each question, applies the rules that the
source "How we work" states, and answers. Only then does it look at the gold. Every answer comes with the lines
it rests on. A gold that this program cannot reproduce is unproven and must not enter a comparison.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ENGLISH = {
    "Entwicklungsleitung": "engineering lead", "Produktverantwortung": "product owner", "Datenarchitektur": "data architect",
    "Lieferverantwortung": "delivery manager", "Testleitung": "QA lead", "Sicherheitsbeauftragung": "security officer",
    "UX-Leitung": "UX lead", "Beratung": "consultant", "Lieferantenverzug": "vendor delay",
    "fehlende Testdaten": "missing test data", "unklarer Umfang": "unclear scope", "Budgetüberschreitung": "budget overrun",
    "Weggang einer Schlüsselperson": "key person leaving", "Lizenzprüfung": "licence audit",
    "Performanceprobleme": "performance issues", "rechtliche Prüfung": "legal review",
    "Änderungswunsch des Kunden": "change request from the client", "Umzug des Rechenzentrums": "data centre move",
    "verspätete Hardwarelieferung": "delayed hardware delivery", "fehlgeschlagener Lasttest": "failed load test",
    "späte Freigabe durch den Kunden": "late client sign-off",
    "fehlende Schnittstellenspezifikation": "missing interface specification", "offene Sicherheitsbefunde": "open security findings",
    "Personalmangel im Test": "staff shortage in testing", "werktags vormittags": "weekday mornings",
    "nur am Wochenende": "weekends only", "zu Bürozeiten": "business hours", "rund um die Uhr": "around the clock",
    "München": "Munich", "im Homeoffice": "remote", "eigenes Rechenzentrum": "on-premises",
    "die Schätzung verschicken": "send the estimate", "den Testplan aktualisieren": "update the test plan",
    "den Workshop buchen": "book the workshop", "den Vertrag prüfen": "review the contract",
    "den Build reparieren": "fix the build", "den Umstellungsplan entwerfen": "draft the cutover plan",
    "das Datenmodell klären": "clarify the data model", "eine überarbeitete Schätzung": "a revised estimate",
    "den Testbericht": "the test report", "einen Schulungsplan": "a training plan",
    "die Architekturübersicht": "the architecture overview", "eine Liste der offenen Schnittstellen": "a list of open interfaces",
    "das Migrationshandbuch": "the migration runbook", "einen Entwurf des Betriebshandbuchs": "a draft operating manual",
    "eine aktualisierte Datenschutzvereinbarung": "an updated data protection agreement",
}
MONTHS = {m: i % 12 + 1 for i, m in enumerate(
    "January February March April May June July August September October November December "
    "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split())}
# What the speakers say when a date slips, by the reason a reader would give for it.
REASONS = [
    ("failed load test", r"load test collapsed|did not survive the load test|Lasttest ist bei der Hälfte|Lasttest haben wir nicht überstanden"),
    ("late client sign-off", r"signed off two weeks after|approval reached us far too late|erst zwei Wochen nach dem|Freigabe des Kunden kam viel zu spät"),
    ("missing interface specification", r"still have no specification for the interface|Nobody has sent us the interface|"
     r"fehlt immer noch die Spezifikation|Niemand hat uns die Schnittstellenspezifikation"),
    ("data centre move", r"data centre is relocating in exactly|are moving the data centre|zieht das Rechenzentrum um|Rechenzentrum zieht um"),
    ("open security findings", r"penetration test left findings|Security has not cleared us|Penetrationstest hat Befunde|Sicherheit hat uns nicht freigegeben"),
    ("staff shortage in testing", r"Two testers are out|test team is down to one|Zwei Tester fallen aus|Testteam besteht nur noch"),
    ("delayed hardware delivery", r"servers are still stuck|hardware arrives weeks later|Server hängen noch|Hardware kommt Wochen später"),
    ("change request from the client", r"wants an additional approval step|new requirement from the client|einen weiteren Freigabeschritt|kommt eine neue Anforderung"),
]
DAY = r"(Monday|Tuesday|Wednesday|Thursday|Friday)"
REVIEW = r"((?:design|security|release) review for .+?)"
ID = r"([AC]\d{3,})"


def english(value: str) -> str:
    return ENGLISH.get(value, value)


def iso(text: str) -> str:
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        return text
    day, month, year = text.replace(".", "").split()
    return dt.date(int(year), MONTHS[month], int(day)).isoformat()


class Document:
    def __init__(self, path: Path):
        text = path.read_text(encoding="utf-8")
        self.name = path.name
        self.id = re.search(r"-(S\d+)-", path.name)[1]
        self.kind = path.stem.split("-", 4)[4]
        self.week = int(path.parent.name.split("-")[1])
        self.lines = text.splitlines()
        self.title = self.lines[0][2:]
        self.date = re.search(r"^Date: (\S+)", text, re.M)[1]
        self.people = [p for label in ("Attendees", "Authors", "From", "To", "Signed by", "Exported by")
                       for m in re.findall(rf"^{label}: (.+?)\s*$", text, re.M) for p in m.split(", ")]
        self.body = []  # (speaker, words, the line as it stands)
        for line in self.lines[3:]:
            m = re.match(r"(?:\[\d+:\d+\] )?([A-Z][\w'-]+ [A-Z][\w'-]+): (.+)$", line)
            if m and m[1] in self.people:
                self.body.append((m[1], m[2], line))

    def person(self, name: str) -> str:
        """A first name alone means the one participant who has it."""
        if " " in name:
            return name
        match, = {p for p in self.people if p.split()[0] == name}
        return match


class Base:
    """What the documents establish: (subject, attribute) -> records of (event date, week, source id, value, line)."""

    def __init__(self, docs: list, partial: bool = False, early: bool = False):
        """`partial`: only the evidence of one question. What it does not explain stays unexplained; the full
        corpus must explain everything, so there an unknown name or an unmatched closure is an error.
        `early`: what has arrived by a week. A closure can arrive before the late minutes that opened the item."""
        self.partial = partial
        self.early = early
        self.docs = docs
        self.by_id = {d.id: d for d in self.docs}
        self.records = defaultdict(list)
        self.kickoffs = {}
        self.codes = {}
        self.code_doc = {}
        for d in self.docs:
            if d.title.startswith("Project charter: "):
                project = re.fullmatch(r"Project charter: (.+) \(decision record\)", d.title)[1]
                for _, words, line in d.body:
                    if m := re.fullmatch(r"The codename for (.+) is (\w+)\.", words):
                        self.codes[m[2]] = project
                        self.code_doc[project] = (d, line)
                    if m := re.fullmatch(r"These are the decisions from our (\d\d:\d\d) kickoff\.", words):
                        self.kickoffs[d.date, m[1]] = project
        self.projects = set(self.codes.values())
        self.tentative = defaultdict(list)
        self.unnamed = []
        for d in self.docs:
            self.read(d)
        self.close_unnamed()

    def project(self, name: str) -> str:
        name = self.codes.get(name, name)
        if name not in self.projects and not self.partial:
            raise KeyError(name)
        return name

    def kicked_off(self, date: str, time: str) -> str:
        if self.partial:
            return self.kickoffs.get((date, time), "unknown project")
        return self.kickoffs[date, time]

    def add(self, d: Document, subject: str, attribute: str, value: str, line: str) -> None:
        self.records[subject, attribute].append((d.date, d.week, d.id, value, line))

    def binding(self, d: Document) -> bool:
        """A decision binds only in a decision record or confirmed minutes; a signed contract beats chat."""
        return bool(re.search(r"\(decision record\)|Decision record|Confirmed minutes|Signed contract|\(Beschlussprotokoll\)|"
                              r"Beschlussprotokoll|Bestätigtes Protokoll|Unterzeichneter Vertrag", d.title))

    def read(self, d: Document) -> None:
        if d.kind == "tickets":
            return self.tickets(d)
        if d.kind == "plan":
            return self.plan(d)
        if d.kind == "slides":
            return self.slides(d)
        if d.kind in ("email", "chat"):
            self.message(d)
        if d.kind in ("email",) and re.match(r"(Re: )?Follow-up: ", d.title):
            self.promises(d)
        if self.binding(d):
            self.decisions(d)

    def tickets(self, d: Document) -> None:
        for line in d.lines:
            m = re.match(rf"\| {ID} \| (.+?) \| (.+?) \| (open|done|offen|erledigt) \|", line)
            if m:
                self.add(d, m[1], "state", {"offen": "open", "erledigt": "done"}.get(m[4], m[4]), line)

    def plan(self, d: Document) -> None:
        for line in d.lines:
            m = re.match(r"\| (.+?) \| (\d{4}-\d\d-\d\d) \| (\d{4}-\d\d-\d\d) \| (\d{4}-\d\d-\d\d) \| (.+?) \|", line)
            if m and m[5] not in ("unchanged", "unverändert"):
                project = self.project(m[1])
                self.add(d, project, "go_live", m[4], line)
                self.records[project, "cause"].append((d.date, d.week, d.id, english(m[5]), line))

    def slides(self, d: Document) -> None:
        project = self.project(re.search(r": (.+) \((?:decision record|Beschlussprotokoll)\)", d.title)[1])
        for line in d.lines:
            m = re.match(r"- (Hosting|Top risk|Größtes Risiko|Owner|Verantwortlich): (.+?)(?: \((?:was|bisher) .+\))?$", line)
            if m and m[2] not in ("no change", "keine Änderung"):
                attribute = {"Hosting": "cloud", "Owner": "owner", "Verantwortlich": "owner"}.get(m[1], "top_risk")
                self.add(d, project, attribute, english(m[2]), line)

    def message(self, d: Document) -> None:
        for speaker, words, line in d.body:
            if m := re.fullmatch(r"I'm now working as (.+)\.|Ich arbeite jetzt in der Rolle (.+)\.", words):
                self.add(d, speaker, "role", english(m[1] or m[2]), line)
            elif m := re.fullmatch(r"I'm based in (.+) from now on\.|Ich arbeite ab sofort von hier aus: (.+)\.", words):
                self.add(d, speaker, "location", english(m[1] or m[2]), line)
            elif m := re.fullmatch(r"(.+?) is our account lead for (.+)\.|(.+?) ist bei uns Account Lead für (.+)\.", words):
                if d.title.startswith("Introduction"):
                    self.add(d, m[2] or m[4], "account_lead", d.person(m[1] or m[3]), line)
            elif m := re.fullmatch(r"Use the (first|second) one\.|Nimm den (ersten|zweiten)\.", words):
                asked = self.by_id.get(re.search(r"^In reply to (S\d+):", "\n".join(d.lines), re.M)[1])
                if asked is None and not self.partial:
                    raise SystemExit(f"{d.name} answers a message that does not exist")
                for _, question, asked_line in asked.body if asked else ():
                    q = re.search(r"(?:your new (role|location)\?|\((Rolle|Standort)\)\?) (?:Options|Zur Wahl): (.+?) (?:or|oder) (.+?)\?", question)
                    if q:
                        attribute = {"Rolle": "role", "Standort": "location"}.get(q[2], q[1])
                        value = q[3] if (m[1] or m[2]) in ("first", "ersten") else q[4]
                        self.add(d, speaker, attribute, english(value), f"{line}  <-  {asked.name}: {asked_line}")

    def promises(self, d: Document) -> None:
        client = d.title.split("Follow-up: ")[1]
        for _, words, line in d.body:
            made = re.match(r"We will send (.+)\. I logged it as commitment (C\d+)\.|I promised (.+) today, that is commitment (C\d+)\.|"
                            r"Wir schicken (.+)\. Das ist als Zusage (C\d+) erfasst\.|Ich habe (.+) zugesagt, das ist Zusage (C\d+)\.", words)
            if made:
                what, cid = [g for g in made.groups() if g]
                what = what.removeprefix(client).replace(" heute ", " ").strip()
                self.add(d, cid, "client", client, line)
                self.add(d, cid, "promise", english(what), line)
                self.add(d, cid, "state", "open", line)
            elif m := re.match(r"Commitment (C\d+) is delivered|(C\d+) is off the list|Zusage (C\d+) ist erfüllt|(C\d+) ist von der Liste", words):
                self.add(d, next(g for g in m.groups() if g), "state", "delivered", line)
            elif m := re.search(r"drop commitment (C\d+)\. It is withdrawn|Zusage (C\d+) zu streichen", words):
                self.add(d, m[1] or m[2], "state", "withdrawn", line)
            elif m := re.fullmatch(r".+? has received (.+) from us, so that promise is kept\.|.+? hat (.+) von uns bekommen, die Zusage ist damit erfüllt\.", words):
                self.unnamed.append((d, "promise", client, english(m[1] or m[2]), line))

    def decisions(self, d: Document) -> None:
        stated = {}   # attribute -> (value, line) within a chain of corrections
        last = None
        topic = dates = None
        cause = cause_line = None
        implied = None
        if m := re.search(r"(?:Confirmed minutes|Bestätigtes Protokoll): (.+?) (?:weekly sync|Weekly)$", d.title):
            implied = self.project(m[1])
        for speaker, words, line in d.body:
            def fact(name, attribute, value, note=""):
                project = self.project(name)
                self.add(d, project, attribute, value, note + line)
                if attribute == "go_live":
                    if cause:
                        self.add(d, project, "cause", cause, cause_line)

            for label, pattern in REASONS:
                if re.search(pattern, words):
                    cause, cause_line = label, line
            if m := re.fullmatch(r"The (language|hosting) for (.+) is (.+)\.", words):
                last = ("tech_stack" if m[1] == "language" else "cloud", m[2])
                stated[last] = (m[3], line)
                history = [m[3]]
            elif (m := re.fullmatch(r"Sorry, (.+), not (.+)\.", words)) and last:
                assert stated[last][0] == m[2]
                history.append(m[1])
                stated[last] = (m[1], line)
            elif (m := re.fullmatch(r"Reversing that correction: keep (.+)\.", words)) and last:
                assert history[0] == m[1]
                stated[last] = (m[1], line)
            elif m := re.fullmatch(r"The (.+) project is for (.+)\.", words):
                fact(m[1], "client", m[2])
            elif m := re.fullmatch(r"For (.+) we build in (.+)\.", words):
                fact(m[1], "tech_stack", m[2])
            elif m := re.fullmatch(r"The support window for (.+) is (.+)\.|Das Supportfenster für (.+): (.+)\.", words):
                fact(m[1] or m[3], "support_window", english(m[2] or m[4]))
            elif m := re.fullmatch(r"For the project we kicked off at (\S+) on (\S+), the support window is (.+)\.", words):
                fact(self.kicked_off(m[2], m[1]), "support_window", m[3])
            elif m := re.fullmatch(r"Für das Projekt, das wir am (\S+) um (\S+) gestartet haben, gilt dieses Supportfenster: (.+)\.", words):
                fact(self.kicked_off(m[1], m[2]), "support_window", english(m[3]))
            elif m := re.fullmatch(r"(.+) is the owner of the (.+) project\.|(.+) owns the (.+) project from now on\.|(.+) takes over (.+) as of today\.|"
                                   r"(.+) verantwortet das Projekt (.+?)(?: ab sofort)?\.|(.+) übernimmt (.+) ab heute\.", words):
                person, name = [g for g in m.groups() if g]
                fact(name, "owner", d.person(person))
            elif m := re.fullmatch(r"As of today, (.+) is in the hands of (.+)\.|Ab heute liegt (.+) bei (.+)\.", words):
                fact(m[1] or m[3], "owner", d.person(m[2] or m[4]))
            elif m := re.fullmatch(r"(.+) will run on (.+)\.|We are moving (.+) to (.+)\.|(.+) goes to (.+), that is agreed\.|New home for (.+): (.+)\.|"
                                   r"(.+) wird auf (.+) laufen\.|Wir ziehen (.+) auf (.+) um\.|(.+) geht auf (.+), das ist vereinbart\.|Neue Heimat für (.+): (.+)\.", words):
                name, value = [g for g in m.groups() if g]
                fact(name, "cloud", english(value))
            elif m := re.fullmatch(r"(?:Go-live for (.+) is (?:now|planned for)|We take (.+) live on|The new date for taking (.+) live is|Der Go-live von (.+) ist (?:jetzt|für)|"
                                   r"Der neue Termin für die Inbetriebnahme von (.+) ist) (\d{4}-\d\d-\d\d|\d+\.? \S+ \d{4})(?: geplant)?\.|"
                                   r"Wir nehmen (.+) am (\d{4}-\d\d-\d\d|\d+\.? \S+ \d{4}) in Betrieb\.", words):
                name, date = [g for g in m.groups() if g]
                fact(name, "go_live", iso(date))
            elif m := re.fullmatch(r"We need to (?:settle|revisit) when (.+) goes live\.|Wir müssen (?:neu )?festlegen, wann (.+) live geht\.", words):
                topic, topic_line = m[1] or m[2], line
            elif m := re.fullmatch(r"(?:The two available dates are|Zur Auswahl stehen) (\S+) (?:and|und) (\S+)\.", words):
                dates, dates_line = m.groups(), line
            elif m := re.fullmatch(r"Let's go with the (earlier|later) one\.|Dann nehmen wir den (früheren|späteren) Termin\.", words):
                fact(topic, "go_live", dates[(m[1] or m[2]) in ("later", "späteren")], f"{topic_line} | {dates_line} | ")
                topic = dates = None
            elif m := re.fullmatch(r"The (.+) project is active\.|Das Projekt (.+) ist aktiv\.", words):
                fact(m[1] or m[2], "status", "active")
            elif m := re.fullmatch(r"The (.+) project is closed as of today\.|Das Projekt (.+) ist ab heute abgeschlossen\.", words):
                fact(m[1] or m[2], "status", "done")
            elif m := re.fullmatch(r"The biggest risk on (.+) right now is (.+)\.|What worries us most on (.+) at the moment: (.+)\.|Top of the risk list for (.+): (.+)\.|"
                                   r"Das größte Risiko bei (.+) ist derzeit: (.+)\.|Am meisten Sorge macht uns bei (.+) im Moment: (.+)\.|Ganz oben auf der Risikoliste von (.+): (.+)\.", words):
                name, value = [g for g in m.groups() if g]
                fact(name, "top_risk", english(value))
            elif m := re.fullmatch(r"On (.+), CR means (.+)\.", words):
                fact(m[1], "cr_role", m[2])
                role_of = m[1]
            elif m := re.fullmatch(r"(.+) is our CR on the client side\.", words):
                fact(role_of, "cr_contact", d.person(m[1]))
            elif m := re.fullmatch(rf"The {REVIEW} is on {DAY}\.|We settled on {DAY} for the {REVIEW}\.|Put the {REVIEW} on the calendar for {DAY}\. That's final\.|"
                                   rf"{DAY} works for everyone\. That's our agreed day for the {REVIEW}\.", words):
                a, b = [g for g in m.groups() if g]
                day, review = (a, b) if re.fullmatch(DAY, a) else (b, a)
                self.add(d, review, "review_day", day, line)
            elif m := re.fullmatch(r"(?:Action item|Aufgabe) (A\d+): (.+?) (?:to|soll) (.+)\.", words):
                self.add(d, m[1], "item", f"{m[2]} to {english(m[3])}", line)
            elif m := re.fullmatch(r"\((A\d+) (?:belongs to|gehört zu) (.+)\.\)", words):
                self.add(d, m[1], "project", self.project(m[2]), line)
            elif m := re.fullmatch(r"(?:Action item|Aufgabe) (A\d+) (?:is open|ist offen)\.", words):
                self.add(d, m[1], "state", "open", line)
            elif m := re.fullmatch(r"Action item (A\d+) is done\.|(A\d+) is finished, you can close it\.|Aufgabe (A\d+) ist erledigt\.|(A\d+) ist fertig, die kann zu\.", words):
                self.add(d, next(g for g in m.groups() if g), "state", "done", line)
            elif m := re.fullmatch(r"The action for (.+) to (.+) is complete\.|Die Aufgabe für (.+?), (.+), ist erledigt\.", words):
                self.unnamed.append((d, "item", implied, f"{m[1] or m[3]} to {english(m[2] or m[4])}", line))
        for (attribute, name), (value, line) in stated.items():
            self.add(d, self.project(name), attribute, value, line)

    def close_unnamed(self) -> None:
        """A closure without an id closes the one matching record that is open and has arrived by then."""
        for d, attribute, group, text, line in sorted(self.unnamed, key=lambda x: (x[0].date, x[0].id)):
            owner = {"item": "project", "promise": "client"}[attribute]
            matches = []
            for (subject, a), found in list(self.records.items()):
                if a != attribute or found[0][3] != text or self.records[subject, owner][0][3] != group:
                    continue
                states = [r for r in self.known(subject, "state", d.week) if r[0] <= d.date]
                before = [r for r in states if r[0] < d.date or r[3] == "open"]
                if before and before[-1][3] == "open":  # another document may report the same closure on the same day
                    matches.append((states[-1][3] != "open", subject))
            still_open = [s for reported, s in matches if not reported]
            matches = still_open or [s for _, s in matches]
            if len(matches) != 1:
                if self.partial or (self.early and not matches):
                    continue
                raise SystemExit(f"{d.name}: {line!r} matches {matches or 'nothing'}")
            self.add(d, matches[0], "state", {"item": "done", "promise": "delivered"}[attribute], line)

    def known(self, subject: str, attribute: str, week: int):
        """In the order of events. On one day an item is opened before it is closed, whatever the order of the ids."""
        return sorted((r for r in self.records.get((subject, attribute), ()) if r[1] <= week), key=lambda r: (r[0], r[3] != "open", r[2]))


def changes(records):
    """The records that change the value; a later source that repeats it changes nothing."""
    return [r for i, r in enumerate(records) if not i or r[3] != records[i - 1][3]]


QUESTIONS = [
    (r"Which client is the (.+) project for\?", "client"), (r"Which client was commitment (.+) made to\?", "client"), (r"Who owns the (.+) project\?", "owner"),
    (r"What does CR mean on the (.+) project\?", "cr_role"), (r"Who is the CR on the (.+) project\?", "cr_contact"),
    (r"Which programming language is the (.+) project built in\?", "tech_stack"),
    (r"What is the support window for the (.+) project\?", "support_window"), (r"What day was agreed for the (.+)\?", "review_day"),
    (r"What is the latest agreed hosting of the (.+) project\?", "cloud"), (r"What is the go-live date of the (.+) project\?", "go_live"),
    (r"Is the (.+) project still active or closed\?", "status"), (r"What is the biggest risk on the (.+) project\?", "top_risk"),
    (r"Who is our account lead for (.+)\?", "account_lead"), (r"What is (.+)'s role\?", "role"), (r"Where is (.+) based\?", "location"),
]
COMPARED = {"go-live date": "go_live", "hosting": "cloud", "owner": "owner", "status": "status", "top risk": "top_risk"}


class Solver:
    def __init__(self, base: Base):
        self.base = base

    def subject(self, name: str, used: list) -> str:
        """Resolve a codename in a question through the charter that defines it."""
        for code, project in self.base.codes.items():
            if re.search(rf"\b{code}\b", name) and project not in name:
                used.append((self.base.code_doc[project][0].id, self.base.code_doc[project][1]))
                return name.replace(code, project)
        return name

    def lookup(self, text: str, week: int, used: list, until: str = "9999"):
        for pattern, attribute in QUESTIONS:
            if m := re.fullmatch(pattern, text):
                records = [r for r in self.base.known(self.subject(m[1], used), attribute, week) if r[0] <= until]
                return records
        raise ValueError(text)

    def solve(self, q: dict):
        """(answer, evidence) from the question's text, its type and its checkpoint."""
        text = q["text"].partition(" Answer with one of: ")[0]
        week, used = q["checkpoint"], []
        base = self.base

        def cite(*records):
            used.extend((r[2], r[4]) for r in records)

        kind = q["type"]
        if kind == "provenance":
            inner, value = re.fullmatch(r'Which source document first established that the answer to "(.+)" is (.+)\? A document that only proposes it or lists options does not count\. Give its id or file\.', text).groups()
            first = next(r for r in self.lookup(inner, week, used) if r[3] == value)
            cite(first)
            return first[2], used
        if kind == "temporal":
            inner, date = re.fullmatch(r"(.+) as of (\d{4}-\d\d-\d\d)\?", text).groups()
            last = self.lookup(inner + "?", week, used, date)[-1]
            cite(last)
            return last[3], used
        if kind == "aggregation":
            if m := re.fullmatch(r"How many of the numbered commitments \(C001 and up\) to (.+) are still open\?", text):
                return str(len(self.solve_set(f"Which commitments to {m[1]} are still open? Give all ids.", week, used, cite)[0])), used
            if m := re.fullmatch(r"How many times has the go-live date of the (.+) project been changed so far\?", text):
                moves = base.known(self.subject(m[1], used), "go_live", week)
                cite(*moves)
                return str(sum(a[3] != b[3] for a, b in zip(moves, moves[1:]))), used
            project = self.subject(re.fullmatch(r"How many of the numbered action items \(A001 and up\) are open on the (.+) project\?", text)[1], used)
            count = 0
            for (subject, attribute), records in list(base.records.items()):
                if attribute == "project" and records[0][3] == project and (states := base.known(subject, "state", week)):
                    count += states[-1][3] == "open"
                    cite(*states)
            return str(count), used
        if kind == "multi_hop":
            if m := re.fullmatch(r"Which client is the project owned by (.+) for\?", text):
                owned = [(p, r[-1]) for p in base.projects if (r := base.known(p, "owner", week)) and r[-1][3] == m[1]]
                (project, record), = owned
                client = base.known(project, "client", week)[-1]
                cite(record, client)
                return client[3], used
            if m := re.fullmatch(r"Who owned the (.+) project when its go-live date was last changed\?", text):
                project = self.subject(m[1], used)
                moves = changes(base.known(project, "go_live", week))
                held = [r for r in base.known(project, "owner", week) if r[0] <= moves[-1][0]]
                cite(*moves, *held)
                return held[-1][3], used
            if m := re.fullmatch(r"What was the biggest risk on the (.+) project when (.+) took it over\?", text):
                project = self.subject(m[1], used)
                took, = [r for r in changes(base.known(project, "owner", week)) if r[3] == m[2]]
                risks = [r for r in base.known(project, "top_risk", week) if r[0] <= took[0]]
                cite(took, *risks)
                return risks[-1][3], used
            if m := re.fullmatch(r"(?:What is the job (role) of the person who|(Where) is the person based who) owns the (.+) project now\?", text):
                owner = base.known(self.subject(m[3], used), "owner", week)
                now = base.known(owner[-1][3], "role" if m[1] else "location", week)
                cite(*owner, *now)
                return now[-1][3], used
            project = self.subject(re.fullmatch(r"Who is the account lead of the client behind the (.+) project\?", text)[1], used)
            client = base.known(project, "client", week)[-1]
            lead = base.known(client[3], "account_lead", week)[-1]
            cite(client, lead)
            return lead[3], used
        if kind == "set":
            return self.solve_set(text, week, used, cite)
        if kind == "cause":
            m = re.match(r"Why did the go-live of the (.+) project (slip most recently|move to (\S+))\?", text)
            project = self.subject(m[1], used)
            moves = changes(base.known(project, "go_live", week))
            if m[3]:
                move, = [r for r in moves if r[3] == m[3]]
            else:
                move = [b for a, b in zip(moves, moves[1:]) if b[3] > a[3]][-1]
                cite(*moves)
            cause, = [r for r in base.known(project, "cause", week) if r[2] == move[2]]
            cite(move, cause)
            return cause[3], used
        records = self.lookup(text.removesuffix(" (current value)"), week, used)
        if not records:
            return None, used
        cite(records[-1])
        return records[-1][3], used

    def solve_set(self, text, week, used, cite):
        base = self.base
        if m := re.fullmatch(r"Which (open action items|commitments) (?:are assigned )?to (.+?)(?: are still open)?\? Give all ids\.", text):
            attribute = "item" if "action" in m[1] else "client"
            gold = set()
            for (subject, a), records in list(base.records.items()):
                if a != attribute or records[0][3].partition(" to ")[0] != m[2]:
                    continue
                if states := base.known(subject, "state", week):
                    cite(records[0], *states)
                    if states[-1][3] == "open":
                        gold.add(subject)
            return gold, used
        if m := re.fullmatch(r"Which projects does (.+) own now\? Name all of them\.", text):
            owned = {p: r[-1] for p in base.projects if (r := base.known(p, "owner", week)) and r[-1][3] == m[1]}
            cite(*owned.values())
            return set(owned), used
        if m := re.fullmatch(r"Which projects have (.+) as their latest agreed hosting\? Name all of them\.", text):
            hosts = {p: base.known(p, "cloud", week) for p in base.projects}
            cite(*(r for records in hosts.values() for r in records))
            return {p for p, records in hosts.items() if records[-1][3] == m[1]}, used
        if m := re.fullmatch(r"For which projects was an existing go-live date moved to another day in (\w+) (\d{4})\? Name all of them\.", text):
            month = f"{m[2]}-{MONTHS[m[1]]:02d}"
            moves = {p: base.known(p, "go_live", week) for p in base.projects}
            cite(*(r for records in moves.values() for r in records))
            return {p for p, rs in moves.items() if any(b[0][:7] == month and b[3] != a[3] for a, b in zip(rs, rs[1:]))}, used
        m = re.fullmatch(r"Compare the (.+) project on (\S+) with today\. Which of these are different now: (.+)\? Name only those that are different\.", text)
        project = self.subject(m[1], used)
        gold = set()
        for label in m[3].split(", "):
            records = base.known(project, COMPARED[label], week)
            before, now = [r for r in records if r[0] <= m[2]][-1], records[-1]
            cite(before, now)
            if before[3] != now[3]:
                gold.add(label)
        return gold, used


def attempt(solver: Solver, asked: dict):
    try:
        return solver.solve(asked)
    except (ValueError, IndexError, KeyError, StopIteration, TypeError) as e:
        return f"unsolved: {type(e).__name__} {e}", []


def matches(answer, q: dict) -> bool:
    if q["abstain"]:
        return answer is None
    offered = q["text"].partition(" Answer with one of: ")[2].rstrip(".")
    if offered and not q["abstain"] and answer not in offered.split("; "):
        return False
    return answer == (set(q["gold_set"]) if q.get("gold_set") is not None else q["gold"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("corpus", type=Path)
    ap.add_argument("--questions", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    docs = [Document(p) for p in sorted((args.corpus / "sources").rglob("*.md"))]
    by_id = {d.id: d for d in docs}
    Base(docs)  # the whole corpus must explain itself
    # Like an agent, the solver sees what has arrived by the question's week and nothing later.
    solvers = {}
    rows, wrong, thin, asked_of = [], 0, [], 0
    for line in (args.questions or args.corpus / "questions.jsonl").read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        asked = {k: q[k] for k in ("type", "checkpoint", "text")}  # what an agent is told; the gold stays out of reach
        if q["checkpoint"] not in solvers:
            solvers[q["checkpoint"]] = Solver(Base([d for d in docs if d.week <= q["checkpoint"]], early=True))
        answer, evidence = attempt(solvers[q["checkpoint"]], asked)
        proved = matches(answer, q)
        wrong += not proved
        # The sources that the question lists as evidence must suffice on their own. That is what the oracle
        # condition hands to a model. It leaves out two types: an abstention has no evidence for an answer, and
        # for a provenance question the listed source is the answer.
        enough = None
        if not q["abstain"] and q["type"] != "provenance":
            asked_of += 1
            enough = matches(attempt(Solver(Base([by_id[s] for s in sorted(set(q["gold_sources"]))], partial=True)), asked)[0], q)
            if not enough:
                thin.append(q["id"])
        rows.append({"qid": q["id"], **asked, "derived": sorted(answer) if isinstance(answer, set) else answer, "gold": q["gold"],
                     "proved": proved, "evidence_suffices": enough,
                     "evidence": [{"source": sid, "file": f"week-{by_id[sid].week:02d}/{by_id[sid].name}", "line": text}
                                  for sid, text in dict.fromkeys(evidence)]})
        if not proved:
            print(f"UNPROVEN {q['id']} [{q['type']}, week {q['checkpoint']}] {q['text']}\n  derived {rows[-1]['derived']!r}, gold {q['gold']!r}")
    if args.out:
        args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows) - wrong} of {len(rows)} golds proved from {len(docs)} documents; "
          f"{asked_of - len(thin)} of {asked_of} also from their listed evidence alone" + (f"; not {', '.join(thin[:12])}" if thin else ""))
    sys.exit(1 if wrong or thin else 0)


if __name__ == "__main__":
    main()
