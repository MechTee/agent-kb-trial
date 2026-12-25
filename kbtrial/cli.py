"""kbtrial command line. Run `python -m kbtrial --help`."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from . import audit, health, judge, manifest, matrix, panel, questions, render, report, runner, world


def _checkpoints(s: str):
    return tuple(int(x) for x in s.split(",") if x)


def _condition(p) -> None:
    p.add_argument("--condition", choices=runner.CONDITIONS, default="tools",
                   help="tools: search the snapshot (default); curated-only: without the arm's raw folders; "
                        "full-context: every file in the prompt, no tools")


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
    g.add_argument("--difficulty", choices=["basic", "hard", "structural"], default="basic",
                   help="hard: lexical variation; structural: scenes with facts split across turns")
    g.add_argument("--rates", type=Path, help="JSON file of feature rates for structural mode")
    g.add_argument("--size", choices=list(world.SIZES), help="size rung for structural mode; facts, questions and golds "
                   "of a seed are the same on every rung")
    g.add_argument("--force", action="store_true", help="delete an existing corpus in --out first")

    b = sub.add_parser("build", help="build one arm's store by weekly ingest")
    b.add_argument("--corpus", type=Path, required=True)
    b.add_argument("--arm", required=True)
    b.add_argument("--harness", required=True)
    b.add_argument("--run-dir", type=Path, required=True)
    b.add_argument("--weeks", type=int)
    b.add_argument("--checkpoints", default="4,12,26")
    b.add_argument("--timeout", type=int, default=3600)
    b.add_argument("--model", help="model for the ingest agent (passed with the harness's model_flag)")
    b.add_argument("--resume", action="store_true", help="continue a stopped build from its last good week")
    b.add_argument("--retries", type=int, default=0, help="retry a failed week this many times")
    b.add_argument("--retry-wait", type=int, default=900, help="seconds to wait before retrying after a usage limit")

    a = sub.add_parser("ask", help="query the checkpoint snapshots of a run")
    a.add_argument("--run-dir", type=Path, required=True)
    a.add_argument("--questions", type=Path, required=True)
    a.add_argument("--harness", required=True)
    a.add_argument("--jobs", type=int, default=1)
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--limit", type=int)
    a.add_argument("--model", help="model for the query agent")
    a.add_argument("--retries", type=int, default=0, help="retry a failed question this many times")
    a.add_argument("--retry-wait", type=int, default=900, help="seconds to wait before retrying after a usage limit")
    _condition(a)

    j = sub.add_parser("judge", help="grade a run's answers")
    j.add_argument("--run-dir", type=Path, required=True)
    j.add_argument("--questions", type=Path, required=True)
    j.add_argument("--harness", required=True)
    _condition(j)

    au = sub.add_parser("audit", help="write the hand-check sheet: all judge disagreements plus a random 10%%")
    au.add_argument("--run-dir", type=Path, required=True)
    au.add_argument("--questions", type=Path, required=True)
    au.add_argument("--harness", required=True)
    au.add_argument("--seed", type=int, default=0, help="seed of the random sample")
    _condition(au)

    h = sub.add_parser("health", help="store-health metrics at each checkpoint")
    h.add_argument("--run-dir", type=Path, required=True)
    h.add_argument("--ledger", type=Path, required=True)

    r = sub.add_parser("report", help="aggregate runs into a markdown report")
    r.add_argument("run_dirs", type=Path, nargs="+")
    r.add_argument("--out", type=Path, default=Path("report.md"))

    m = sub.add_parser("matrix", help="run a whole plan: builds and questions in parallel, within budgets; resumes")
    m.add_argument("--plan", type=Path, default=Path("benchmark/plan.json"))
    m.add_argument("--corpora", type=Path, default=Path("corpus"))
    m.add_argument("--runs", type=Path, required=True)

    pa = sub.add_parser("panel", help="have a model of another family grade a run's answers next to the rule judge")
    pa.add_argument("--run-dir", type=Path, required=True)
    pa.add_argument("--questions", type=Path, required=True)
    pa.add_argument("--harness", required=True, help="the agent that wrote the answers")
    pa.add_argument("--judge", required=True, help="the agent whose model grades them")
    _condition(pa)

    p = sub.add_parser("pack", help="pack a frozen corpus and record its release asset")
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="uncompressed .tar file outside the corpus")
    p.add_argument("--generator-commit", required=True, help="full commit hash used to generate the corpus")
    p.add_argument("--release-asset", required=True, help="download URL of the release asset")

    args = ap.parse_args(argv)
    if args.cmd == "gen":
        if args.difficulty == "structural" and args.render != "template":
            g.error("structural mode requires template rendering")
        replacing = args.out.exists() and any(args.out.iterdir())
        if replacing and not args.force:
            raise SystemExit(f"{args.out} is not empty; use a new directory or --force to replace it")
        try:
            rates = world.read_rates(args.rates) if args.rates is not None else None
            w = world.generate(args.seed, args.weeks, args.people, args.clients, args.projects, args.difficulty, rates,
                               args.size)
        except (OSError, ValueError) as e:
            g.error(str(e))
        if replacing:
            shutil.rmtree(args.out)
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
                           _checkpoints(args.checkpoints), args.timeout, args.resume, args.retries, args.retry_wait,
                           args.model))
    elif args.cmd == "ask":
        print(runner.ask(args.run_dir, args.questions, args.harness, args.jobs, args.timeout, args.limit,
                         args.retries, args.retry_wait, args.model, args.condition))
    elif args.cmd == "judge":
        print(judge.judge(args.run_dir, args.questions, args.harness, args.condition))
    elif args.cmd == "audit":
        print(audit.write_sheet(args.run_dir, args.questions, args.harness, seed=args.seed,
                                condition=args.condition))
    elif args.cmd == "health":
        print(health.health_run(args.run_dir, args.ledger))
    elif args.cmd == "report":
        print(report.report(args.run_dirs, args.out))
    elif args.cmd == "matrix":
        matrix.run(args.plan, args.corpora, args.runs)
    elif args.cmd == "panel":
        print(panel.judge(args.run_dir, args.questions, args.harness, args.judge, args.condition))
    elif args.cmd == "pack":
        print(manifest.pack(args.corpus, args.out, args.generator_commit, args.release_asset))
