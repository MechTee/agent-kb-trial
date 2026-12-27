"""What is in a curated layer, and which layer did a reader use? Both without a model.

`coverage` takes every statement that holds after a week and looks for it in the curated files: stated, only an earlier
value stated (stale), or missing. A statement counts as found if a line gives the value while the line, its headings, the
page title or the path name the subject. It is a text search: it can miss a paraphrase, so compare arms, not absolutes.

    python3 -m kbtrial.coverage RUN_DIR ...      one line per run and checkpoint
"""

from __future__ import annotations

import gzip
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import zlib
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from . import layouts, lexicon, questions
from .runner import load_arm, snapshot

_IGNORED = {"AGENTS.md", "CLAUDE.md", "GEMINI.md"}
_STATE = {"open": ("open", "offen", "pending", "todo", "in progress", "[ ]", "active"),
          "done": ("done", "closed", "complete", "finished", "delivered", "fulfilled", "kept", "resolved", "erledigt", "[x]", "✓", "abgeschlossen", "erfüllt", "geliefert")}
_STATE["delivered"] = _STATE["done"]
_STATE["withdrawn"] = ("withdrawn", "dropped", "cancelled", "canceled", "no longer", "zurückgezogen", "gestrichen", "closed")
_ROLE_WORDS = {"Owner": ("own", "verantwort", "responsib", "hand"), "Account lead": ("account",)}


def curated_files(store: Path, arm: Dict) -> List[Path]:
    skip = tuple(f"{d}/" for d in arm.get("curated_exclude", []))
    return [p for p in sorted(store.rglob("*")) if p.is_file() and p.name not in _IGNORED
            and not (rel := p.relative_to(store).as_posix()).startswith(skip + (".",)) and "/." not in rel]


def _facts(store: Path, history: bool = False) -> List[Dict]:
    """The rows of a fact store that hold now, or all of them."""
    out = subprocess.run([sys.executable, "_tools/facts.py", "export"], cwd=store, capture_output=True, text=True).stdout
    return [row for row in map(json.loads, out.splitlines()) if history or not row["invalid_at"]]


def _sentence(row: Dict) -> str:
    return f"{row['source']} {row['relation'].replace('_', ' ')} {row['target']} {row['fact']}"


def _in_context(p: Path, rel: str) -> Iterator[Tuple[str, str]]:
    """(context, line) of a text file. The context is its name, its titles and the headings above the line."""
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return
    title = " ".join(re.findall(r"^(?:# |title: |aliases: )(.+)$", text, re.M)[:3])
    page = f"{rel.replace('-', ' ').replace('_', ' ')} {title}".lower()
    heads: Dict[int, str] = {}
    for line in text.splitlines():
        if m := re.match(r"(#{1,6}) (.+)", line):
            heads = {k: v for k, v in heads.items() if k < len(m[1])} | {len(m[1]): m[2].lower()}
        yield f"{page} {' '.join(heads.values())}", line


def lines(store: Path, arm: Dict) -> Iterator[Tuple[str, str]]:
    """(context, line) in lower case for everything the curated layer says."""
    for p in curated_files(store, arm):
        read = (("", _sentence(row)) for row in _facts(store)) if p.suffix == ".db" else _in_context(p, p.relative_to(store).as_posix())
        yield from ((context, line.lower()) for context, line in read)


def _states(page: Tuple[str, str], what: str, value: str, known: layouts.Known) -> Callable[[str, str], bool]:
    """A test for one line in its context: does it give this value to this subject?"""
    if item := re.match(r"(?:Action item|Commitment) ([AC]\d+)", what):
        names, forms = [item[1].lower()], _STATE[value]
    else:
        names, forms = _names(page, known), [v.lower() for v in (value, *lexicon.aliases(value))]
        if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            forms += [lexicon.date(value, language).lower() for language in ("en", "de")]
    words = _ROLE_WORDS.get(what)
    return lambda context, line: (any(f in line for f in forms) and any(n in context or n in line for n in names)
                                  and (not words or any(w in line or w in context for w in words)))


