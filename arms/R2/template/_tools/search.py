#!/usr/bin/env python3
"""BM25 search over the source documents (SQLite FTS5).

    python3 _tools/search.py "words to look for" [-n 10] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
    python3 _tools/search.py index            rebuild the index from sources/

A document is cut into passages of about 200 words at line breaks. If _index/contexts.jsonl holds a context for a
passage, it is indexed and shown with it.
"""

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "_index" / "passages.db"
CONTEXTS = ROOT / "_index" / "contexts.jsonl"
WORDS = 200


def passages(path):
    """(first line, last line, text) of each passage, line numbers from 1."""
    lines = path.read_text(encoding="utf-8").splitlines()
    out, start, size = [], 1, 0
    for i, line in enumerate(lines, 1):
        words = len(line.split())
        if size and size + words > WORDS:
            out.append((start, i - 1, "\n".join(lines[start - 1:i - 1]).strip()))
            start, size = i, 0
        size += words
    out.append((start, len(lines), "\n".join(lines[start - 1:]).strip()))
    return [p for p in out if p[2]]


def title(path):
    with open(path, encoding="utf-8") as f:
        return f.readline().lstrip("# ").strip()


def index():
    DB.parent.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    contexts = {}
    if CONTEXTS.exists():
        for line in CONTEXTS.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            contexts[row["path"], row["line"]] = row["context"]
    db = sqlite3.connect(DB)
    db.execute("CREATE VIRTUAL TABLE passages USING fts5(path UNINDEXED, first UNINDEXED, last UNINDEXED, date UNINDEXED, "
               "title, context, body, tokenize = 'unicode61 remove_diacritics 2')")
    for path in sorted((ROOT / "sources").rglob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        for first, last, text in passages(path):
            db.execute("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (rel, first, last, path.name[:10], title(path), contexts.get((rel, first), ""), text))
    db.commit()
    db.execute("INSERT INTO passages(passages) VALUES ('optimize')")
    db.commit()
    print(db.execute("SELECT count(*) FROM passages").fetchone()[0], "passages")


def search(query, n, since, until):
    words = re.findall(r"[^\W_]+", query)
    if not words:
        sys.exit("give at least one word")
    db = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    rows = db.execute("SELECT path, first, last, date, title, context, body FROM passages WHERE passages MATCH ? "
                      "AND date BETWEEN ? AND ? ORDER BY bm25(passages) LIMIT ?",
                      (" OR ".join(f'"{w}"' for w in words), since, until, n)).fetchall()
    for path, first, last, date, name, context, body in rows:
        print(f"=== {path}:{first}-{last} | {date} | {name}")
        if context:
            print(f"Context: {context}")
        print(body + "\n")
    if not rows:
        print("no passage matches")


if __name__ == "__main__":
    if sys.argv[1:] == ["index"]:
        index()
    else:
        ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        ap.add_argument("query", nargs="+")
        ap.add_argument("-n", type=int, default=10)
        ap.add_argument("--since", default="0000")
        ap.add_argument("--until", default="9999")
        a = ap.parse_args()
        search(" ".join(a.query), a.n, a.since, a.until)
