"""Grade a whole runs directory: the rule judge, a judge of another model family, and what every store holds.

    python3 -m kbtrial.grade runs/main [--no-panel] [--no-stores]

Incremental: verdicts and store measurements that exist are kept, so it can run again while new answers arrive.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Tuple

from . import coverage, judge, layouts, panel, questions
from .audit import read_jsonl
from .runner import load_arm, load_harness, snapshot, trace_name

JUDGE = {"anthropic": "luna", "openai": "haiku", "google": "haiku"}  # no model grades its own family
CONDITIONS = ("curated-only", "full-context", "oracle", "closed-book")


def answer_files(root: Path) -> List[Tuple[Path, str, str]]:
    """(run directory, reader, condition) of every answer file."""
    out = []
    for path in sorted(root.glob("*/answers-*.jsonl")):
        name = path.stem[len("answers-"):]
        condition = next((c for c in CONDITIONS if name.endswith("-" + c)), "tools")
        out.append((path.parent, name if condition == "tools" else name[:-len(condition) - 1], condition))
    return out


def _corpus(run: Path) -> Path:
    return Path(json.loads((run / "run.json").read_text(encoding="utf-8"))["corpus"])


def grade(job: Tuple[Path, str, str]) -> None:
    run, reader, condition = job
    judge.judge(run, _corpus(run) / "questions.jsonl", reader, condition)


def sessions(run: Path, week: int) -> Dict[str, Dict[str, Path]]:
    """Per answer file of a run: the session that gave each answer. A failed attempt before it has a trace of its own and does not count."""
    out = {}
    for path in sorted(run.glob("answers-*.jsonl")):
        name = path.stem[len("answers-"):]
        rows = {r["qid"]: r for r in read_jsonl(path) if r["checkpoint"] == week}
        traces = {qid: run / "traces" / name / trace_name(qid, r.get("attempts", 1) + r.get("waits", 0) - 1) for qid, r in sorted(rows.items())}
        if traces := {qid: t for qid, t in traces.items() if t.exists()}:
            out[name] = traces
    return out


def measure(run: Path) -> None:
    """stores.json: what the curated layer states at each checkpoint, and which layer readers opened."""
    arm, corpus, out = load_arm(json.loads((run / "run.json").read_text(encoding="utf-8"))["arm"]), _corpus(run), run / "stores.json"
    known: Dict[str, Dict] = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    asked = {q.id: q for q in questions.load(corpus / "questions.jsonl")}
    tags = subprocess.run(["git", "tag"], cwd=run / "store", capture_output=True, text=True).stdout.split()
    for tag in sorted(tags):
        week = int(tag[3:])
        readers, entry = sessions(run, week), known.get(tag)
        stamp = {r: zlib.crc32("".join(f"{t.name} {t.stat().st_size}\n" for t in traces.values()).encode()) for r, traces in readers.items()}
        if entry and {r: v.get("stamp") for r, v in entry["read"].items()} == stamp:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            store = snapshot(run / "store", tag, Path(tmp) / "s")
            entry = known.setdefault(tag, coverage.coverage(store, arm, corpus, week) if not entry else entry)
            entry["read"], codes = {}, layouts.Known(corpus, week) if entry["split"] else None
            for reader, traces in readers.items():
                seen = [coverage.layers(t, store, arm) for t in traces.values()]
                entry["read"][reader] = {"n": len(seen), "stamp": stamp[reader], "curated": sum(c for c, _ in seen) / len(seen), "raw": sum(r for _, r in seen) / len(seen),
                                         "originals": [qid for qid, t in traces.items() if coverage.opened(t, arm)]}  # questions for which one was opened
                if codes:
                    both = {qid: coverage.records(t, asked[qid], codes) for qid, t in traces.items()}
                    entry["read"][reader]["records"] = {qid: found for qid, found in both.items() if found}
    out.write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--no-panel", action="store_true")
    ap.add_argument("--no-stores", action="store_true")
    args = ap.parse_args()
    files = answer_files(args.runs)
    with ProcessPoolExecutor(8) as pool:
        print(f"rule judge: {len(list(pool.map(grade, files)))} answer files")
    if not args.no_panel:
        def ask(job):
            run, reader, condition = job
            return panel.judge(run, _corpus(run) / "questions.jsonl", reader, JUDGE[load_harness(reader)["family"]], condition, jobs=4)
        with ThreadPoolExecutor(8) as pool:
            print(f"panel: {len(list(pool.map(ask, files)))} answer files")
    if not args.no_stores:
        runs = [r.parent for r in sorted(args.runs.glob("*/run.json")) if load_arm(json.loads(r.read_text(encoding="utf-8"))["arm"]).get("curated_exclude")]
        with ProcessPoolExecutor(8) as pool:
            print(f"stores: {len(list(pool.map(measure, runs)))} measured")


if __name__ == "__main__":
    main()
