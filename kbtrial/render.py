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

import os
import random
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


def _say(f: Fact, world: World) -> str:
    kind, _, name = f.subject.partition(":")
    a, v = f.attribute, f.value
    if kind == "project":
        if a == "client":
            return f"The {name} project is for {v}."
        if a == "owner":
            return f"{v} owns the {name} project from now on." if f.supersedes else f"{v} is the owner of the {name} project."
        if a == "tech_stack":
            return f"For {name} we build in {v}."
        if a == "cloud":
            return f"{name} will run on {v}." if not f.supersedes else f"We are moving {name} to {v}."
        if a == "go_live":
            return f"Go-live for {name} is now {v}." if f.supersedes else f"Go-live for {name} is planned for {v}."
        if a == "status":
            return f"The {name} project is closed as of today." if v == "done" else f"The {name} project is active."
        if a == "top_risk":
            return f"The biggest risk on {name} right now is {v}."
    if kind == "action":
        if a == "item":
            return f"Action item {name}: {v}."
        if a == "project":
            return f"({name} belongs to {v}.)"
        if a == "state":
            return f"Action item {name} is done." if v == "done" else f"Action item {name} is open."
    if kind == "client":
        if a == "account_lead":
            return f"{v} is our account lead for {name}."
    if kind == "person":
        if a == "role":
            return f"{name} is now working as {v}."
        if a == "location":
            return f"{name} is based in {v} from now on."
    return f"{f.subject} {a}: {v}."


def template(src: Source, world: World, facts: Dict[str, Fact], rnd: random.Random) -> str:
    lines: List[str] = []
    stated = [facts[i] for i in src.facts]
    if src.kind == "meeting":
        lines.append(f"# {src.title}")
        lines.append("")
        lines.append(f"Date: {src.date}  ")
        lines.append(f"Attendees: {', '.join(src.people)}")
        lines.append("")
        lines.append("## Transcript")
        lines.append("")
        speakers = src.people
        body = [_say(f, world) for f in stated]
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
        for f in stated:
            lines.append(_say(f, world))
        lines.append("")
        lines.append(f"Best, {sender.split()[0]}")
    else:  # doc, decision
        lines.append(f"# {src.title}")
        lines.append("")
        lines.append(f"Date: {src.date}  ")
        lines.append(f"Authors: {', '.join(src.people)}")
        lines.append("")
        for f in stated:
            lines.append(f"- {_say(f, world)}")
    return "\n".join(lines) + "\n"


def _llm(draft: str, cmd: str, prompt_path: Path) -> str:
    prompt = prompt_path.read_text(encoding="utf-8") + "\n\n---\n\n" + draft
    out = subprocess.run(shlex.split(cmd), input=prompt, capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-2000:])
    return out.stdout


def file_name(src: Source) -> str:
    return f"{src.date}-{src.id}-{src.kind}.md"


def render_all(world: World, out: Path, mode: str = "template", prompt_path: Path = None) -> int:
    facts = {f.id: f for f in world.facts}
    rnd = random.Random(world.seed + 7)
    cmd = os.environ.get("KBT_RENDER_CMD")
    fallbacks = 0
    for src in world.sources:
        d = out / "sources" / f"week-{src.week:02d}"
        d.mkdir(parents=True, exist_ok=True)
        text = template(src, world, facts, rnd)
        if mode == "llm":
            if not cmd:
                raise SystemExit("KBT_RENDER_CMD is not set; it must read a prompt on stdin and print markdown")
            try:
                candidate = _llm(text, cmd, prompt_path)
                if all(facts[i].value.lower() in candidate.lower() for i in src.facts):
                    text = candidate
                else:
                    fallbacks += 1
            except Exception:  # noqa: BLE001 - keep the corpus complete, count the fallback
                fallbacks += 1
        (d / file_name(src)).write_text(text, encoding="utf-8")
    return fallbacks
