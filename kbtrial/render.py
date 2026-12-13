"""Render ledger facts into source documents.

Two renderers:
- template: deterministic, offline, used for phase 0 and tests. Readable but
  stiff; good enough to exercise the pipeline, not for the real trial.
- llm: calls an external command (KBT_RENDER_CMD) with prompts/render.md plus
  the template draft, so a model from a different family than the agents under
  test rewrites it into realistic prose. The renderer then checks that every
  fact value still appears in the output and falls back to the template if not.
"""

from __future__ import annotations

import datetime as dt
import os
import random
from collections import defaultdict
import shlex
import subprocess
from pathlib import Path
from typing import Dict, List

from .world import Fact, Source, World

FILLER = [
    "Quick round of updates before we start.",
    "Can everyone hear me? Okay, good.",
    "Let's keep this short, I have another call at the top of the hour.",
    "I'll share my screen in a second.",
    "Nothing new from my side this week.",
    "We should probably revisit the onboarding docs at some point.",
    "Coffee machine on the third floor is broken again, by the way.",
    "Let's take the rest offline.",
]


def _say(f: Fact, world: World, mention: str = "") -> str:
    kind, _, name = f.subject.partition(":")
    a, v = f.attribute, mention or f.value
    if kind == "project":
        if a == "client":
            return f"The {name} project is for {v}."
        if a == "codename":
            return f"The codename for {name} is {v}."
        if a == "cr_role":
            return f"On {name}, CR means {v}."
        if a == "cr_contact":
            return f"{v} is our CR on the client side."
        if a == "owner":
            return f"{v} owns the {name} project from now on." if f.supersedes else f"{v} is the owner of the {name} project."
        if a == "tech_stack":
            return f"For {name} we build in {v}."
        if a == "support_window":
            return f"The support window for {name} is {v}."
        if a == "cloud":
            return f"{name} will run on {v}." if not f.supersedes else f"We are moving {name} to {v}."
        if a == "go_live":
            return f"Go-live for {name} is now {v}." if f.supersedes else f"Go-live for {name} is planned for {v}."
        if a == "status":
            return f"The {name} project is closed as of today." if v == "done" else f"The {name} project is active."
        if a == "top_risk":
            return f"The biggest risk on {name} right now is {v}."
    if kind == "review":
        return random.Random(f"{world.seed}:{f.subject}").choice([
            f"The {name} is on {v}.",
            f"{v} works for everyone. That's our agreed day for the {name}.",
            f"We settled on {v} for the {name}.",
            f"Put the {name} on the calendar for {v}. That's final.",
        ])
    if kind == "action":
        if a == "item":
            return f"Action item {name}: {v}."
        if a == "project":
            return f"({name} belongs to {v}.)"
        if a == "state":
            return f"Action item {name} is done." if v == "done" else f"Action item {name} is open."
    if kind == "client":
        if a == "contact":
            return f"{v} is the contact on the {name} side."
        if a == "account_lead":
            return f"{v} is our account lead for {name}."
    if kind == "person":
        if a == "role":
            return f"{name} is now working as {v}."
        if a == "location":
            return f"{name} is based in {v} from now on."
    return f"{f.subject} {a}: {v}."


PAST = {"send the estimate": "has sent the estimate", "update the test plan": "has updated the test plan",
        "book the workshop": "has booked the workshop", "review the contract": "has reviewed the contract",
        "fix the build": "has fixed the build", "draft the cutover plan": "has drafted the cutover plan",
        "clarify the data model": "has clarified the data model"}
FILLER_DOC = ["Reminder: the {a} team room is booked on Thursday afternoon.",
              "Thanks to everyone on {a} and {b} for the cake on Friday.",
              "The VPN maintenance window may affect {a} test environments overnight.",
              "Lunch and learn next week: lessons learned from {b}.",
              "Please update your timesheets, including hours booked on {a}.",
              "The {b} folks asked for a bigger meeting room; facilities is on it."]


