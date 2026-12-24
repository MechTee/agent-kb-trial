# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy==2.3.5", "scipy==1.16.3"]
# ///
"""The preregistered analysis. Reads judged answers, writes every number that the paper and the article use.

    uv run analysis/analyze.py runs/main --out analysis/results.json

An answer that never came (timeouts and errors after all retries) is wrong. An arm that is not complete in at least three
worlds for both agents is unfinished and leaves the tests. After that a world counts only if every remaining arm is complete
in it for both agents, so all arms answer exactly the same questions of an agent.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

import stats

CURATED = ["M1", "T1", "W1", "W2", "O1", "I1"]
PACKAGES = ["R0", "R2", "C1", *CURATED]
LAYOUTS = ["L1", "L2", "L3", "L4", "L5"]
AGENTS = ["haiku", "luna"]
READER = {"luna-api": "luna"}  # the harness that answers for this agent, see benchmark/plan.json
# Question types with at least ten questions at every checkpoint; the others cannot show what changes over time.
STEADY = ["abstention", "aggregation", "multi_hop", "provenance", "set", "single"]
LOOKUP = ["single", "provenance", "abstention"]  # one statement (or none) settles it; every other type combines several


def load(runs: Path) -> list:
    """One dict per answer, with its world, arm, agent and condition."""
    rows = []
    for judged in sorted(runs.glob("*/judged-*.jsonl")):
        meta = json.loads((judged.parent / "run.json").read_text(encoding="utf-8"))
        lines = lambda path: map(json.loads, path.read_text(encoding="utf-8").splitlines())
        answers = {a["qid"]: a for a in lines(judged.with_name(judged.name.replace("judged-", "answers-")))}
        for j in lines(judged):
            a = answers[j["qid"]]
            use = a.get("usage") or {}
            rows.append({"world": Path(meta["corpus"]).name, "arm": meta["arm"], "agent": READER.get(a["harness"], a["harness"]), "builder": meta["harness"],
                         "condition": a["condition"], "qid": a["qid"], "type": a["type"], "week": a["checkpoint"],
                         "correct": bool(j["correct"]) and not a["error"], "error": a["error"], "cost": use.get("cost_usd") or 0.0,
                         "tokens": (use.get("input_tokens") or 0) + (use.get("output_tokens") or 0), "calls": use.get("tool_calls") or 0,
                         "run": judged.parent.name, "verdict": j})
    return rows


class Table:
    """Answers of one part of the study, limited to finished arms and then to complete worlds."""

    def __init__(self, rows, arms, condition, prefix, agents=AGENTS, min_worlds=3):
        self.agents = agents
        cells = defaultdict(dict)
        for r in rows:
            if r["arm"] in arms and r["condition"] == condition and r["world"].startswith(prefix) and r["agent"] in agents:
                cells[r["world"], r["agent"], r["arm"]][r["qid"]] = r
        worlds = sorted({w for w, _, _ in cells})
        asked = {(w, g): set().union(*(cells.get((w, g, a), ()) for a in arms)) for w in worlds for g in agents}
        done = {(w, a) for w in worlds for a in arms if all(asked[w, g] and set(cells.get((w, g, a), ())) == asked[w, g] for g in agents)}
        self.arms = [a for a in arms if sum((w, a) in done for w in worlds) >= min(min_worlds, len(worlds))]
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
            "by_agent": {g: {"accuracy": t.mean(correct, agent=g)[:, i].mean(), "cost_per_1000": t.mean(dollars, agent=g)[:, i].mean()} for g in t.agents},
            "by_week": {w: t.mean(correct, lambda r, w=w: r["week"] == w)[:, i].mean() for w in sorted({r["week"] for r in rows})},
            "by_type": {k: t.mean(correct, lambda r, k=k: r["type"] == k)[:, i].mean() for k in sorted({r["type"] for r in rows})},
            "false_abstentions": 100 * float(np.mean([r["verdict"]["false_abstain"] for r in rows]))}
    return out


def part_a(rows, prefix="f") -> dict:
    t = Table(rows, LAYOUTS, "curated-only", prefix)
    if len(t.worlds) < 2:
        return {"worlds": t.worlds}
    pairs = lambda y: {f"{a}-{b}": r for (a, b), r in stats.all_pairs(y, t.arms).items()}
    return {**summary(t), "A1_accuracy_pairs": pairs(t.mean(correct)),
            "A2_log_cost_pairs": pairs(np.log(t.mean(dollars)))}


def part_b(rows, prefix="b") -> dict:
    t = Table(rows, [*PACKAGES, "L1"], "tools", prefix)
    if len(t.worlds) < 2:
        return {"worlds": t.worlds}
    accuracy, cost = t.mean(correct), np.log(t.mean(dollars))
    test = lambda y, plus, minus, **kw: stats.contrast(y, t.weights(plus, minus), **kw)
    packages = [a for a in PACKAGES if a in t.arms]
    own = [t.arms.index(a) for a in packages]
    out = {**summary(t), "B1_curated_vs_raw": test(accuracy, CURATED, ["R0"]),
           "B2_each_vs_raw": stats.versus(accuracy[:, own], packages, "R0"),
           "B3_pairs": {f"{a}-{b}": r for (a, b), r in stats.all_pairs(accuracy[:, own], packages).items()}}
    # B4: cheaper and not worse. Both one-sided tests have to pass, so the larger p value counts.
    cheaper, worse = test(cost, CURATED, ["R0"]), test(accuracy, CURATED, ["R0"])
    from scipy.stats import t as student
    p_cost = float(student.cdf(cheaper["estimate"] / cheaper["se"], cheaper["df"]))
    p_not_worse = float(student.sf((worse["estimate"] + 3) / worse["se"], worse["df"]))
    out["B4_cheaper_and_not_worse"] = {"cost_ratio": float(np.exp(cheaper["estimate"])), "low": float(np.exp(cheaper["low"])),
                                       "high": float(np.exp(cheaper["high"])), "p_cost": p_cost, "p_not_worse": p_not_worse, "p": max(p_cost, p_not_worse)}
    out["B5_perfect_vs_curated"] = test(accuracy, ["L1"], CURATED)
    steady = lambda week: np.mean([t.mean(correct, lambda r, k=k: r["week"] == week and r["type"] == k) for k in STEADY], axis=0)
    out["B6_erosion"] = test(steady(26) - steady(4), CURATED, ["R0"])
    out["B7_combining_vs_lookup"] = test(t.mean(correct, lambda r: r["type"] not in LOOKUP) - t.mean(correct, lambda r: r["type"] in LOOKUP), CURATED, ["R0"])
    secondary = ["B4_cheaper_and_not_worse", "B5_perfect_vs_curated", "B6_erosion", "B7_combining_vs_lookup"]
    for name, p in zip(secondary, stats.holm([out[k]["p"] for k in secondary])):
        out[name]["p_holm"] = p
    out["per_agent"] = {g: stats.versus(t.mean(correct, agent=g)[:, own], packages, "R0") for g in t.agents}
    out["question_bootstrap"] = {a: stats.question_bootstrap(
        [[correct(t.cells[w, g, a][q]) - correct(t.cells[w, g, "R0"][q]) for g in t.agents for q in sorted(t.cells[w, g, a])] for w in t.worlds])
        for a in t.arms if a != "R0"}
    alone = Table(rows, CURATED, "curated-only", prefix)
    if alone.worlds:
        same = [w for w in alone.worlds if w in t.worlds]
        out["curated_only"] = {"worlds": same, "arms": {}}
        for a in alone.arms:
            pairs = [(correct(r), correct(t.cells[w, g, a][q]), correct(t.cells[w, g, "R0"][q])) for w in same for g in AGENTS
                     for q, r in alone.cells[w, g, a].items() if q in t.cells.get((w, g, a), ())]
            out["curated_only"]["arms"][a] = dict(zip(("store_only", "store_and_raw", "raw_only"), np.mean(pairs, axis=0).tolist())) | {"n": len(pairs)}
    return out


def controls(rows) -> dict:
    out = defaultdict(dict)
    for r in rows:
        if r["condition"] in ("oracle", "closed-book", "full-context"):
            out[r["condition"]].setdefault(f"{r['agent']} {r['world']}", []).append(correct(r))
    return {c: {k: {"accuracy": float(np.mean(v)), "n": len(v)} for k, v in d.items()} for c, d in out.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("results.json"))
    args = ap.parse_args()
    rows = load(args.runs)
    result = {"answers": len(rows), "part_a": part_a(rows), "part_b": part_b(rows), "controls": controls(rows)}
    args.out.write_text(json.dumps(result, indent=1, default=float) + "\n", encoding="utf-8")
    for part in ("part_a", "part_b"):
        print(part, "worlds:", result[part]["worlds"], {a: round(v["accuracy"], 1) for a, v in result[part].get("arms", {}).items()})


if __name__ == "__main__":
    main()