def cut(store: Path, arm: Dict, facts: Iterable[Tuple], known: layouts.Known, history: bool = False) -> int:
    """Delete every line of the curated files that states one of these facts (page, what, value). Returns how many lines went.

    A fact store also has rows that no longer hold; they go only with `history`."""
    tests, n = [_states(*fact, known) for fact in facts], 0
    hit = lambda context, line: any(states(context, line.lower()) for states in tests)
    for p in curated_files(store, arm):
        if p.suffix == ".db":
            gone = [(row["id"],) for row in _facts(store, history) if hit("", _sentence(row))]
            with closing(sqlite3.connect(p)) as db, db:
                db.executemany("DELETE FROM facts WHERE id = ?", gone)
                db.execute("INSERT INTO words(words) VALUES ('rebuild')")
            n += len(gone)
            continue
        read = list(_in_context(p, p.relative_to(store).as_posix()))
        kept = [line for context, line in read if not hit(context, line)]
        if len(kept) < len(read):
            p.write_text("\n".join(kept) + "\n", encoding="utf-8")
            n += len(read) - len(kept)
    return n


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def split(store: Path, arm: Dict, known: layouts.Known) -> List[str]:
    """Projects with a second page under their codename that does not say which project it is.

    A reader who looks up the codename opens that page and misses what the first one says.
    """
    pages = {_slug(p.stem): p for p in curated_files(store, arm) if p.suffix == ".md"}
    found = []
    for name, code in known.codes.items():
        if _slug(name) in pages and _slug(code) in pages:
            second = pages[_slug(code)].read_text(encoding="utf-8").lower()
            if name.lower() not in second and _slug(name) not in second:
                found.append(name)
    return found


def _label(page: Tuple[str, str], what: str) -> str:
    return f"{page[0]} {page[1]}: {what}"


def _value(value: str) -> str:
    return value.partition(" (moved because")[0]


def _names(page: Tuple[str, str], known: layouts.Known) -> List[str]:
    return [page[1].lower(), *([known.codes[page[1]].lower()] if page[1] in known.codes else [])]


def asked(q: questions.Question, known: layouts.Known) -> Optional[str]:
    """The statement that answers a question about one current value: it has the value and the source of the answer, and the question names its subject."""
    if q.type not in ("single", "update"):
        return None
    plain = lambda s: re.sub(r"\W+", " ", s.lower()).strip()
    right, text = {plain(v) for v in (q.gold, *q.aliases)}, plain(q.text)
    found = {_label(page, what) for page, what, value, _, source, _ in known.rows
             if source in q.gold_sources and plain(_value(value)) in right and any(plain(n) in text for n in _names(page, known))}
    return found.pop() if len(found) == 1 else None


def coverage(store: Path, arm: Dict, corpus: Path, week: int) -> Dict:
    known = layouts.Known(corpus, week)
    said = list(lines(store, arm))
    by_statement = defaultdict(list)
    for page, what, value, date, source, until in known.rows:
        by_statement[page, what].append(_value(value))

    def stated(page, what, value) -> bool:
        states = _states(page, what, value, known)
        return any(states(context, line) for context, line in said)

    result: Dict[str, Counter] = defaultdict(Counter)
    each = {}
    for (page, what), values in by_statement.items():
        kind = "items" if what.startswith(("Action item", "Commitment")) else "properties"
        found = "stated" if stated(page, what, values[-1]) else "stale" if any(stated(page, what, v) for v in set(values[:-1])) else "missing"
        result[kind][found] += 1
        each[_label(page, what)] = found
    out = {kind: {k: c[k] / sum(c.values()) for k in ("stated", "stale", "missing")} | {"n": sum(c.values())} for kind, c in result.items()}
    total = sum(result.values(), Counter())
    out["all"] = {k: total[k] / sum(total.values()) for k in ("stated", "stale", "missing")} | {"n": sum(total.values())}
    out["words"] = sum(len(line.split()) for _, line in said)
    out["files"] = len(curated_files(store, arm))
    out["split"] = split(store, arm, known)
    out["statements"] = each
    out["decoys"] = _decoys(by_statement, stated)
    return out


