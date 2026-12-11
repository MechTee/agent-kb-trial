"""A stand-in 'agent' for offline tests of the pipeline. It is deliberately dumb.

ingest: moves the week's inbox files into notes/ with minimal frontmatter.
query:  greps the store for the question's distinctive words and answers with the best line.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

STOP = {"what", "which", "who", "is", "the", "of", "a", "an", "for", "on", "in", "project", "does", "run",
        "where", "how", "many", "are", "open", "items", "action", "still", "active", "or", "closed", "as",
        "current", "value", "our", "we", "give", "its", "id", "file", "that", "to", "be", "by", "first",
        "source", "document", "recorded", "answer", "behind", "client", "lead", "owned", "role", "based"}


def ingest(prompt: str) -> None:
    m = re.search(r"`([^`]+/week-(\d+))/`", prompt)
    if not m:
        return
    inbox = Path(m.group(1))
    if not inbox.exists() or inbox.parts[0] == "sources":  # raw-dump style arms keep files where they are
        return
    notes = Path("notes")
    notes.mkdir(exist_ok=True)
    for f in sorted(inbox.glob("*.md")):
        body = f.read_text(encoding="utf-8")
        (notes / f.name).write_text(f"---\ntype: journal\nsummary: {f.stem}\nsources: [{f.name}]\n---\n\n{body}", encoding="utf-8")
        archive = inbox.parent / "_archived"
        archive.mkdir(exist_ok=True)
        shutil.move(str(f), archive / f.name)
    shutil.rmtree(inbox, ignore_errors=True)


def query(prompt: str) -> None:
    q = re.search(r"Question: (.*)", prompt).group(1)
    words = [w for w in re.findall(r"[A-Za-z][\w\-]+", q) if w.lower() not in STOP]
    best, best_score, best_file = None, 0, None
    for p in Path(".").rglob("*.md"):
        if p.name == "AGENTS.md":
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            score = sum(1 for w in words if w.lower() in line.lower())
            if score > best_score:
                best, best_score, best_file = line, score, p.as_posix()
    if best is None or best_score < max(1, len(words) // 2):
        print(json.dumps({"answer": "not in the knowledge base", "citations": [], "abstain": True}))
    else:
        print("Found it.\n" + json.dumps({"answer": best.strip(), "citations": [best_file], "abstain": False}))


def _simulated_limit(mode: str, prompt: str) -> bool:
    """Tests: KBT_FAKE_FAIL_WEEK=N fails the ingest of week N, KBT_FAKE_FAIL_QUERY=1 fails every query,
    both the way claude -p reports a usage limit (JSON with is_error, exit code 1)."""
    if mode == "ingest":
        m = re.search(r"for week (\d+)", prompt)
        return bool(m) and os.environ.get("KBT_FAKE_FAIL_WEEK") == str(int(m.group(1)))
    return os.environ.get("KBT_FAKE_FAIL_QUERY") == "1"


if __name__ == "__main__":
    mode, prompt = sys.argv[1], sys.argv[2]
    if _simulated_limit(mode, prompt):
        print(json.dumps({"is_error": True, "result": "You've hit your usage limit"}))
        sys.exit(1)
    ingest(prompt) if mode == "ingest" else query(prompt)