class _Hard:
    """Surface variation for difficulty=hard: codenames, first names, paraphrases, relative dates, closures
    without ids, rumours. The facts stay the same; only how they are written changes."""

    def __init__(self, world: World, facts: Dict[str, Fact], rnd: random.Random):
        self.w, self.facts, self.r = world, facts, rnd
        self.code = {f.subject.split(":", 1)[1]: f.value for f in world.facts if f.attribute == "codename"}
        self.charter_week = {f.subject.split(":", 1)[1]: f.week for f in world.facts if f.attribute == "codename"}
        items = defaultdict(list)  # (project, item text) -> action ids; closures without id need it unique
        proj = {f.subject: f.value for f in world.facts if f.subject.startswith("action:") and f.attribute == "project"}
        for f in world.facts:
            if f.subject.startswith("action:") and f.attribute == "item":
                items[(proj.get(f.subject), f.value)].append(f.subject)
        self.unique_item = {a[0]: (pr, txt) for (pr, txt), a in items.items() if len(a) == 1}
        self.item_text = {f.subject: f.value for f in world.facts if f.attribute == "item"}

    def proj(self, name: str, src: Source) -> str:
        """Codename after the charter (mostly), real name otherwise."""
        if name in self.code and src.week > self.charter_week[name] and self.r.random() < 0.75:
            return self.code[name]
        return name

    def person(self, full: str, src: Source) -> str:
        return full.split()[0] if src.week > 1 and self.r.random() < 0.6 else full

    def say(self, f: Fact, src: Source) -> str:
        kind, _, name = f.subject.partition(":")
        a, v, r = f.attribute, f.value, self.r
        if kind == "project":
            n = self.proj(name, src)
            if a == "codename":
                return f"Internally we will call {name} \"{v}\" (codename {v})."
            if a == "owner":
                pv = self.person(v, src)
                return r.choice([f"{pv} takes over {n}.", f"From today {pv} owns {n}.", f"{n} is now led by {pv}."]) \
                    if f.supersedes else f"{v} is the owner of the {name} project."
            if a == "go_live" and f.supersedes:
                old = dt.date.fromisoformat(self.facts[f.supersedes].value)
                new = dt.date.fromisoformat(v)
                days = (new - old).days
                if days % 7 == 0 and days != 0 and r.random() < 0.5:
                    w = abs(days) // 7
                    return (f"Go-live for {n} moves {w} week{'s' if w > 1 else ''} "
                            f"{'later' if days > 0 else 'earlier'} than the {old.isoformat()} we had.")
                return r.choice([f"New go-live for {n}: {v}.", f"We now target {v} for {n} go-live.",
                                 f"{n} goes live on {v} instead."])
            if a == "cloud" and f.supersedes:
                return r.choice([f"{n} is moving to {v}.", f"Decision: {n} will be hosted on {v} going forward."])
            if a == "top_risk":
                return r.choice([f"Biggest worry on {n} at the moment: {v}.", f"For {n}, {v} is the top risk now.",
                                 f"The main risk for {n} is {v}."])
            if a == "status" and v == "done":
                return f"{n} is formally closed as of today."
        if kind == "action":
            if a == "item":
                owner, _, task = v.partition(" to ")
                return r.choice([f"Action item {name}: {v}.", f"New action {name} for {owner}: {task}."])
            if a == "project":
                return f"({name} belongs to {self.proj(v, src)}.)"
            if a == "state" and v == "done" and f.subject in self.unique_item and r.random() < 0.5:
                owner, _, task = self.item_text[f.subject].partition(" to ")
                return f"{owner} {PAST.get(task, 'has finished: ' + task)}."
        if kind == "person":
            pn = self.person(name, src)
            if a == "role":
                return r.choice([f"{pn} is now working as {v}.", f"{pn} switched roles and is our new {v}.",
                                 f"Congrats to {pn}, who starts as {v}."])
            if a == "location":
                return r.choice([f"{pn} is based in {v} from now on.", f"{pn} relocated to {v}.",
                                 f"{pn} now works from {v}."])
        return _say(f, self.w)

    def rumour(self, n: Dict[str, str], src: Source) -> str:
        kind, _, name = n["subject"].partition(":")
        a, v = n["attribute"], n["value"]
        if kind == "project":
            p = self.proj(name, src)
            if a == "go_live":
                return f"Rumour: {p} go-live might slip to {v}, but nothing is decided."
            if a == "owner":
                return f"I heard {self.person(v, src)} could take over {p} at some point; not confirmed."
            if a == "cloud":
                return f"Someone floated moving {p} to {v}. Just an idea for now."
        if kind == "person":
            return f"Not official yet, but {name.split()[0]} may become {v}."
        return ""


