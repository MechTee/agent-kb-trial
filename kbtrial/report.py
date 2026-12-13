"""Aggregate judged answers and health rows into a markdown report.

The pre-registered model (mixed-effects logistic regression) is fitted in the
analysis notebook; this report gives the descriptive numbers, bootstrap
intervals and paired exact McNemar tests that the notebook must reproduce.
"""

from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Dict, List

from . import audit as auditmod
from .questions import TYPES, check_recorded, load as load_questions


def _load(paths: List[Path], pattern: str) -> List[Dict]:
    rows = []
    for d in paths:
        for f in sorted(d.glob(pattern)):
            rows += [dict(json.loads(l), _dir=str(d.resolve())) for l in f.read_text().splitlines() if l.strip()]
    return rows


def _recover_wording(rows: List[Dict], runs: Dict[str, Dict]) -> None:
    """Only mixed reports need the original prompts to pair old grades with new ones."""
    modern = {r["corpus"] for r in rows if "question" in r}
    missing = defaultdict(list)
    for row in rows:
        if "question" not in row and row.get("corpus") in modern:
            missing[row["_dir"], row["corpus"]].append(row)

    for (directory, corpus), historical in missing.items():
        # judge records "<corpus>:seed<seed>:<question filename>", including subsets.
        name = corpus.rpartition(":")[2]
        if directory not in runs or ":" not in corpus or not name or Path(name).name != name:
            raise SystemExit(f"{directory}: cannot locate original questions for {corpus}; rejudge before combining runs")
        path = Path(runs[directory]["corpus"]) / name
        if not path.is_file():
            raise SystemExit(f"restore the original question file {path} before combining historical and new grades")
        questions = {q.id: q for q in load_questions(path)}
        check_recorded(questions, historical, Path(directory), path)
        for row in historical:
            q = questions[row["qid"]]
            if q.type != row["type"]:
                raise SystemExit(f"{path}: {q.id}: question type changed; restore the original question file")
            row["question"] = q.text


def _key(r: Dict) -> tuple:
    """Rewording can change a prompt without changing its corpus name or id."""
    return r.get("corpus", ""), r["qid"], r.get("checkpoint"), r.get("question")


CEILING = 0.95  # a full-context baseline this accurate leaves no room to rank arms on that corpus


def label(r: Dict) -> str:
    """A report row: the arm, plus the query condition when it is not the normal one ("W2 curated-only")."""
    cond = r.get("condition") or "tools"
    return r["arm"] if cond == "tools" else f"{r['arm']} {cond}"


def _ceiling_section(rows: List[Dict]) -> List[str]:
    """Whether the full-context baseline (all sources in the prompt, no tools) is at ceiling, per corpus."""
    fc = [r for r in rows if r.get("condition") == "full-context"]
    lines = ["", "## Full-context baseline", ""]
    if not fc:
        return lines + ["No full-context answers (`kbtrial ask --condition full-context` on a raw-dump run). Whether a "
                        "corpus can rank arms is unknown until it has them."]
    lines += [f"| Corpus | n | Accuracy | At ceiling (>= {CEILING:.2f}) | Fit to rank arms |", "| --- | --- | --- | --- | --- |"]
    for c in sorted({r.get("corpus", "") for r in fc}):
        rs = [r for r in fc if r.get("corpus", "") == c]
        acc = mean(1.0 if r["correct"] else 0.0 for r in rs)
        top = acc >= CEILING
        lines.append(f"| {c} | {len(rs)} | {acc:.3f} | {'yes' if top else 'no'} | "
                     f"{'no: the full-context baseline is at ceiling' if top else 'yes'} |")
    return lines + ["", "With every source in the prompt and no tools, a corpus the model answers at ceiling cannot show "
                        "what a knowledge-base structure adds; its arm rankings are not evidence."]


