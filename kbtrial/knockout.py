"""Does the answer depend on the fact? Take facts out of finished stores and ask the same questions again.

For every question about one current value that the store states, each line that states it is deleted from the curated files. All else
stays, the documents too. The question then goes to the changed store, so every answer has a twin from the unchanged store of the main
run. The changed stores live in a directory of their own and enter no other result.
"""
from __future__ import annotations

import argparse
import json
import shutil
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List

from . import coverage, layouts, questions
from .runner import Asker, _git, load_arm, snapshot, stem


def prepare(run: Path, out: Path, corpus: Path, reader: str) -> None:
    """A copy of the store at every checkpoint, without the values that the main run was asked for."""
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    arm, built = load_arm(meta["arm"]), json.loads((run / "stores.json").read_text(encoding="utf-8"))
    answered = {json.loads(line)["qid"] for line in (run / f"answers-{stem(reader)}.jsonl").read_text(encoding="utf-8").splitlines()}
    store, done = out / "store", {}
    store.mkdir(parents=True)
    _git(store, "init", "-q", "-b", "main")
    for week in meta["checkpoints"]:
        tag, known = f"cp-{week:02d}", layouts.Known(corpus, week)
        facts = {coverage._label(page, what): (page, what, coverage._value(value)) for page, what, value, *_ in known.rows}  # the last value holds
        asked = {q.id: coverage.asked(q, known) for q in questions.load(corpus / "questions.jsonl") if q.checkpoint == week and q.id in answered}
        asked = {qid: fact for qid, fact in asked.items() if fact and built[tag]["statements"][fact] == "stated"}
        for p in store.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        snapshot(run / "store", tag, store)
        gone = coverage.cut(store, arm, [facts[f] for f in set(asked.values())], known)
        left = [f for f in set(asked.values()) if any(coverage._states(*facts[f], known)(*said) for said in coverage.lines(store, arm))]
        if left:
            raise RuntimeError(f"{run.name} {tag} still states {left}")
        _git(store, "add", "-A", "-f")
        _git(store, "commit", "-q", "--allow-empty", "-m", tag)
        _git(store, "tag", tag)
        done[tag] = {"lines": gone, "questions": sorted(asked)}
    shutil.copy(run / "run.json", out)
    (out / "knockout.json").write_text(json.dumps(done, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path, help="directory of the main runs")
    ap.add_argument("out", type=Path, help="directory for the changed stores and their answers")
    ap.add_argument("names", nargs="+", help="runs to change, for example b2-M-M1-luna")
    ap.add_argument("--corpora", type=Path, default=Path("corpus"))
    ap.add_argument("--reader", default="luna-api")
    ap.add_argument("--jobs", type=int, default=12)
    args = ap.parse_args()
    todo: List = []
    for name in args.names:
        out, corpus = args.out / name, args.corpora / "-".join(name.split("-")[:2])
        if not (out / "knockout.json").exists():
            shutil.rmtree(out, ignore_errors=True)
            prepare(args.runs / name, out, corpus, args.reader)
        chosen = {qid for c in json.loads((out / "knockout.json").read_text(encoding="utf-8")).values() for qid in c["questions"]}
        asker = Asker(out, corpus / "questions.jsonl", args.reader, retries=2, retry_wait=30, patience=20)
        todo += [(asker, q) for q in asker.questions if q.id in chosen - asker.done]
    todo.sort(key=lambda job: zlib.crc32(job[1].id.encode()))  # all stores get a question at about the same time
    print(f"{len(todo)} questions", flush=True)
    with ThreadPoolExecutor(args.jobs) as pool:
        failed = sum(row["error"] for row in pool.map(lambda job: job[0].answer(job[1]), todo))
    print(f"done, {failed} without an answer")


if __name__ == "__main__":
    main()
