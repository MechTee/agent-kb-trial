# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy==2.3.5", "scipy==1.16.3"]
# ///
"""The preregistered analysis. Reads graded answers, writes every number that the paper and the article use.

    python3 -m kbtrial.grade runs/main
    uv run analysis/analyze.py runs/main --out analysis/results.json

An answer that never came (timeouts and errors after all retries) is wrong. An arm that is not complete in at least three
worlds for every agent of a test is unfinished and leaves it. After that a world counts only if every remaining arm is complete
in it for these agents, so all arms answer exactly the same questions of an agent.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kbtrial import coverage, layouts, lexicon, questions  # noqa: E402
from kbtrial.matrix import sample  # noqa: E402
from kbtrial.runner import NOT_IN_ORACLE  # noqa: E402

CURATED = ["M1", "T1", "W1", "W2", "O1", "I1"]
PACKAGES = ["R0", "R2", "C1", *CURATED]
LAYOUTS = ["L1", "L2", "L3", "L4", "L5"]
AGENTS = ["haiku", "luna"]
READER = {"luna-api": "luna", "luna-sub": "luna"}  # the harnesses that answer for this agent, see benchmark/plan.json
TESTED = ["luna"]  # part B: Haiku's builds ended early (tenth amendment), its answers are described without tests
# Question types with at least ten questions at every checkpoint; the others cannot show what changes over time.
STEADY = ["abstention", "aggregation", "multi_hop", "provenance", "set", "single"]
LOOKUP = ["single", "provenance", "abstention"]  # one statement (or none) settles it; every other type combines several


def load(runs: Path) -> list:
    """One dict per answer, with its world, arm, agent and condition."""
    rows = []
    for judged in sorted(runs.glob("*/judged-*.jsonl")):
        meta = json.loads((judged.parent / "run.json").read_text(encoding="utf-8"))
        lines = lambda path: map(json.loads, path.read_text(encoding="utf-8").splitlines())
        second = {v["qid"]: v for judge in ("haiku", "luna") for p in [judged.with_name(f"panel-{judged.stem[len('judged-'):]}-{judge}.jsonl")]
                  if p.exists() for v in lines(p)}
        answers, verdicts = {}, {}
        for path, first in ((judged.with_name(judged.name.replace("judged-", "answers-")), answers), (judged, verdicts)):
            for r in lines(path):
                first.setdefault(r["qid"], r)  # if two processes asked the same question, the first answer counts
        for qid, j in verdicts.items():
            a = answers[qid]
            use = a.get("usage") or {}
            rows.append({"world": Path(meta["corpus"]).name, "arm": meta["arm"], "agent": READER.get(a["harness"], a["harness"]), "reader": a["harness"], "builder": meta["harness"],
                         "condition": a["condition"], "qid": a["qid"], "type": a["type"], "answer": str(a["answer"]), "week": a["checkpoint"],
                         "correct": bool(j["correct"]) and not a["error"], "error": a["error"], "cost": use.get("cost_usd") or 0.0,
                         "tokens": (use.get("input_tokens") or 0) + (use.get("output_tokens") or 0), "calls": use.get("tool_calls") or 0,
                         "run": judged.parent.name, "verdict": j, "second": second.get(a["qid"])})
    return rows


def planned(rows: list, plan: dict, corpora: Path, follow_up: bool = False) -> tuple:
    """The answers that the plan asks for, and how many of them are missing per arm. A sample was made smaller while it was being asked (eighth amendment)."""
    wanted = defaultdict(set)
    for block in plan["blocks"]:
        if bool(block.get("follow_up")) != follow_up:
            continue
        for world in block["corpora"]:
            asked = questions.load(corpora / world / "questions.jsonl")
            reader = block.get("reader", block["agent"])
            like = block.get("same_questions_as", {}).get(world, world)
            for week in block["checkpoints"]:
                for condition in block.get("conditions", ["tools"]):
                    fit = [q for q in asked if condition != "oracle" or q.type not in NOT_IN_ORACLE]
                    ids = {q.id for _, q in sample(fit, like, week, block.get("questions_per_checkpoint"))}
                    for arm in block["arms"]:
                        wanted[world, arm, reader, condition] |= ids
    place = lambda r: (r["world"], r["arm"], r["reader"], r["condition"])
    kept = [r | {"planned": wanted[place(r)]} for r in rows if r["qid"] in wanted.get(place(r), ())]
    there = defaultdict(set)
    for r in kept:
        there[place(r)].add(r["qid"])
    return kept, {" ".join(k): len(ids - there[k]) for k, ids in wanted.items() if ids - there[k]}


class Table:
    """Answers of one part of the study, limited to finished arms and then to complete worlds."""

    def __init__(self, rows, arms, condition, prefix, agents=AGENTS, min_worlds=3):
        self.agents = agents
        cells = defaultdict(dict)
        for r in rows:
            if r["arm"] in arms and r["condition"] == condition and r["world"].startswith(prefix) and r["agent"] in agents:
                cell = cells[r["world"], r["agent"], r["arm"]]
                if r["qid"] in cell:
                    raise ValueError(f"two answers to {r['qid']} in {r['run']}")
                cell[r["qid"]] = r
        worlds = sorted({w for w, _, _ in cells})
        # What the plan asks for, so that a question that no arm has answered counts as missing.
        asked = {(w, g): set().union(*(r.get("planned") or {r["qid"]} for a in arms for r in cells.get((w, g, a), {}).values())) for w in worlds for g in agents}
        done = {(w, a) for w in worlds for a in arms if all(asked[w, g] and set(cells.get((w, g, a), ())) == asked[w, g] for g in agents)}
        self.arms = [a for a in arms if sum((w, a) in done for w in worlds) >= min_worlds]
        self.unfinished = [a for a in arms if a not in self.arms]
        self.worlds = [w for w in worlds if self.arms and all((w, a) in done for a in self.arms)]
        self.cells = cells

    def mean(self, value, keep=lambda r: True, agent=None) -> np.ndarray:
        """`value` per world and arm, averaged over the agents (or for one of them)."""
        agents = [agent] if agent else self.agents
        return np.array([[np.mean([np.mean([value(r) for r in self.cells[w, g, a].values() if keep(r)]) for g in agents])
                          for a in self.arms] for w in self.worlds])

    def weights(self, plus, minus) -> np.ndarray:
        """Mean of the arms in `plus` minus mean of the arms in `minus`."""
        plus, minus = ([a for a in side if a in self.arms] for side in (plus, minus))
        return np.array([(a in plus) / len(plus) - (a in minus) / len(minus) for a in self.arms])


def correct(r):
    return 100.0 * r["correct"]


def dollars(r):
    return 1000.0 * r["cost"]  # per 1,000 questions


def summary(t: Table) -> dict:
    out = {"worlds": t.worlds, "unfinished": t.unfinished, "questions": sum(len(t.cells[w, g, a]) for w in t.worlds for g in t.agents for a in t.arms), "arms": {}}
    accuracy, cost = t.mean(correct), t.mean(dollars)
    for i, a in enumerate(t.arms):
        rows = [r for w in t.worlds for g in t.agents for r in t.cells[w, g, a].values()]
        out["arms"][a] = {
            "accuracy": accuracy[:, i].mean(), "by_world": dict(zip(t.worlds, accuracy[:, i].tolist())), "cost_per_1000": cost[:, i].mean(),
            "tokens": float(np.mean([r["tokens"] for r in rows])), "calls": float(np.mean([r["calls"] for r in rows])),
            "failed": sum(bool(r["error"]) for r in rows),
            "wrong_costs_more": 100 * float(np.mean([dollars(r) for r in rows if not r["correct"]] or [np.nan]) / np.mean([dollars(r) for r in rows if r["correct"]]) - 1),
            "by_agent": {g: {"accuracy": t.mean(correct, agent=g)[:, i].mean(), "cost_per_1000": t.mean(dollars, agent=g)[:, i].mean()} for g in t.agents},
            "by_week": {w: t.mean(correct, lambda r, w=w: r["week"] == w)[:, i].mean() for w in sorted({r["week"] for r in rows})},
            "by_type": {k: t.mean(correct, lambda r, k=k: r["type"] == k)[:, i].mean() for k in sorted({r["type"] for r in rows})},
            "false_abstentions": {k: 100 * float(np.mean([r["verdict"]["false_abstain"] for r in rows if k in ("all", str(r["week"]))]))
                                  for k in ("all", *map(str, sorted({r["week"] for r in rows})))}}
    return out


def part_a(rows, prefix="f") -> dict:
    t = Table(rows, LAYOUTS, "curated-only", prefix)
    if len(t.worlds) < 2:
        return {"worlds": t.worlds}
    pairs = lambda y: {f"{a}-{b}": r for (a, b), r in stats.all_pairs(y, t.arms).items()}
    return {**summary(t), "A1_accuracy_pairs": pairs(t.mean(correct)),
            "A2_log_cost_pairs": pairs(np.log(t.mean(dollars)))}


def part_b(rows, prefix="b", agents=AGENTS) -> dict:
    t = Table(rows, [*PACKAGES, "L1"], "tools", prefix, agents)
    if len(t.worlds) < 2 or not {"R0", "L1"} <= set(t.arms) or not set(t.arms) & set(CURATED):  # still being asked
        return {"worlds": t.worlds, "unfinished": t.unfinished}
    accuracy, cost = t.mean(correct), np.log(t.mean(dollars))
    test = lambda y, plus, minus, **kw: stats.contrast(y, t.weights(plus, minus), **kw)
    packages = [a for a in PACKAGES if a in t.arms]
    own = [t.arms.index(a) for a in packages]
    count = lambda w, week: sum(r["week"] == week for r in t.cells[w, t.agents[0], "R0"].values())
    out = {**summary(t), "asked": {w: {str(week): count(w, week) for week in (4, 12, 26)} for w in t.worlds}, "B1_curated_vs_raw": test(accuracy, CURATED, ["R0"]),
           "B2_each_vs_raw": stats.versus(accuracy[:, own], packages, "R0"),
           "B3_pairs": {f"{a}-{b}": r for (a, b), r in stats.all_pairs(accuracy[:, own], packages).items()}}
    # Not planned: how much of this hangs on the pooled error, on one arm, or on the two designs that are the authors' own?
    out["sensitivity"] = {"each_vs_raw_own_scatter": stats.paired(accuracy[:, own], packages, "R0"),
                          "curated_without_W1": test(accuracy, [a for a in CURATED if a != "W1"], ["R0"]),
                          "curated_without_M1_and_W2": test(accuracy, [a for a in CURATED if a not in ("M1", "W2")], ["R0"])}
    spent = lambda arms: float(np.mean([out["arms"][a]["cost_per_1000"] for a in arms if a in out["arms"]]))
    out["mean_cost_per_1000"] = {"raw": spent(["R0"]), "curated": spent(CURATED), "curated_without_W1": spent([a for a in CURATED if a != "W1"])}
    # B4: cheaper and not worse. Both one-sided tests have to pass, so the larger p value counts.
    cheaper, worse = test(cost, CURATED, ["R0"]), test(accuracy, CURATED, ["R0"])
    from scipy.stats import t as student
    p_cost = float(student.cdf(cheaper["estimate"] / cheaper["se"], cheaper["df"]))
    p_not_worse = float(student.sf((worse["estimate"] + 3) / worse["se"], worse["df"]))
    out["B4_cheaper_and_not_worse"] = {"cost_ratio": float(np.exp(cheaper["estimate"])), "low": float(np.exp(cheaper["low"])),
                                       "high": float(np.exp(cheaper["high"])), "p_cost": p_cost, "p_not_worse": p_not_worse, "p": max(p_cost, p_not_worse)}
    out["B5_perfect_vs_curated"] = test(accuracy, ["L1"], CURATED)
    steady = lambda week: np.mean([t.mean(correct, lambda r, k=k: r["week"] == week and r["type"] == k) for k in STEADY], axis=0)
    last = max(r["week"] for w in t.worlds for g in t.agents for r in t.cells[w, g, "R0"].values())
    out["B6_erosion"] = test(steady(last) - steady(4), CURATED, ["R0"])
    out["B7_combining_vs_lookup"] = test(t.mean(correct, lambda r: r["type"] not in LOOKUP) - t.mean(correct, lambda r: r["type"] in LOOKUP), CURATED, ["R0"])
    secondary = ["B4_cheaper_and_not_worse", "B5_perfect_vs_curated", "B6_erosion", "B7_combining_vs_lookup"]
    for name, p in zip(secondary, stats.holm([out[k]["p"] for k in secondary])):
        out[name]["p_holm"] = p
    out["per_agent"] = {g: stats.versus(t.mean(correct, agent=g)[:, own], packages, "R0") for g in t.agents}
    out["question_bootstrap"] = {a: stats.question_bootstrap(
        [[correct(t.cells[w, g, a][q]) - correct(t.cells[w, g, "R0"][q]) for g in t.agents for q in sorted(t.cells[w, g, a])] for w in t.worlds])
        for a in t.arms if a != "R0"}
    alone = Table(rows, CURATED, "curated-only", prefix, agents, min_worlds=2)
    if alone.worlds:
        same = [w for w in alone.worlds if w in t.worlds]
        out["curated_only"] = {"worlds": same, "arms": {}}
        for a in alone.arms:
            there = [(r, t.cells[w, g, a][q], t.cells[w, g, "R0"][q]) for w in same for g in agents for q, r in alone.cells[w, g, a].items() if q in t.cells.get((w, g, a), ())]
            means = lambda some: dict(zip(("store_only", "store_and_raw", "raw_only"), np.mean([[correct(r) for r in case] for case in some], axis=0).tolist())) | {"n": len(some)}
            # A few answers came over the API while their twins came over the subscription (amendment of item 21).
            out["curated_only"]["arms"][a] = means(there) | {"same_access": means([case for case in there if case[0]["reader"] == case[1]["reader"]])}
    return out


def beside(rows) -> dict:
    """Part B for both agents on the same questions in the same worlds, at the checkpoints that both reached. Described, not tested."""
    out = {g: {} for g in AGENTS}
    for week in (4, 12):
        mine = [r | {"planned": None} for r in rows if r["week"] == week and r["condition"] == "tools" and r["world"].startswith("b")]
        both = set.intersection(*({(r["world"], r["qid"]) for r in mine if r["agent"] == g and r["arm"] == "R0"} for g in AGENTS))
        for agent in AGENTS:  # Haiku first: it finished fewer worlds, and Luna is shown for those
            t = Table([r for r in mine if (r["world"], r["qid"]) in both], [*PACKAGES, "L1"], "tools", "b", [agent])
            if not t.worlds:
                break
            both = {k for k in both if k[0] in t.worlds}
            accuracy = t.mean(correct)
            raw = accuracy[:, t.arms.index("R0")]
            out[agent][str(week)] = {"worlds": t.worlds, "arms": {a: {"accuracy": accuracy[:, i].mean(), "vs_raw": (accuracy[:, i] - raw).mean(), "vs_raw_by_world": (accuracy[:, i] - raw).tolist(),
                                                                     "n": sum(len(t.cells[w, agent, a]) for w in t.worlds)} for i, a in enumerate(t.arms)}}
    return out


def judges(rows) -> dict:
    """Agreement of the rule judge with the judge of the other family, per arm and overall, and every contradiction."""
    seen = [r for r in rows if r["second"] and not r["error"]]
    share = lambda rs: {"n": len(rs), "agree": 100 * float(np.mean([r["correct"] == r["second"]["correct"] for r in rs]))}
    return {"all": share(seen), "not_graded_twice": sum(not r["second"] for r in rows), "by_arm": {a: share([r for r in seen if r["arm"] == a]) for a in sorted({r["arm"] for r in seen})},
            "contradictions": [{"run": r["run"], "agent": r["agent"], "condition": r["condition"], "qid": r["qid"], "rule": r["correct"],
                                "reason": r["second"]["reason"]} for r in seen if r["correct"] != r["second"]["correct"]]}


def stores(runs: Path) -> dict:
    """Per built store: what the build cost, how it went and what the store states at each checkpoint."""
    out = {}
    for meta_file in sorted(runs.glob("*/run.json")):
        run, meta = meta_file.parent, json.loads(meta_file.read_text(encoding="utf-8"))
        logs = [json.loads(f.read_text(encoding="utf-8")) | {"week": int(f.stem.split("-")[1][1:]), "file": f.stem} for f in sorted(run.glob("logs/ingest-w*.json"))]
        if not logs:
            continue
        measured = run / "stores.json"
        weeks = {}
        for r in logs:
            weeks.setdefault(r["week"], []).append(r)
        out[run.name] = {"world": Path(meta["corpus"]).name, "arm": meta["arm"], "agent": meta["harness"], "weeks": len(weeks),
                         "cost": sum((r.get("usage") or {}).get("cost_usd") or 0 for r in logs), "minutes": sum(r.get("seconds") or 0 for r in logs) / 60,
                         "turns": len(logs), "unfinished_weeks": sum(not any(r.get("complete", True) for r in w) for w in weeks.values()),
                         "checkpoints": {tag: {k: c[k] for k in ("all", "properties", "items", "words", "files", "split", "read", "statements", "decoys") if k in c} for tag, c in
                                         (json.loads(measured.read_text(encoding="utf-8")) if measured.exists() else {}).items()}}
    return out


def corrected(c: dict) -> float:
    """The share of facts that a store states, if the text search errs with missing facts as often as with values that a subject never had."""
    total = 0.0
    for kind, d in c["decoys"].items():
        wrong = d["found"] / d["n"]
        total += c[kind]["n"] * (c[kind]["stated"] - wrong) / (1 - wrong)
    return total / c["all"]["n"]


def packages(built: dict, part: dict, rows: list) -> dict:
    """Per curated package and agent: what its stores state, what a week costs and, for finished builds, when they have paid for themselves."""
    asked = defaultdict(set)
    for r in rows:
        if r["condition"] == "tools":
            asked[r["run"], r["reader"], f"cp-{r['week']:02d}"].add(r["qid"])
    out = {}
    for arm in CURATED + ["C1"]:
        for agent in AGENTS:
            names = [n for n, s in built.items() if s["arm"] == arm and s["agent"] == agent and s["world"].startswith("b")]
            mine = [built[n] for n in names]
            if not mine:
                continue
            weeks = sum(s["weeks"] for s in mine)
            states = {}
            for tag in ("cp-04", "cp-12", "cp-26"):
                there = [s["checkpoints"][tag] for s in mine if tag in s["checkpoints"]]
                opened = [len(ids & set(v["originals"])) / len(ids) for n in names for reader, v in built[n]["checkpoints"].get(tag, {"read": {}})["read"].items()
                          for ids in [asked.get((n, reader, tag))] if ids]
                if len(there) >= 3:
                    states[tag] = {k: float(np.mean([c["all"][k] for c in there])) for k in ("stated", "stale", "missing")} | {f"{kind}_stated": float(np.mean([c[kind]["stated"] for c in there])) for kind in ("properties", "items")} \
                        | {k: float(np.mean([c[k] for c in there])) for k in ("words", "files")} | {"split": [len(c["split"]) for c in there], "stores": len(there), "opened": float(np.mean(opened)) if opened else None,
                                                                                                 "decoys": {k: float(np.mean([c["decoys"][k]["found"] / c["decoys"][k]["n"] for c in there])) for k in ("properties", "items")},
                                                                                                 "corrected": float(np.mean([corrected(c) for c in there]))}
            row = out[f"{arm} {agent}"] = {"weeks": weeks, "cost_per_week": sum(s["cost"] for s in mine) / weeks, "turns": sum(s["turns"] for s in mine) / weeks,
                                           "unfinished_weeks": sum(s["unfinished_weeks"] for s in mine), "states": states}
            if arm in part["arms"] and agent in part["arms"][arm]["by_agent"] and all(s["weeks"] == 26 for s in mine):
                cost = float(np.mean([s["cost"] for s in mine]))
                saved = part["arms"]["R0"]["by_agent"][agent]["cost_per_1000"] - part["arms"][arm]["by_agent"][agent]["cost_per_1000"]
                row.update(build_cost=cost, saved_per_1000=saved, break_even_questions=1000 * cost / saved if saved > 0 else None)
    return out


def told(built: dict) -> dict:
    """Follow-up experiment (item 19): what a store states after week 4 without and with the sentence that names what to record."""
    pairs = {"T1": ("T1", "T1n"), "W1": ("W1", "W1n"), "W2": ("W2", "W2n"), "O1": ("O1", "O1n"), "M1": ("M1g", "M1")}
    share = lambda world, arm, kind: 100 * built[f"{world}-{arm}-luna"]["checkpoints"]["cp-04"][kind]["stated"]
    worlds = [w for w in ("b2-M", "b3-M", "b4-M", "b5-M")
              if all("cp-04" in built.get(f"{w}-{a}-luna", {}).get("checkpoints", {}) for pair in pairs.values() for a in pair)]
    if len(worlds) < 2:
        return {"worlds": worlds}
    out = {"worlds": worlds}
    for kind in ("all", "properties", "items"):
        y = {arm: np.array([[share(w, a, kind) for a in pair] for w in worlds]) for arm, pair in pairs.items()}
        out[kind] = {"arms": {arm: {"without": v[:, 0].mean(), "with": v[:, 1].mean(), "gain_by_world": (v[:, 1] - v[:, 0]).tolist()} for arm, v in y.items()},
                     "added": stats.contrast(np.mean([v for arm, v in y.items() if arm != "M1"], axis=0), np.array([-1.0, 1.0])),
                     "removed": stats.contrast(y["M1"], np.array([1.0, -1.0]))}
    four = [out[kind][change] for kind in ("all", "items") for change in ("added", "removed")]
    for r, p in zip(four, stats.holm([r["p"] for r in four])):
        r["p_holm"] = p
    return out


def told_answers(rows) -> dict:
    """The same experiment, second outcome (item 20): right answers in week 4, all over the API key. In b4 and b5 the main runs used a subscription."""
    pairs = {"T1": ("T1", "T1n"), "W1": ("W1", "W1n"), "W2": ("W2", "W2n"), "O1": ("O1", "O1n"), "M1": ("M1g", "M1")}
    cells = defaultdict(dict)
    for r in rows:
        if r["condition"] == "tools" and r["week"] == 4 and r["world"].startswith("b") and r["agent"] == "luna":
            cells[r["world"], r["arm"], r["reader"]][r["qid"]] = correct(r)
    worlds = ("b2-M", "b3-M", "b4-M", "b5-M")
    sets = {w: [set(cells.get((w, a, "luna-api"), ())) for pair in pairs.values() for a in pair] for w in worlds}
    asked = {w: s[0] for w, s in sets.items()}
    out = {}
    if all(s[0] and all(x == s[0] for x in s) for s in sets.values()):  # every store has answered every question
        y = {arm: np.array([[np.mean([cells[w, a, "luna-api"][q] for q in asked[w]]) for a in pair] for w in worlds]) for arm, pair in pairs.items()}
        out = {"questions": sum(map(len, asked.values())),
               "arms": {arm: {"without": v[:, 0].mean(), "with": v[:, 1].mean(), "gain_by_world": (v[:, 1] - v[:, 0]).tolist()} for arm, v in y.items()},
               "added": stats.contrast(np.mean([v for arm, v in y.items() if arm != "M1"], axis=0), np.array([-1.0, 1.0])),
               "removed": stats.contrast(y["M1"], np.array([1.0, -1.0]))}
    both = [(cells[w, a, "luna-sub"][q], right) for (w, a, reader), v in cells.items() if reader == "luna-api" for q, right in v.items() if q in cells.get((w, a, "luna-sub"), ())]
    if both:
        out["access"] = {"n": len(both), "subscription": float(np.mean([s for s, _ in both])), "key": float(np.mean([k for _, k in both])), "same": 100 * float(np.mean([s == k for s, k in both]))}
    return out


def size_curve(rows) -> dict:
    """Raw files and search on the same two seeds and the same questions at three sizes of the document pile."""
    seeds, arms = ({"S": "s2-S", "M": "b2-M", "L": "s2-L"}, {"S": "s3-S", "M": "b3-M", "L": "s3-L"}), ("R0", "R2")
    cells = defaultdict(dict)
    for r in rows:
        if r["condition"] == "tools" and r["agent"] in TESTED:
            cells[r["world"], r["arm"]][r["qid"]] = r
    same = [sorted(set.intersection(*(set(cells.get((w, a), ())) for w in seed.values() for a in arms))) for seed in seeds]
    if not all(same):
        return {}
    values = lambda arm, size, value=correct: [[value(cells[seed[size], arm][q]) for q in qs] for seed, qs in zip(seeds, same)]
    mean = lambda per_seed: float(np.mean([np.mean(v) for v in per_seed]))

    def gap(one, other):  # both sides answer the same questions; the interval is about these questions, not about other companies
        diff = [np.subtract(x, y).tolist() for x, y in zip(one, other)]
        low, high = stats.question_bootstrap(diff)
        return {"estimate": mean(diff), "low": low, "high": high}

    return {"agents": TESTED, "n": sum(map(len, same)),
            "arms": {a: {s: {"accuracy": mean(values(a, s)), "cost_per_1000": mean(values(a, s, dollars)), "tokens": mean(values(a, s, lambda r: r["tokens"])),
                             "n": sum(map(len, same))} for s in "SML"} for a in arms},
            "search_minus_raw": {s: gap(values("R2", s), values("R0", s)) for s in "SML"},
            "large_minus_small": {a: gap(values(a, "L"), values(a, "S")) for a in arms}}


def within_question(cases: list, draws: int = 4000) -> dict:
    """What a stated value is worth with question and package held fixed: least squares inside each question, with a column per package.

    A hard question is hard for every store and drops out, and so does a package that is better throughout. The interval resamples questions.
    """
    arms = sorted({c["arm"] for c in cases})[1:]
    by_question = defaultdict(list)
    for c in cases:
        by_question[c["world"], c["qid"]].append([c["right"], c["stated"], *(c["arm"] == a for a in arms)])
    centred = [m - m.mean(axis=0) for m in (np.array(v, float) for v in by_question.values())]
    left, right = np.array([m[:, 1:].T @ m[:, 1:] for m in centred]), np.array([m[:, 1:].T @ m[:, 0] for m in centred])
    worth = lambda times: float(np.linalg.lstsq(np.tensordot(times, left, 1), times @ right, rcond=None)[0][0])
    rng = np.random.default_rng(1)
    low, high = np.percentile([worth(np.bincount(rng.integers(0, len(centred), len(centred)), minlength=len(centred)).astype(float)) for _ in range(draws)], [2.5, 97.5])
    return {"estimate": worth(np.ones(len(centred))), "low": float(low), "high": float(high), "both_kinds": sum(m[:, 1].any() for m in centred), "questions": len(centred)}


def asked_facts(rows, built: dict, corpora: Path) -> dict:
    """Exploratory: answers to questions about one current value, split by whether the store states that value.

    All documents were at hand. The answers with nothing but the raw files, to the same questions, show how hard these questions are.
    """
    cells = {(r["world"], r["arm"], r["qid"]): r for r in rows if r["condition"] == "tools" and r["agent"] in TESTED and r["world"].startswith("b")}
    cases = []
    for world in sorted({w for w, _, _ in cells}):
        known = {}
        for q in questions.load(corpora / world / "questions.jsonl"):
            raw = cells.get((world, "R0", q.id))
            if not raw:
                continue
            if q.checkpoint not in known:
                known[q.checkpoint] = layouts.Known(corpora / world, q.checkpoint)
            fact = coverage.asked(q, known[q.checkpoint])
            for arm in CURATED if fact else ():
                r = cells.get((world, arm, q.id))
                store = built.get(f"{world}-{arm}-{r['builder']}", {}).get("checkpoints", {}).get(f"cp-{q.checkpoint:02d}") if r else None
                if store:
                    cases.append({"world": world, "qid": q.id, "arm": arm, "stated": store["statements"][fact] == "stated", "right": correct(r), "raw": correct(raw),
                                  "opened": 100.0 * (q.id in store["read"][r["reader"]]["originals"]), "not_recorded": 100.0 * r["verdict"]["false_abstain"]})
    if not cases:
        return {}
    others = [c for c in cases if c["arm"] != "W1"]
    share = lambda some: {"n": len(some)} | {k: float(np.mean([c[k] for c in some])) for k in ("right", "raw", "opened", "not_recorded") if some}
    halves = lambda some: {"stated": share([c for c in some if c["stated"]]), "not_stated": share([c for c in some if not c["stated"]])}
    gain = lambda world, stated: np.mean([c["right"] - c["raw"] for c in cases if c["world"] == world and c["stated"] == stated])
    y = np.array([[gain(w, False), gain(w, True)] for w in sorted({c["world"] for c in cases})])
    silent = [c for c in cases if not c["stated"]]
    return {"n": len(cases), "questions": len({(c["world"], c["qid"]) for c in cases}), "all": halves(cases), "without_W1": halves(others),
            "within_question": within_question(cases), "within_question_without_W1": within_question(others), "arms": {a: halves([c for c in cases if c["arm"] == a]) for a in CURATED},
            "not_stated_and_opened": share([c for c in silent if c["opened"]]), "not_stated_not_opened": share([c for c in silent if not c["opened"]]),
            "gain_by_world": y.tolist(), "difference": stats.contrast(y, [-1, 1])}


def again(r) -> float:
    """The verdict of the second judge, or the first one if it has not graded this answer."""
    return 100.0 * r["second"]["correct"] if r["second"] and not r["error"] else correct(r)


def question_interval(cases: list, plus: str, minus: str, draws: int) -> dict:
    """Mean difference over the answers. The interval resamples questions inside each world and keeps all answers to a question together."""
    names = sorted({c["question"] for c in cases})
    place = {q: i for i, q in enumerate(names)}
    total, n = np.zeros(len(names)), np.zeros(len(names))
    for c in cases:
        total[place[c["question"]]] += c[plus] - c[minus]
        n[place[c["question"]]] += 1
    rng = np.random.default_rng(1)
    strata = [np.array([i for i, q in enumerate(names) if q[0] == w]) for w in sorted({q[0] for q in names})]
    picks = [np.concatenate([rng.choice(s, len(s)) for s in strata]) for _ in range(draws)]
    low, high = np.percentile([total[i].sum() / n[i].sum() for i in picks], [2.5, 97.5])
    return {"estimate": float(total.sum() / n.sum()), "low": float(low), "high": float(high)}


def taken_out(rows, built: dict, corpora: Path, root: Path, draws: int = 4000) -> dict:
    """The same questions to the same stores: as they were, without the facts asked for (item 30), and without their earlier values, too (`history`, item 33).

    `wrong` says what the wrong answers after the first cut give instead. `left` holds the cases in which that cut left an outdated value of the fact in the store.
    """
    key = lambda r: (r["run"], r["reader"], r["qid"])
    main = {key(r): r for r in rows if r["condition"] == "tools"}
    raw = {(r["world"], r["reader"], r["qid"]): r for r in rows if r["condition"] == "tools" and r["arm"] == "R0"}
    second_root = root.with_name(root.name + "-history")
    changed, both = ({key(r): r for r in load(path)} for path in (root, second_root))
    if not changed:
        return {}
    wanted = lambda path: sum(len(c["questions"]) for f in path.glob("*/knockout.json") for c in json.loads(f.read_text(encoding="utf-8")).values())
    after = {path: {f.parent.name: json.loads(f.read_text(encoding="utf-8")) for f in path.glob("*/stores.json")} for path in (root, second_root)}
    facts, earlier = {}, {}
    for world in {r["world"] for r in changed.values()}:
        ids = {r["qid"] for r in changed.values() if r["world"] == world}
        for q in questions.load(corpora / world / "questions.jsonl"):
            if q.id in ids:
                known = layouts.Known(corpora / world, q.checkpoint)
                facts[world, q.id] = fact = coverage.asked(q, known)
                held = [coverage._value(v) for page, what, v, *_ in known.rows if coverage._label(page, what) == fact]
                earlier[world, q.id] = {form.lower() for v in set(held) - {held[-1]} for form in (v, *lexicon.aliases(v))}
    cases, wrong = [], Counter()
    for (run, reader, qid), r in changed.items():
        question, tag = (r["world"], qid), f"cp-{r['week']:02d}"
        said = None if r["correct"] else "not_recorded" if r["verdict"]["false_abstain"] else "earlier_value" if any(v in r["answer"].lower() for v in earlier[question]) else "other"
        wrong.update([said] if said else [])
        old, last = main[run, reader, qid], both.get((run, reader, qid))
        cases.append({"arm": r["arm"], "question": question, "changed": bool(earlier[question]), "stated": correct(old), "deleted": correct(r), "raw": correct(raw[r["world"], reader, qid]),
                      "opened_stated": 100.0 * (qid in built[run]["checkpoints"][tag]["read"][reader]["originals"]), "opened_deleted": 100.0 * (qid in after[root][run][tag]["read"][reader]["originals"]),
                      "repeats": 100.0 * (said == "earlier_value"), "left": after[root][run][tag]["statements"][facts[question]] == "stale", "second_stated": again(old), "second_deleted": again(r)}
                     | ({"neither": correct(last), "second_neither": again(last), "gone": after[second_root][run][tag]["statements"][facts[question]] == "missing"} if last else {}))

    def share(some, *more):
        return {"n": len(some)} | {k: float(np.mean([c[k] for c in some])) for k in ("stated", "deleted", "raw", "opened_stated", "opened_deleted", "repeats", *more)}

    def lost(before: dict, now: dict) -> Counter:  # other facts on the deleted lines
        names = defaultdict(set)
        for (run, _, qid), r in changed.items():
            names[run, f"cp-{r['week']:02d}"].add(facts[r["world"], qid])
        return Counter("kept" if now[run][tag]["statements"][k] == "stated" else "lost" for run in now for tag in now[run] for k, v in before[run][tag]["statements"].items()
                       if v == "stated" and k not in names[run, tag])

    by_arm = lambda some, *more: {a: share([c for c in some if c["arm"] == a], *more) for a in CURATED if any(c["arm"] == a for c in some)}
    difference = lambda some, plus, minus: question_interval(some, plus, minus, draws)
    out = {"questions": len({c["question"] for c in cases}), "worlds": len({c["question"][0] for c in cases}), "raw_per_question": float(np.mean(list({c["question"]: c["raw"] for c in cases}.values()))),
           "missing": wanted(root) - len(cases), **share(cases), "other_facts": lost({run: s["checkpoints"] for run, s in built.items()}, after[root]), "wrong": wrong,
           "opened": share([c for c in cases if c["opened_deleted"]]), "not_opened": share([c for c in cases if not c["opened_deleted"]]), "changed_before": share([c for c in cases if c["changed"]]),
           "first_value": share([c for c in cases if not c["changed"]]), "loss": difference(cases, "stated", "deleted"), "deleted_vs_raw": difference(cases, "deleted", "raw"),
           "second_judge_loss": difference(cases, "second_stated", "second_deleted"), "arms": by_arm(cases)}
    again_asked = [c for c in cases if "neither" in c]
    if again_asked:
        split = {name: [c for c in again_asked if c["left"] == left] for name, left in (("left", True), ("none_left", False))}
        out["history"] = {"questions": len({c["question"] for c in again_asked}), "missing": wanted(second_root) - len(again_asked), **share(again_asked, "neither"), "other_facts": lost(after[root], after[second_root]),
                          "gain": difference(again_asked, "neither", "deleted"), "neither_vs_raw": difference(again_asked, "neither", "raw"), "second_judge_gain": difference(again_asked, "second_neither", "second_deleted"),
                          "still_there": sum(not c["gone"] for c in again_asked)} | {
                          name: share(some, "neither") | {"questions": len({c["question"] for c in some}), "gain": difference(some, "neither", "deleted"), "arms": by_arm(some, "neither")} for name, some in split.items()}
    return out


def codenames(rows, built: dict, corpora: Path) -> dict:
    """Exploratory: questions that name a project by its codename or by its name, for stores with and without second records under the codename.

    I1 built them for nearly every project in three worlds; elsewhere they are rare. Weeks 12 and 26, all documents at hand, beside the raw
    files on the same questions, which name one project. `opened` says which record the reader opened when asked by the codename of a project
    that has two.
    """
    cells = {(r["world"], r["arm"], r["qid"]): r for r in rows if r["condition"] == "tools" and r["agent"] in TESTED and r["arm"] in ("R0", "I1") and r["week"] > 4}
    found, opened = defaultdict(list), defaultdict(list)
    for world in sorted({w for w, a, _ in cells if a == "I1"}):
        codes = layouts.Known(corpora / world, 26).codes
        for q in questions.load(corpora / world / "questions.jsonl"):
            r, raw = cells.get((world, "I1", q.id)), cells.get((world, "R0", q.id))
            says = lambda word: re.search(rf"\b{re.escape(word)}\b", q.text)
            by_code, by_name = [name for name, code in codes.items() if says(code)], [name for name in codes if says(name)]
            if r and raw and len(by_code + by_name) == 1:
                store = built[f"{world}-I1-{r['builder']}"]["checkpoints"][f"cp-{q.checkpoint:02d}"]
                second = (by_code + by_name)[0] in store["split"]
                found["second_record" if second else "one_record", "codename" if by_code else "name"].append((correct(r), correct(raw)))
                code, name = store["read"][r["reader"]].get("records", {}).get(q.id, (False, False))
                if by_code and second and (code or name):
                    opened["the_right_one" if name else "only_the_other"].append(correct(r))
    return {f"{store}_{name}": dict(zip(("right", "raw"), np.mean(v, axis=0).tolist())) | {"n": len(v)} for (store, name), v in sorted(found.items())} \
        | {"opened": {k: {"n": len(v), "right": float(np.mean(v))} for k, v in sorted(opened.items())}}


def controls(rows) -> dict:
    out = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["condition"] in ("oracle", "closed-book", "full-context"):
            out[r["condition"]][f"{r['agent']} {r['world']}"].append(r)
    share = lambda some: {"accuracy": float(np.mean([correct(r) for r in some])), "n": len(some)}
    return {c: {k: share(v) | {"answerable": share([r for r in v if r["type"] != "abstention"])} for k, v in d.items()} for c, d in out.items()}


def third_reader(rows: list) -> dict:
    """Part A read by a model that builds no store."""
    mine = [r for r in rows if r["agent"] == "hydrogen"]
    return {a: {"n": len(x), "accuracy": float(np.mean([correct(r) for r in x])), "cost_per_1000": float(np.mean([dollars(r) for r in x]))}
            for a in LAYOUTS for x in [[r for r in mine if r["arm"] == a]] if x}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("results.json"))
    ap.add_argument("--plan", type=Path, default=ROOT / "benchmark" / "plan.json")
    ap.add_argument("--corpora", type=Path, default=ROOT / "corpus")
    ap.add_argument("--knockout", type=Path, default=ROOT / "runs" / "knockout")
    args = ap.parse_args()
    everything = load(args.runs)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    rows, missing = planned(everything, plan, args.corpora)
    followed, missing_follow_up = planned(everything, plan, args.corpora, follow_up=True)
    result = {"answers": len(rows), "answers_by_reader": Counter(r["agent"] for r in rows), "missing": missing | {f"{k} (follow-up)": n for k, n in missing_follow_up.items()}, "follow_up_answers": len(followed), "part_a": part_a(rows), "part_b": part_b(rows, agents=TESTED), "part_b_week_12": None, "both_agents": beside(rows), "third_reader": third_reader(rows), "controls": controls(rows), "size": size_curve(rows), "judges": judges([*rows, *followed, *load(args.knockout), *load(args.knockout.with_name(args.knockout.name + "-history"))]), "stores": stores(args.runs)}
    if result["part_b"].get("unfinished"):  # fifth amendment: the same tests on weeks 4 and 12, with every arm that got there
        result["part_b_week_12"] = part_b([r | {"planned": None} for r in rows if r["week"] <= 12], agents=TESTED)
    if "arms" in result["part_b"]:
        result["packages"] = packages(result["stores"], result["part_b"], rows)
    result["asked_facts"] = asked_facts(rows, result["stores"], args.corpora)
    result["taken_out"] = taken_out(rows, result["stores"], args.corpora, args.knockout)
    result["codenames"] = codenames(rows, result["stores"], args.corpora)
    result["told"] = told(result["stores"]) | {"answers": told_answers(rows + followed)}
    # The same tests with the verdicts of the other judge; an answer that it has not graded keeps the first verdict.
    second = [r | {"correct": again(r) > 0} for r in rows]
    result["second_judge"] = {"part_a": part_a(second).get("A1_accuracy_pairs"), "part_b": {k: v for k, v in part_b(second, agents=TESTED).items() if k.startswith("B")}}
    for store in result["stores"].values():  # the lists behind the shares stay in runs/
        for c in store["checkpoints"].values():
            c.pop("statements", None)
            c["read"] = {reader: {"n": v["n"], "opened": len(v["originals"]) / v["n"]} for reader, v in c["read"].items()}
    args.out.write_text(json.dumps(result, indent=1, default=float) + "\n", encoding="utf-8")
    for part in ("part_a", "part_b"):
        print(part, "worlds:", result[part]["worlds"], {a: round(v["accuracy"], 1) for a, v in result[part].get("arms", {}).items()})


if __name__ == "__main__":
    main()
