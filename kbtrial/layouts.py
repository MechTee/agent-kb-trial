"""The same facts in different layouts, written from the ledger instead of by an agent.

This is the part of the study that isolates structure. Every layout holds exactly the same statements: each fact that has
arrived, with its date and the id of its source. Only the form differs. No agent curates, so nothing is lost, misread or
out of date, and a difference between two layouts can only come from how the reader finds and combines what is there.

  pages     one page per project, client and person: current values first, earlier values below, tables across projects
  notes     one file per project, client and person: dated lines in the order of events, nothing marked as current
  journal   one file per week: dated lines about everybody and everything
  table     one CSV file: a row per fact with the period in which it held
  facts     the same rows in a database with a command line for searching (the tool of arm T1)
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from .world import START

LABELS = {"codename": "Codename", "client": "Client", "owner": "Owner", "status": "Status", "go_live": "Go-live date", "cloud": "Hosting",
          "tech_stack": "Programming language", "support_window": "Support window", "top_risk": "Biggest risk", "cr_role": "CR means",
          "cr_contact": "CR (person)", "review_day": "Agreed day", "account_lead": "Account lead", "contact": "Contact", "role": "Role",
          "location": "Location"}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _table(head: List[str], rows: List[List[str]]) -> str:
    if not rows:
        return "None.\n"
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *rows]) + "\n"


class Known:
    """What has arrived by `week`, as statements about a project, client or person."""

    def __init__(self, corpus: Path, week: int):
        self.facts: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        for line in (corpus / "ledger.jsonl").read_text(encoding="utf-8").splitlines():
            f = json.loads(line)
            if f["week"] <= week:
                self.facts[f["subject"], f["attribute"]].append(f)
        for history in self.facts.values():
            history.sort(key=lambda f: (f["date"], f["id"]))
        self.codes = {s.split(":", 1)[1]: h[-1]["value"] for (s, a), h in self.facts.items() if a == "codename"}
        reasons = {(f["subject"], f["source"]): f["value"] for (s, a), h in self.facts.items() if a == "go_live_cause" for f in h}
        # (page, what, value, date, source, until): `what` names the property, `until` is empty while the value holds
        self.rows: List[tuple] = []
        for (subject, attribute), history in self.facts.items():
            kind, name = subject.split(":", 1)
            if attribute in ("go_live_cause", "item", "project", "promise") or (kind == "commitment" and attribute == "client"):
                continue
            page, what = (kind, name), LABELS.get(attribute, attribute)
            if kind == "review":
                page, what = self._owner_of_review(name), f"Agreed day of the {name}"
            elif kind == "action":
                item, project = self.facts.get((subject, "item")), self.facts.get((subject, "project"))
                if not item or not project:
                    continue
                who, _, task = item[0]["value"].partition(" to ")
                page, what = ("project", project[0]["value"]), f"Action item {name} for {who} ({task})"
            elif kind == "commitment":
                promise, client = self.facts.get((subject, "promise")), self.facts.get((subject, "client"))
                if not client:
                    continue
                page, what = ("client", client[0]["value"]), f"Commitment {name}" + (f" ({promise[0]['value']})" if promise else "")
            for f, after in zip(history, [*history[1:], None]):
                value = f["value"]
                if attribute == "go_live" and (subject, f["source"]) in reasons:
                    value += f" (moved because: {reasons[subject, f['source']]})"
                self.rows.append((page, what, value, f["date"], f["source"], after["date"] if after else ""))
        self.rows.sort(key=lambda r: (r[3], r[0], r[1]))

    def _owner_of_review(self, name: str) -> tuple:
        """A review page goes with the project it is about; "security review for X" names it."""
        for project in self.codes:
            if name.endswith(f" for {project}") or project in name:
                return "project", project
        return "project", name

    def title(self, page: tuple) -> str:
        return f"{page[1]} ({self.codes[page[1]]})" if page[1] in self.codes else page[1]

    def pages(self) -> Dict[tuple, List[tuple]]:
        out: Dict[tuple, List[tuple]] = defaultdict(list)
        for r in self.rows:
            out[r[0]].append(r)
        return dict(sorted(out.items()))


def _pages(known: Known) -> Dict[str, str]:
    pages, files = known.pages(), {}
    now = {(page, what): (value, date, source) for page, what, value, date, source, until in known.rows if not until}
    owners = [(r[2], r[0][1], r[3], r[5], r[4]) for r in known.rows if r[1] == "Owner"]
    items = [(m[2], m[1], m[3], page, *now[page, what]) for page, what in now if (m := re.fullmatch(r"Action item (A\d+) for (.+?) \((.+)\)", what))]
    everybody = sorted({p[1] for p in pages if p[0] == "person"} | {o[0] for o in owners} | {i[0] for i in items})
    for page in {**pages, **{("person", who): [] for who in everybody}}:
        rows = pages.get(page, [])
        listed = lambda r: r[1].startswith(("Action item", "Commitment"))
        text = f"# {known.title(page)}\n\n## Now\n\n" + _table(["What", "Value", "Since", "Source"], [[r[1], r[2], r[3], r[4]] for r in rows if not r[5] and not listed(r)])
        text += "\n## Earlier values\n\n" + _table(["What", "Value", "From", "Until", "Source"], [[r[1], r[2], r[3], r[5], r[4]] for r in rows if r[5]])
        if page[0] == "project":
            text += "\n## Action items\n\n" + _table(["Id", "Assignee", "Task", "State", "Since", "Source"],
                                                       [[i, who, task, *state] for who, i, task, p, *state in sorted(items, key=lambda x: x[1]) if p == page])
        if page[0] == "client":
            theirs = [known.title(p) for (p, what), (value, *_) in now.items() if what == "Client" and value == page[1]]
            text += "\n## Projects\n\n" + "".join(f"- {p}\n" for p in sorted(theirs)) + "\n## Commitments\n\n" + _table(
                ["Commitment", "State", "Since", "Source"], [[r[1].removeprefix("Commitment "), r[2], r[3], r[4]] for r in rows if not r[5] and listed(r)])
        if page[0] == "person":
            text += "\n## Projects owned\n\n" + _table(["Project", "From", "Until", "Source"], [
                [known.title(("project", p)), since, until or "now", source] for who, p, since, until, source in owners if who == page[1]])
            text += "\n## Action items\n\n" + _table(["Id", "Project", "Task", "State", "Since", "Source"], [
                [i, known.title(p), task, *state] for who, i, task, p, *state in sorted(items, key=lambda x: x[1]) if who == page[1]])
        files[f"{page[0]}s/{_slug(page[1])}.md"] = text
    columns = ["Client", "Owner", "Status", "Go-live date", "Hosting", "Biggest risk"]
    overview = [[f"[{known.title(p)}]({p[0]}s/{_slug(p[1])}.md)", *(now.get((p, c), ("not recorded",))[0] for c in columns)] for p in pages if p[0] == "project"]
    lists = "".join(f"\n## {kind.capitalize()}s\n\n" + "".join(f"- [{text.splitlines()[0][2:]}]({n})\n" for n, text in sorted(files.items()) if n.startswith(kind))
                    for kind in ("client", "person"))
    files["index.md"] = "# Index\n\n## Projects now\n\n" + _table(["Project", *columns], overview) + lists
    return files


def _notes(known: Known) -> Dict[str, str]:
    return {f"{page[0]}s/{_slug(page[1])}.md": f"# {known.title(page)}\n\n" + "".join(f"- {r[3]} {r[1]}: {r[2]} [{r[4]}]\n" for r in rows)
            for page, rows in known.pages().items()}


def _journal(known: Known) -> Dict[str, str]:
    weeks: Dict[int, List[str]] = defaultdict(list)
    for page, what, value, date, source, _ in known.rows:
        weeks[(dt.date.fromisoformat(date) - START).days // 7 + 1].append(f"- {date} {known.title(page)}: {what}: {value} [{source}]\n")
    return {f"journal/week-{w:02d}.md": f"# Week {w}\n\n" + "".join(lines) for w, lines in weeks.items()}


def _csv(known: Known) -> Dict[str, str]:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["about", "what", "value", "valid_from", "valid_until", "source"])
    for page, what, value, date, source, until in sorted(known.rows, key=lambda r: (r[0], r[1], r[3])):
        writer.writerow([known.title(page), what, value, date, until, source])
    return {"facts.csv": out.getvalue()}


def _facts(known: Known, store: Path) -> None:
    (store / "facts.db").unlink(missing_ok=True)
    subprocess.run([sys.executable, "_tools/facts.py", "init"], cwd=store, check=True)
    db = sqlite3.connect(store / "facts.db")
    db.executemany("INSERT INTO facts (source, relation, target, fact, valid_at, invalid_at, episode) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   [(page[1], re.sub(r"\W+", "_", what.split(" (")[0]).upper().strip("_"), value, f"{known.title(page)}: {what}: {value}", date, until or None, source)
                    for page, what, value, date, source, until in known.rows])
    db.commit()
    db.close()


def write(layout: str, store: Path, corpus: Path, week: int) -> None:
    """Replace the curated part of `store` by everything known after `week`."""
    known = Known(corpus, week)
    if layout == "facts":
        return _facts(known, store)
    for folder in ("projects", "clients", "persons", "journal"):
        shutil.rmtree(store / folder, ignore_errors=True)
    for name, text in {"pages": _pages, "notes": _notes, "journal": _journal, "table": _csv}[layout](known).items():
        path = store / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