def bootstrap_ci(rows: List[Dict], n: int = 2000, seed: int = 0):
    """95% interval, resampling questions (clusters) so repeated runs are not treated as independent."""
    by_q = defaultdict(list)
    for r in rows:
        by_q[_key(r)].append(1.0 if r["correct"] else 0.0)
    qids = list(by_q)
    if not qids:
        return (float("nan"), float("nan"))
    rnd = random.Random(seed)
    stats = []
    for _ in range(n):
        sample = [by_q[rnd.choice(qids)] for _ in qids]
        stats.append(sum(sum(x) for x in sample) / sum(len(x) for x in sample))
    stats.sort()
    return stats[int(0.025 * n)], stats[int(0.975 * n) - 1]


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def _judge_section(rows: List[Dict], arms: List[str], sheet: List[Dict]) -> List[str]:
    """Rule and LLM judge side by side, their disagreements, and what the human audit found."""
    acc = lambda xs: f"{mean(1.0 if x else 0.0 for x in xs):.3f}" if xs else "n/a"  # noqa: E731
    overturned = lambda rs: sum(1 for r in rs if r["correct"] != r["correct_judge"])  # noqa: E731
    is_checked = lambda x: x.get("human") is not None  # noqa: E731
    lines = ["", "## Judge and audit", "",
             "| Arm | n | Rule accuracy | LLM accuracy | LLM-judged | Disagreements | Multi-value answers | Audit sampled | "
             "Audit checked | Verdicts overturned |", "| --- |" + " --- |" * 9]
    for a in arms:
        rs = [r for r in rows if label(r) == a]
        llm = [r["correct_llm"] for r in rs if r.get("correct_llm") is not None]
        au = [x for x in sheet if x.get("arm") and label(x) == a]
        n_checked = sum(1 for x in au if is_checked(x))
        # without an LLM verdict there is nothing to disagree with, and without a check nothing to overturn
        cells = [a, len(rs), acc([r["correct_rule"] for r in rs]), acc(llm), len(llm),
                 sum(1 for r in rs if r.get("disagree")) if llm else "n/a",
                 sum(1 for r in rs if r.get("multi_value")), len(au), n_checked, overturned(rs) if n_checked else "n/a"]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    n_llm = sum(1 for r in rows if r.get("correct_llm") is not None)
    checked = sum(1 for x in sheet if is_checked(x))
    lines += ["", f"LLM judge: {n_llm} of {len(rows)} answers" + ("." if n_llm else "; every verdict comes from the rule judge alone.")]
    if checked:
        n = overturned(rows)
        lines.append(f"Human audit: {checked} of {len(sheet)} sampled answers checked, {n} judge verdict{'' if n == 1 else 's'} "
                     "overturned. Checked verdicts replace the judge's in every table of this report.")
    else:
        lines.append("Human audit: not done" + (f" ({len(sheet)} sampled answers wait for a verdict)." if sheet else
                                                 " (no audit sheet; run `kbtrial audit`)."))
    stale = sum(1 for x in sheet if x.get("stale"))
    if stale:
        lines.append(f"{stale} audit verdict{'' if stale == 1 else 's'} ignored: the answer changed after it was checked. "
                     "Run `kbtrial audit` again and re-check.")
    lines.append("Sample: every rule/LLM disagreement plus a random 10% of graded answers. Multi-value answers name another "
                 "value of the same attribute; the rule judge passes them only when the gold value comes first. "
                 "LLM accuracy is over the LLM-judged answers only.")
    return lines