def _scene(src: Source, world: World, facts: Dict[str, Fact]) -> str:
    lines = [f"# {src.title}", "", f"Date: {src.date}  "]
    if src.kind in ("meeting", "discussion"):
        lines.extend([f"Attendees: {', '.join(src.people)}", "", "## Transcript"])
    elif src.kind == "contract":
        lines.extend([f"Signed by: {', '.join(src.people)}", "", "## Service terms"])
    elif src.kind in ("email", "chat", "forwarded_email"):
        lines.extend([f"From: {src.people[0]}  ", f"To: {', '.join(src.people[1:])}"])
    else:
        lines.extend([f"Authors: {', '.join(src.people)}", "", "## Discussion and agreements"])
    lines.append("")
    turns = world.scenes[src.id]
    for i, t in enumerate(turns):
        if t.kind == "authority_rule":
            text = ("A decision binds only in a decision record or confirmed minutes. "
                    "A signed contract beats chat. A later correction replaces the earlier statement. "
                    "If we reverse a correction, the original value stands.")
        elif t.kind == "distribution":
            text = f"Staff distribution list: {t.referents['staff']}."
        elif t.kind == "kickoff":
            text = f"These are the decisions from our {t.referents['time']} kickoff."
        elif t.kind == "terms":
            text = (f"For the project we kicked off at {t.referents['time']} on {t.referents['date']}, "
                    f"the support window is {facts[t.fact_ids[0]].value}.")
        elif t.kind in ("request", "reply"):
            request = t if t.kind == "request" else world.scenes[t.referents["source"]][0]
            question = f"Which entry should I use for your new {request.referents['attribute']}?"
            if t.kind == "request":
                text = f"{question} Options: {t.options[0]} or {t.options[1]}?"
            else:
                choice = ("first", "second")[request.options.index(facts[t.fact_ids[0]].value)]
                lines.extend([f"In reply to {t.referents['source']}:", f"> {question}", ""])
                text = f"Use the {choice} one."
        elif t.kind in ("forward", "near_duplicate"):
            original = facts[t.referents["original_fact"]]
            statement = _say(original, world)
            if t.kind == "forward":
                sender = world.scenes[t.referents["source"]][0].speaker
                text = (f"Passing this along for the account handover.\n\n"
                        f"Forwarded message from {sender} on {original.date}:\n> {sender}: {statement}")
            else:
                text = f"Adding the handover team to the original note. {statement}"
        elif t.kind in ("claim", "conflict"):
            attr = facts[t.referents["fact"]].attribute
            label = {"support_window": "support window", "tech_stack": "language", "cloud": "hosting"}[attr]
            text = f"The {label} for {src.project} is {t.options[0]}."
        elif t.kind == "corrects":
            previous = turns[t.referents["turn"]]
            text = f"Sorry, {t.options[0]}, not {previous.options[0]}."
        elif t.kind == "reverses":
            text = f"Reversing that correction: keep {t.options[0]}."
        elif t.kind == "tentative":
            name = t.referents["subject"].split(":", 1)[1]
            day = t.options[0]
            text = random.Random(f"{world.seed}:{src.id}").choice([
                f"Could we do the {name} on {day}?",
                f"{day} would suit me for the {name}. What does everyone think?",
                f"How about {day} for the {name}?",
                f"I'd prefer {day} for the {name}, if that works for the team.",
            ])
        elif t.kind == "topic":
            project = t.referents["subject"].split(":", 1)[1]
            verb = "revisit" if facts[t.fact_ids[0]].supersedes else "settle"
            text = f"We need to {verb} when {project} goes live."
        elif t.kind == "proposal":
            earlier, later = t.options
            text = f"The two available dates are {earlier} and {later}."
        elif t.kind == "decision":
            proposal = turns[t.referents["turn"]]
            date = facts[t.fact_ids[0]].value
            choice = "earlier" if date == proposal.options[0] else "later"
            text = f"Let's go with the {choice} one."
        elif t.kind == "closes_item" and "item" in t.referents:
            item = facts[t.referents["item"]]
            owner, _, task = item.value.partition(" to ")
            text = f"The action for {owner} to {task} is complete."
        elif t.kind == "context":
            text = "Please send the agenda ahead of the next call so people know what to prepare."
        else:
            f = facts[t.fact_ids[0]]
            if f.subject == f"person:{t.speaker}" and f.attribute == "role":
                text = f"I'm now working as {f.value}."
            elif f.subject == f"person:{t.speaker}" and f.attribute == "location":
                text = f"I'm based in {f.value} from now on."
            else:
                text = _say(f, world, t.referents.get("mention", ""))
        if src.kind == "meeting":
            minutes, seconds = divmod(2 * i, 60)
            lines.append(f"[{minutes:02d}:{seconds:02d}] {t.speaker}: {text}")
        else:
            lines.append(f"{t.speaker}: {text}")
    return "\n".join(lines) + "\n"


