"""kbtrial command line. Run `python -m kbtrial --help`."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from . import health, judge, questions, render, report, runner, world


def _checkpoints(s: str):
    return tuple(int(x) for x in s.split(",") if x)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="kbtrial")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gen", help="generate world, ledger, sources and questions")
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--weeks", type=int, default=26)
    g.add_argument("--people", type=int, default=40)
    g.add_argument("--clients", type=int, default=6)
    g.add_argument("--projects", type=int, default=12)
    g.add_argument("--questions", type=int, default=300)
    g.add_argument("--checkpoints", default="4,12,26")
    g.add_argument("--render", choices=["template", "llm"], default="template")
    g.add_argument("--force", action="store_true", help="delete an existing corpus in --out first")

    b = sub.add_parser("build", help="build one arm's store by weekly ingest")
    b.add_argument("--corpus", type=Path, required=True)
    b.add_argument("--arm", required=True)
    b.add_argument("--harness", required=True)
    b.add_argument("--run-dir", type=Path, required=True)
    b.add_argument("--weeks", type=int)
    b.add_argument("--checkpoints", default="4,12,26")
    b.add_argument("--timeout", type=int, default=3600)

    a = sub.add_parser("ask", help="query the checkpoint snapshots of a run")
    a.add_argument("--run-dir", type=Path, required=True)
    a.add_argument("--questions", type=Path, required=True)
    a.add_argument("--harness", required=True)
    a.add_argument("--jobs", type=int, default=1)
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--limit", type=int)

    j = sub.add_parser("judge", help="grade a run's answers")
    j.add_argument("--run-dir", type=Path, required=True)
    j.add_argument("--questions", type=Path, required=True)
    j.add_argument("--harness", required=True)

    h = sub.add_parser("health", help="store-health metrics at each checkpoint")
    h.add_argument("--run-dir", type=Path, required=True)
    h.add_argument("--ledger", type=Path, required=True)

    r = sub.add_parser("report", help="aggregate runs into a markdown report")
    r.add_argument("run_dirs", type=Path, nargs="+")
    r.add_argument("--out", type=Path, default=Path("report.md"))

    args = ap.parse_args(argv)
    if args.cmd == "gen":
        if args.out.exists() and any(args.out.iterdir()):
            if not args.force:
                raise SystemExit(f"{args.out} is not empty; use a new directory or --force to replace it")
            shutil.rmtree(args.out)
        w = world.generate(args.seed, args.weeks, args.people, args.clients, args.projects)
        w.save(args.out)
        fb = render.render_all(w, args.out, args.render, Path(__file__).resolve().parent.parent / "prompts" / "render.md")
        qs = questions.generate(w, args.questions, _checkpoints(args.checkpoints))
        questions.save(qs, args.out / "questions.jsonl")
        by_type = {}
        for q in qs:
            by_type[q.type] = by_type.get(q.type, 0) + 1
        print(json.dumps({"facts": len(w.facts), "sources": len(w.sources), "questions": len(qs),
                          "by_type": by_type, "render_fallbacks": fb}))
    elif args.cmd == "build":
        print(runner.build(args.corpus, args.arm, args.harness, args.run_dir, args.weeks,
                           _checkpoints(args.checkpoints), args.timeout))
    elif args.cmd == "ask":
        print(runner.ask(args.run_dir, args.questions, args.harness, args.jobs, args.timeout, args.limit))
    elif args.cmd == "judge":
        print(judge.judge(args.run_dir, args.questions, args.harness))
    elif args.cmd == "health":
        print(health.health_run(args.run_dir, args.ledger))
    elif args.cmd == "report":
        print(report.report(args.run_dirs, args.out))