def report(run_dirs: List[Path], out: Path) -> Path:
    all_rows = _load(run_dirs, "judged-*.jsonl")
    rows = [r for r in all_rows if not r.get("error")]  # harness failures (usage limits, crashes) are not answers
    errors = defaultdict(int)
    for r in all_rows:
        if r.get("error"):
            errors[label(r)] += 1
    health = _load(run_dirs, "health.jsonl")
    metadata = {str(d.resolve()): json.loads((d / "run.json").read_text(encoding="utf-8"))
                for d in run_dirs if (d / "run.json").is_file()}
    _recover_wording(rows, metadata)
    # human audit: a checked verdict replaces the judge's
    sheet = auditmod.load(run_dirs)
    auditmod.apply(rows, sheet)
    arms = sorted({label(r) for r in rows})  # one row per arm and query condition
    runs = metadata.values()
    lines = ["# Trial report", "", f"Runs: {len(runs)}; judged answers: {len(rows)}; harness failures excluded: "
             f"{sum(errors.values())}" + (f" ({', '.join(f'{a} {n}' for a, n in sorted(errors.items()))})" if errors else ""), ""]
    if runs:
        corpora = set()
        for run in runs:
            name = Path(run["corpus"]).name
            checksum = run.get("corpus_sha256")
            if checksum:
                verification = ("frozen ingest verified at build" if run.get("snapshot_verified") is True
                                else "checksum checked before ingest; no verified snapshot")
                status = f"{verification} (SHA-256 `{checksum}`)"
            else:
                status = "not frozen" if "corpus_sha256" in run else "freeze status not recorded"
            corpora.add(f"- `{name}`: {status}")
        lines += ["## Corpora", "", *sorted(corpora), ""]

    lines += ["## Accuracy by arm", "", "| Arm | n | Accuracy | 95% CI | False abstain | Citation support | $/question | s/question |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for a in arms:
        rs = [r for r in rows if label(r) == a]
        acc = mean(1.0 if r["correct"] else 0.0 for r in rs)
        lo, hi = bootstrap_ci(rs)
        fa = mean(1.0 if r["false_abstain"] else 0.0 for r in rs)
        cs = [r["citation_support"] for r in rs if r.get("citation_support") is not None]
        costs = [r["usage"]["cost_usd"] for r in rs if r.get("usage") and r["usage"].get("cost_usd") is not None]
        secs = [r["seconds"] for r in rs if r.get("seconds") is not None]
        cells = [a, str(len(rs)), f"{acc:.3f}", f"{lo:.3f} to {hi:.3f}", f"{fa:.3f}",
                 f"{mean(cs):.3f}" if cs else "n/a", f"{mean(costs):.4f}" if costs else "n/a",
                 f"{mean(secs):.1f}" if secs else "n/a"]
        lines.append("| " + " | ".join(cells) + " |")

    lines += _ceiling_section(rows)
    lines += _judge_section(rows, arms, sheet)

    lines += ["", "## Accuracy by arm and question type", "", "| Arm | " + " | ".join(TYPES) + " |",
              "| --- |" + " --- |" * len(TYPES)]
    for a in arms:
        cells = []
        for t in TYPES:
            rs = [r for r in rows if label(r) == a and r["type"] == t]
            cells.append(f"{mean(1.0 if r['correct'] else 0.0 for r in rs):.2f} ({len(rs)})" if rs else "-")
        lines.append(f"| {a} | " + " | ".join(cells) + " |")

    # paired comparison on majority-correct per question
    maj: Dict[str, Dict[tuple, bool]] = defaultdict(dict)
    tmp = defaultdict(list)
    for r in rows:
        tmp[(label(r), _key(r))].append(r["correct"])
    for (a, q), v in tmp.items():
        maj[a][q] = sum(v) * 2 > len(v)
    lines += ["", "## Paired comparisons (exact McNemar, majority over runs, uncorrected)", "",
              "| Arm A | Arm B | shared questions | A only correct | B only correct | p |", "| --- | --- | --- | --- | --- | --- |"]
    for i, a in enumerate(arms):
        for b in arms[i + 1:]:
            shared = set(maj[a]) & set(maj[b])
            ba = sum(1 for q in shared if maj[a][q] and not maj[b][q])
            bb = sum(1 for q in shared if maj[b][q] and not maj[a][q])
            lines.append(f"| {a} | {b} | {len(shared)} | {ba} | {bb} | {mcnemar_exact(ba, bb):.4f} |")

    if health:
        keys = ["pages", "schema_violations_per_100", "misfiled_per_100", "broken_links", "one_way_links",
                "near_duplicates", "fact_recall_curated", "fact_recall_all"]
        lines += ["", "## Store health (mean over runs)", "", "| Arm | Week | " + " | ".join(keys) + " |",
                  "| --- | --- |" + " --- |" * len(keys)]
        groups = defaultdict(list)
        for h in health:
            groups[(h["arm"], h["week"])].append(h)
        for (a, w), hs in sorted(groups.items()):
            vals = []
            for k in keys:
                xs = [h[k] for h in hs if h.get(k) is not None]
                vals.append(f"{mean(xs):.2f}" if xs else "-")
            lines.append(f"| {a} | {w} | " + " | ".join(vals) + " |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