def template(src: Source, world: World, facts: Dict[str, Fact], rnd: random.Random, hard: "_Hard" = None) -> str:
    if world.difficulty == "structural":
        return _scene(src, world, facts)
    lines: List[str] = []
    stated = [facts[i] for i in src.facts]
    if hard:
        say = lambda f: hard.say(f, src)  # noqa: E731
        extra = [hard.rumour(n, src) for n in src.noise if n["subject"] != "filler"]
        for n in src.noise:
            if n["subject"] == "filler":
                ps = [hard.proj(x, src) for x in n["value"].split("|")] + [""]
                extra += [rnd.choice(FILLER_DOC).format(a=ps[0], b=ps[1] or ps[0]) for _ in range(rnd.randint(2, 4))]
        title = src.title
        if src.project and src.kind == "meeting":
            title = f"{hard.proj(src.project, src)} weekly sync"
        elif src.project and src.kind == "decision":
            title = f"Decision record: close {hard.proj(src.project, src)}"
        src = Source(**{**src.__dict__, "title": title})
    else:
        say = lambda f: _say(f, world)  # noqa: E731
        extra = []
    if src.kind == "meeting":
        lines.append(f"# {src.title}")
        lines.append("")
        lines.append(f"Date: {src.date}  ")
        lines.append(f"Attendees: {', '.join(src.people)}")
        lines.append("")
        lines.append("## Transcript")
        lines.append("")
        speakers = src.people
        body = [say(f) for f in stated]
        for t in extra:  # rumours and filler go anywhere; the facts keep their order
            body.insert(rnd.randint(0, len(body)), t)
        for _ in range(rnd.randint(2, 5)):
            body.insert(rnd.randint(0, len(body)), rnd.choice(FILLER))
        for i, text in enumerate(body):
            sp = speakers[i % len(speakers)].split()[0]
            mm = 2 * i
            lines.append(f"[00:{mm:02d}] {sp}: {text}")
    elif src.kind in ("email", "chat"):
        sender = src.people[0]
        lines.append(f"# {src.title}")
        lines.append("")
        lines.append(f"From: {sender}  ")
        lines.append(f"To: {', '.join(src.people[1:]) or 'team'}  ")
        lines.append(f"Date: {src.date}")
        lines.append("")
        lines.append("Hi all,")
        lines.append("")
        body = [say(f) for f in stated]
        for t in extra:
            body.insert(rnd.randint(0, len(body)), t)
        for t in body:
            lines.append(t)
        lines.append("")
        lines.append(f"Best, {sender.split()[0]}")
    else:  # doc, decision
        lines.append(f"# {src.title}")
        lines.append("")
        lines.append(f"Date: {src.date}  ")
        lines.append(f"Authors: {', '.join(src.people)}")
        lines.append("")
        body = [say(f) for f in stated]
        for t in extra:
            body.insert(rnd.randint(0, len(body)), t)
        for t in body:
            lines.append(f"- {t}")
    return "\n".join(lines) + "\n"


def _llm(draft: str, cmd: str, prompt_path: Path) -> str:
    prompt = prompt_path.read_text(encoding="utf-8") + "\n\n---\n\n" + draft
    out = subprocess.run(shlex.split(cmd), input=prompt, capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-2000:])
    return out.stdout


def preserves_facts(draft: str, candidate: str, stated) -> bool:
    """Accept an LLM rewrite only if every fact the draft states can be checked in it. A fact counts as
    checkable when its canonical value appears literally in the draft (and must then appear in the
    rewrite). A fact the draft words differently (a closure written as "closed" or as a paraphrase, a
    relative date) cannot be checked by string match, so the draft is kept: losing a fact would leave a
    gold answer the corpus no longer supports."""
    if not candidate.strip():
        return False
    d, c = draft.lower(), candidate.lower()
    for f in stated:
        v = str(f.value).lower()
        if v not in d or v not in c:
            return False
    return True


def file_name(src: Source) -> str:
    return f"{src.date}-{src.id}-{src.kind}.md"


def render_all(world: World, out: Path, mode: str = "template", prompt_path: Path = None) -> int:
    if mode == "llm" and world.difficulty == "structural":
        raise ValueError("structural mode requires template rendering")
    facts = {f.id: f for f in world.facts}
    rnd = random.Random(world.seed + 7)
    hard = _Hard(world, facts, random.Random(world.seed + 11)) if world.difficulty == "hard" else None
    cmd = os.environ.get("KBT_RENDER_CMD")
    fallbacks = 0
    for src in world.sources:
        d = out / "sources" / f"week-{src.week:02d}"
        d.mkdir(parents=True, exist_ok=True)
        text = template(src, world, facts, rnd, hard)
        if mode == "llm":
            if not cmd:
                raise SystemExit("KBT_RENDER_CMD is not set; it must read a prompt on stdin and print markdown")
            try:
                candidate = _llm(text, cmd, prompt_path)
                if preserves_facts(text, candidate, [facts[i] for i in src.facts]):
                    text = candidate
                else:
                    fallbacks += 1
            except Exception:  # noqa: BLE001 - keep the corpus complete, count the fallback
                fallbacks += 1
        (d / file_name(src)).write_text(text, encoding="utf-8")
    return fallbacks
