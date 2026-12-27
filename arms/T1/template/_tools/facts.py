#!/usr/bin/env python3
"""Temporal fact store on SQLite.

    facts.py add FILE|-                      add facts, one JSON object per line:
                                             {"source": "...", "relation": "...", "target": "...", "fact": "...",
                                              "valid_at": "YYYY-MM-DD", "episode": "S0123"}
    facts.py invalidate ID [ID ...] --at YYYY-MM-DD
    facts.py search "words" [-n 20] [--on YYYY-MM-DD] [--all]
    facts.py about "Entity" [--relation NAME] [--on YYYY-MM-DD] [--all]
    facts.py entities [words]                entity names with their number of facts
    facts.py export                          every fact as a JSON line
"""

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "facts.db"
FIELDS = ("source", "relation", "target", "fact", "valid_at", "episode")


def connect(write=False):
    return sqlite3.connect(DB) if write else sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)


def init():
    db = connect(True)
    db.executescript("""
        CREATE TABLE facts (id INTEGER PRIMARY KEY, source TEXT NOT NULL, relation TEXT NOT NULL, target TEXT NOT NULL,
          fact TEXT NOT NULL, valid_at TEXT NOT NULL, invalid_at TEXT, episode TEXT NOT NULL);
        CREATE INDEX by_source ON facts (source COLLATE NOCASE, relation);
        CREATE INDEX by_target ON facts (target COLLATE NOCASE);
        CREATE VIRTUAL TABLE words USING fts5(source, relation, target, fact, content='facts', content_rowid='id',
          tokenize = 'unicode61 remove_diacritics 2');
        CREATE TRIGGER added AFTER INSERT ON facts BEGIN
          INSERT INTO words(rowid, source, relation, target, fact)
          VALUES (new.id, new.source, replace(new.relation, '_', ' '), new.target, new.fact); END;
    """)
    db.commit()


def show(rows):
    for i, source, relation, target, fact, valid, invalid, episode in rows:
        print(f"#{i} [{valid} to {invalid or 'now'}] {source} --{relation}--> {target} | {fact} ({episode})")
    if not rows:
        print("no fact found")


def period(a):
    if a.all:
        return "1", []
    if a.on:
        return "valid_at <= ? AND (invalid_at IS NULL OR invalid_at > ?)", [a.on, a.on]
    return "invalid_at IS NULL", []


def add(path):
    rows = []
    for n, line in enumerate((sys.stdin if path == "-" else open(path, encoding="utf-8")), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            values = [str(row[k]).strip() for k in FIELDS]
        except (ValueError, KeyError, TypeError) as e:
            sys.exit(f"line {n}: {type(e).__name__} {e}; nothing was added")
        if not all(values) or not re.fullmatch(r"\d{4}-\d\d-\d\d", values[4]):
            sys.exit(f"line {n}: every field needs a value and valid_at a date YYYY-MM-DD; nothing was added")
        rows.append(values)
    db = connect(True)
    for values in rows:
        same = db.execute("SELECT * FROM facts WHERE source = ? COLLATE NOCASE AND relation = ? AND invalid_at IS NULL",
                          values[:2]).fetchall()
        new = db.execute("INSERT INTO facts (source, relation, target, fact, valid_at, episode) VALUES (?, ?, ?, ?, ?, ?)", values)
        print(f"added #{new.lastrowid}: {values[3]}")
        if same:
            print("  still valid with the same source and relation:")
            for r in same[-8:]:
                print(f"    #{r[0]} [{r[5]}] {r[4]}")
    db.commit()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("export")
    sub.add_parser("add").add_argument("file")
    p = sub.add_parser("invalidate")
    p.add_argument("ids", type=lambda s: int(s.lstrip("#")), nargs="+")
    p.add_argument("--at", required=True)
    for name in ("search", "about"):
        p = sub.add_parser(name)
        p.add_argument("text", nargs="+")
        p.add_argument("-n", type=int, default=20 if name == "search" else 200)
        p.add_argument("--on")
        p.add_argument("--all", action="store_true")
        p.add_argument("--relation")
    sub.add_parser("entities").add_argument("text", nargs="*")
    if len(sys.argv) == 1:
        sys.exit(__doc__)
    a = ap.parse_args()
    if a.cmd == "init":
        init()
    elif a.cmd == "add":
        add(a.file)
    elif a.cmd == "invalidate":
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", a.at):
            sys.exit("--at needs a date YYYY-MM-DD")
        db = connect(True)
        for i in a.ids:
            done = db.execute("UPDATE facts SET invalid_at = ? WHERE id = ?", (a.at, i)).rowcount
            print(f"#{i} invalid from {a.at}" if done else f"#{i} does not exist")
        db.commit()
    elif a.cmd == "export":
        for r in connect().execute("SELECT * FROM facts ORDER BY id"):
            print(json.dumps(dict(zip(("id", "source", "relation", "target", "fact", "valid_at", "invalid_at", "episode"), r)), ensure_ascii=False))
    elif a.cmd == "entities":
        like = "%" + " ".join(a.text) + "%"
        for name, n in connect().execute(
                "SELECT name, count(*) FROM (SELECT source AS name FROM facts UNION ALL SELECT target FROM facts) "
                "WHERE name LIKE ? GROUP BY name COLLATE NOCASE ORDER BY count(*) DESC, name", (like,)):
            print(f"{name} ({n})")
    else:
        text = " ".join(a.text)
        where, args = period(a)
        if a.relation:
            where, args = where + " AND relation = ?", args + [a.relation]
        if a.cmd == "about":
            show(connect().execute(f"SELECT * FROM facts WHERE (source = ? COLLATE NOCASE OR target = ? COLLATE NOCASE) AND {where} "
                                   "ORDER BY valid_at, id LIMIT ?", (text, text, *args, a.n)).fetchall())
        else:
            query = " OR ".join(f'"{w}"' for w in re.findall(r"[^\W_]+", text)) or '""'
            show(connect().execute(f"SELECT facts.* FROM words JOIN facts ON facts.id = words.rowid WHERE words MATCH ? AND {where} "
                                   "ORDER BY bm25(words) LIMIT ?", (query, *args, a.n)).fetchall())


if __name__ == "__main__":
    main()