def _decoys(by_statement: Dict, stated) -> Dict:
    """How often the search "finds" a value that the subject never had. This is the share of missing facts that may pass as stated."""
    kind = lambda what: re.sub(r" of the .*", "", what)
    item = lambda what: what.startswith(("Action item", "Commitment"))
    every = defaultdict(set)
    for (_, what), values in by_statement.items():
        every[kind(what)] |= set(values)
    out = {"properties": [], "items": []}
    for (page, what), values in by_statement.items():
        if item(what):  # every item was open at some time, so only the ways to end can be wrong
            others = [s for s in ("done", "withdrawn") if _STATE[s] not in [_STATE[v] for v in values]]
        else:
            others = sorted(every[kind(what)] - set(values))
        if others:
            out["items" if item(what) else "properties"].append(stated(page, what, others[zlib.crc32(_label(page, what).encode()) % len(others)]))
    return {k: {"n": len(found), "found": sum(found)} for k, found in out.items()}


def layers(trace: Path, store: Path, arm: Dict) -> Tuple[bool, bool]:
    """(curated seen, raw seen): does a file of the layer show up in what the reader opened or got back?"""
    with gzip.open(trace, "rt", encoding="utf-8") as f:
        text = f.read()
    raw = any(re.search(rf"\b{re.escape(d)}/[\w./-]*S\d{{4}}", text) for d in arm.get("raw", []))
    curated = any(re.search(rf"(?<![\w-]){re.escape(p.relative_to(store).as_posix())}", text) for p in curated_files(store, arm))
    return curated or "facts.py" in text or "search.py" in text, raw


def _calls(trace: Path) -> Iterator[str]:
    """What the reader passed to its tools, call by call."""
    with gzip.open(trace, "rt", encoding="utf-8") as f:
        for line in f:
            if '"tool_execution_start"' in line:  # Oh My Pi
                yield json.dumps(json.loads(line).get("args"))
            elif '"command_execution"' in line and '"item.completed"' in line:  # Codex CLI
                yield json.dumps(json.loads(line)["item"].get("command"))
            elif '"tool_use"' in line and '"assistant"' in line:  # Claude Code
                yield from (json.dumps(c.get("input")) for c in json.loads(line)["message"]["content"] if c.get("type") == "tool_use")


def opened(trace: Path, arm: Dict) -> bool:
    """Did the reader open an original document, that is, name one in a tool call? Seeing its name in a result does not count."""
    original = re.compile(rf"\b(?:{'|'.join(map(re.escape, arm['raw']))})/[\w./-]*S\d{{4}}")
    return any(original.search(c) for c in _calls(trace))


def records(trace: Path, q: questions.Question, known: layouts.Known) -> Optional[Tuple[bool, bool]]:
    """For a question that uses only a codename: did the reader open the record under the codename, and the one under the project's name?"""
    says = lambda n: re.search(rf"\b{re.escape(n)}\b", q.text)
    asked_about = [(code, name) for name, code in known.codes.items() if says(code)]
    if len(asked_about) != 1 or any(map(says, known.codes)):
        return None
    calls = " ".join(_calls(trace))
    code, name = (f"{_slug(n)}.md" in calls for n in asked_about[0])
    return code, name


def main() -> None:
    for run in map(Path, sys.argv[1:]):
        meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
        arm = load_arm(meta["arm"])
        tags = subprocess.run(["git", "tag"], cwd=run / "store", capture_output=True, text=True).stdout.split()
        for tag in sorted(tags):
            with tempfile.TemporaryDirectory() as tmp:
                store = snapshot(run / "store", tag, Path(tmp) / "s")
                c = coverage(store, arm, Path(meta["corpus"]), int(tag[3:]))
                seen = []
                for traces in sorted((run / "traces").glob("*")) if (run / "traces").exists() else []:
                    used = [layers(t, store, arm) for t in sorted(traces.glob("*.gz"))[:40]]
                    if used:
                        seen.append(f"{traces.name}: curated {sum(u[0] for u in used) / len(used):.2f} raw {sum(u[1] for u in used) / len(used):.2f}")
                print(f"{run.name:22} {tag}  stated {c['all']['stated']:.2f} (properties {c['properties']['stated']:.2f}, items {c.get('items', {}).get('stated', 0):.2f})"
                      f"  stale {c['all']['stale']:.2f}  missing {c['all']['missing']:.2f}  {c['files']} files {c['words']} words  {'; '.join(seen)}")


if __name__ == "__main__":
    main()
