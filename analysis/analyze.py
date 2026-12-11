"""Statistical analysis of the trial runs -> one JSON file for the results site.

Standard library only. Reads runs/ (not in git) and writes site/src/data/results.json (derived numbers only).

    python3 analysis/analyze.py            # default run set (hard corpus, five arms)
"""

from __future__ import annotations

import glob
import json
import math
import random
import re
import statistics as st
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
OUT = ROOT / "site" / "src" / "data" / "results.json"
ARMS = ["R0", "W1", "W2", "O1", "I1"]
ARM_NAMES = {"R0": "Raw dump", "W1": "obsidian-wiki", "W2": "Agent-first wiki", "O1": "OKF bundle",
             "I1": "ICM staged ingest"}
TYPES = ["single", "multi_hop", "temporal", "update", "aggregation", "provenance", "abstention"]
CORPUS = ROOT / "corpus" / "h1"
QFILE = CORPUS / "questions-cp26.jsonl"
SEED = 20261211
B = 10000  # bootstrap / Monte Carlo draws


# ----------------------------------------------------------------------------- helpers
def jl(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def wilson(k, n, z=1.959964):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def quant(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def summary(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"n": len(xs), "mean": st.mean(xs), "median": quant(xs, .5), "p10": quant(xs, .1), "p25": quant(xs, .25),
            "p75": quant(xs, .75), "p90": quant(xs, .9), "min": min(xs), "max": max(xs), "sum": sum(xs)}


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def holm(pvals):
    """Holm step-down adjustment. pvals: dict key -> p. Returns dict key -> adjusted p."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, run = len(items), {}, 0.0
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def chi2_sf(x, df):
    """Survival function of chi-square via the regularized upper incomplete gamma (series/continued fraction)."""
    if x <= 0:
        return 1.0
    a, z = df / 2.0, x / 2.0
    if z < a + 1:  # series for P, return 1-P
        s, term, k = 1.0 / a, 1.0 / a, a
        while abs(term) > 1e-15 * abs(s):
            k += 1
            term *= z / k
            s += term
        return max(0.0, 1.0 - s * math.exp(-z + a * math.log(z) - math.lgamma(a)))
    b, c, d = z + 1 - a, 1e300, 1 / (z + 1 - a)  # Lentz continued fraction for Q
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return min(1.0, h * math.exp(-z + a * math.log(z) - math.lgamma(a)))


def cochran_q(matrix):
    """matrix: list of rows (questions) of 0/1 per arm. Returns Q statistic, or None for an empty matrix."""
    if not matrix:
        return None
    k = len(matrix[0])
    cols = [sum(r[j] for r in matrix) for j in range(k)]
    rows = [sum(r) for r in matrix]
    n_tot = sum(rows)
    den = k * n_tot - sum(r * r for r in rows)
    if den == 0:
        return 0.0
    return (k - 1) * (k * sum(c * c for c in cols) - n_tot ** 2) / den


NUMWORDS = {w: i for i, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
                                        "nine", "ten", "eleven", "twelve"])}


def parse_count(ans: str):
    a = ans.lower()
    m = re.search(r"\b(\d+)\b", a)
    if m:
        return int(m.group(1))
    for w, i in NUMWORDS.items():
        if re.search(rf"\b{w}\b", a):
            return i
    if re.search(r"\bno (open )?action", a) or "none" in a:
        return 0
    return None


# ----------------------------------------------------------------------------- load
def load_main():
    qs = {q["id"]: q for q in jl(QFILE)}
    data = {}
    for a in ARMS:
        d = RUNS / f"{a}-h1"
        ans = {r["qid"]: r for r in jl(d / "answers-claude.jsonl")}
        jud = {r["qid"]: r for r in jl(d / "judged-claude.jsonl")}
        logs = []
        for f in sorted(glob.glob(str(d / "logs" / "ingest-w*.json"))):
            name = Path(f).stem  # ingest-w01 or ingest-w01-s2 (no -try files in this run)
            m = re.match(r"ingest-w(\d+)(?:-s(\d+))?(?:-try(\d+))?$", name)
            r = json.loads(Path(f).read_text())
            logs.append({"week": int(m.group(1)), "stage": int(m.group(2) or 0), "try": int(m.group(3) or 0),
                         "rc": r["rc"], "seconds": r["seconds"], "cost": r["usage"]["cost_usd"] or 0.0,
                         "input_tokens": r["usage"]["input_tokens"], "output_tokens": r["usage"]["output_tokens"],
                         "turns": r["usage"]["turns"]})
        health = jl(d / "health.jsonl")
        meta = json.loads((d / "run.json").read_text())
        data[a] = {"answers": ans, "judged": jud, "logs": logs, "health": health, "meta": meta}
    return qs, data


# ----------------------------------------------------------------------------- analyses
def accuracy_tables(qs, data, rnd):
    qids = sorted(qs)
    out = {"by_arm": [], "by_type": []}
    for a in ARMS:
        J = data[a]["judged"]
        valid = [q for q in qids if not J[q].get("error")]
        k = sum(1 for q in valid if J[q]["correct"])
        n = len(valid)
        boots = []
        for _ in range(B if n else 0):
            s = [rnd.choice(valid) for _ in valid]
            boots.append(sum(1 for q in s if J[q]["correct"]) / n)
        lo, hi = wilson(k, n)
        out["by_arm"].append({"arm": a, "name": ARM_NAMES[a], "k": k, "n": n, "acc": k / n if n else None,
                              "wilson_lo": lo, "wilson_hi": hi,
                              "boot_lo": quant(boots, .025) if boots else None,
                              "boot_hi": quant(boots, .975) if boots else None,
                              "errors": sum(1 for q in qids if J[q].get("error"))})
        for t in TYPES:
            tq = [q for q in valid if qs[q]["type"] == t]
            kt = sum(1 for q in tq if J[q]["correct"])
            lo, hi = wilson(kt, len(tq))
            out["by_type"].append({"arm": a, "type": t, "k": kt, "n": len(tq), "acc": kt / len(tq) if tq else None,
                                   "lo": lo, "hi": hi})
    out["question_matrix"] = [{"qid": q, "type": qs[q]["type"], "text": qs[q]["text"], "gold": qs[q]["gold"],
                               **{a: (None if data[a]["judged"][q].get("error") else bool(data[a]["judged"][q]["correct"]))
                                  for a in ARMS}} for q in qids]
    return out


def valid_in(data, arms, q):
    """A question counts in a paired analysis only if every arm involved answered it without a harness failure."""
    return not any(data[a]["judged"][q].get("error") for a in arms)


def cochran_test(matrix, rnd):
    """Cochran's Q with a permutation p-value (shuffle each question's row); (None, None) without questions."""
    q_obs = cochran_q(matrix)
    if q_obs is None:
        return None, None
    ge = sum(1 for _ in range(B) if cochran_q([rnd.sample(r, len(r)) for r in matrix]) >= q_obs - 1e-12)
    return q_obs, (ge + 1) / (B + 1)


def paired(qs, data, rnd):
    all_q = sorted(qs)
    C = {a: {q: 1 if data[a]["judged"][q]["correct"] else 0 for q in all_q} for a in ARMS}
    pairs, raw = [], {}
    for a, b in combinations(ARMS, 2):
        idx = [q for q in all_q if valid_in(data, (a, b), q)]  # jointly valid questions for this pair
        if not idx:  # no question both arms answered: no comparison, and it does not enter Holm's family
            pairs.append({"a": a, "b": b, "n": 0, "excluded_for_errors": len(all_q), "a_only": None, "b_only": None,
                          "p": None, "diff": None, "diff_lo": None, "diff_hi": None})
            continue
        ba = sum(1 for q in idx if C[a][q] and not C[b][q])
        bb = sum(1 for q in idx if C[b][q] and not C[a][q])
        p = mcnemar_exact(ba, bb)
        raw[(a, b)] = p
        diffs = []
        for _ in range(B):
            s = [rnd.choice(idx) for _ in idx]
            diffs.append(sum(C[a][q] - C[b][q] for q in s) / len(s))
        pairs.append({"a": a, "b": b, "n": len(idx), "excluded_for_errors": len(all_q) - len(idx),
                      "a_only": ba, "b_only": bb, "p": p,
                      "diff": sum(C[a][q] - C[b][q] for q in idx) / len(idx),
                      "diff_lo": quant(diffs, .025), "diff_hi": quant(diffs, .975)})
    qids = [q for q in all_q if valid_in(data, ARMS, q)]  # Cochran's Q needs every arm on each question
    adj = holm(raw)
    for r in pairs:
        r["p_holm"] = adj.get((r["a"], r["b"]))
    # Cochran's Q across all arms, and on aggregation alone; None when no question is valid for every arm
    matrix = [[C[a][q] for a in ARMS] for q in qids]
    q_obs, p_perm = cochran_test(matrix, rnd)
    m_agg = [matrix[i] for i, q in enumerate(qids) if qs[q]["type"] == "aggregation"]
    qa, p_agg = cochran_test(m_agg, rnd)
    discordant_rows = sum(1 for r in matrix if 0 < sum(r) < len(r))
    return {"pairs": pairs,
            "cochran": {"Q": q_obs, "df": len(ARMS) - 1,
                        "p_asymptotic": None if q_obs is None else chi2_sf(q_obs, len(ARMS) - 1),
                        "p_permutation": p_perm, "discordant_questions": discordant_rows,
                        "n": len(qids), "excluded_for_errors": len(all_q) - len(qids),
                        "Q_aggregation": qa, "p_aggregation_permutation": p_agg, "n_aggregation": len(m_agg)},
            "all_correct_questions": sum(1 for r in matrix if sum(r) == len(r)),
            "all_wrong_questions": sum(1 for r in matrix if sum(r) == 0)}


def aggregation(qs, data, rnd):
    agg = sorted(q for q in qs if qs[q]["type"] == "aggregation")
    rows, per_arm = [], []
    for a in ARMS:
        errs = []
        valid = [q for q in agg if not data[a]["judged"][q].get("error")]
        for q in valid:
            gold = int(qs[q]["gold"])
            pred = parse_count(data[a]["answers"][q]["answer"])
            rows.append({"arm": a, "qid": q, "project": re.sub(r"^How many action items are open on the | project\?$", "",
                                                                 qs[q]["text"]),
                         "gold": gold, "pred": pred, "correct": bool(data[a]["judged"][q]["correct"]),
                         "error": None if pred is None else pred - gold})
            if pred is not None:
                errs.append(pred - gold)
        k = sum(1 for q in valid if data[a]["judged"][q]["correct"])
        per_arm.append({"arm": a, "k": k, "n": len(valid), "excluded_for_errors": len(agg) - len(valid), "mae": st.mean(abs(e) for e in errs) if errs else None,
                        "mean_signed": st.mean(errs) if errs else None, "over": sum(1 for e in errs if e > 0),
                        "under": sum(1 for e in errs if e < 0), "exact": sum(1 for e in errs if e == 0),
                        "unparsed": len(valid) - len(errs)})
    # Bayesian: Beta(1,1) prior on each arm's aggregation accuracy; P(best) by Monte Carlo
    post = {r["arm"]: (1 + r["k"], 1 + r["n"] - r["k"]) for r in per_arm}
    wins = Counter()
    for _ in range(B):
        draw = {a: rnd.betavariate(*post[a]) for a in ARMS}
        wins[max(draw, key=draw.get)] += 1
    grid = [i / 200 for i in range(201)]

    def beta_pdf(x, al, be):
        if x <= 0 or x >= 1:
            return 0.0
        return math.exp((al - 1) * math.log(x) + (be - 1) * math.log(1 - x) - (math.lgamma(al) + math.lgamma(be) - math.lgamma(al + be)))

    density = [{"arm": a, "x": x, "y": beta_pdf(x, *post[a])} for a in ARMS for x in grid]
    bayes = [{"arm": a, "alpha": post[a][0], "beta": post[a][1], "mean": post[a][0] / sum(post[a]),
              "p_best": wins[a] / B,
              "cri_lo": quant([rnd.betavariate(*post[a]) for _ in range(4000)], .025),
              "cri_hi": quant([rnd.betavariate(*post[a]) for _ in range(4000)], .975)} for a in ARMS]
    return {"rows": rows, "per_arm": per_arm, "bayes": bayes, "density": density}


def sensitivity(qs, data):
    qids = [q for q in sorted(qs) if valid_in(data, ARMS, q)]
    C = {a: {q: bool(data[a]["judged"][q]["correct"]) for q in qids} for a in ARMS}
    non_agg = [q for q in qids if qs[q]["type"] != "aggregation"]
    # leave-one-question-out: how much can a single question move W2's lead over each arm?
    loo = []
    for b in ARMS:
        if b == "W2":
            continue
        base = sum(C["W2"][q] for q in qids) - sum(C[b][q] for q in qids)
        disc = [q for q in qids if C["W2"][q] != C[b][q]]
        loo.append({"vs": b, "lead_questions": base, "discordant": len(disc),
                    "min_lead_after_dropping_one": base - (1 if any(C["W2"][q] and not C[b][q] for q in disc) else 0),
                    "lead_vanishes_after_dropping": sum(1 for q in disc if C["W2"][q] and not C[b][q])})
    # How fragile is the uncorrected W2-vs-X result? Two measures:
    # - answer changes: the fewest single answers (one arm, one question) that must change for exact p >= .05.
    #   Changing one answer on a W2-only question makes it concordant (w - 1); changing one on a concordant
    #   question creates an X-only question (o + 1). For 7-0, 6-0 stays at p = .031, but 7-1 gives p = .070.
    # - paired reversals: the fewest W2-only questions on which both arms' answers swap (w - 1, o + 1).
    flips = []
    for b in ["R0", "W1", "I1", "O1"]:
        w = sum(1 for q in qids if C["W2"][q] and not C[b][q])
        o = sum(1 for q in qids if C[b][q] and not C["W2"][q])
        concordant = len(qids) - w - o
        best = min(((i + j, i, j) for i in range(w + 1) for j in range(concordant + 1)
                    if mcnemar_exact(w - i, o + j) >= 0.05), default=None)
        changes = best[0] if best else None
        reversals = next((f for f in range(w + 1) if mcnemar_exact(w - f, o + f) >= 0.05), None)
        flips.append({"vs": b, "w2_only": w, "other_only": o, "p": mcnemar_exact(w, o),
                      "answer_changes_to_lose_raw_significance": changes,
                      "answer_change_result": None if not best else
                      {"w2_only": w - best[1], "other_only": o + best[2], "p": mcnemar_exact(w - best[1], o + best[2])},
                      "paired_reversals_to_lose_raw_significance": reversals})
    return {"non_aggregation_accuracy": {a: (sum(C[a][q] for q in non_agg) / len(non_agg) if non_agg else None)
                                         for a in ARMS},
            "non_aggregation_n": len(non_agg), "leave_one_out": loo, "flips": flips}


def power(rnd):
    """Simulated power of the exact McNemar test (alpha .05, two-sided) for paired arms with given per-question
    accuracies, assuming independent errors given the question (a conservative-ish simplification)."""
    def pw(p1, p2, n, sims=2000):
        hits = 0
        for _ in range(sims):
            b = c = 0
            for _ in range(n):
                x, y = rnd.random() < p1, rnd.random() < p2
                b += x and not y
                c += y and not x
            hits += mcnemar_exact(b, c) < 0.05
        return hits / sims

    curves = []
    for label, p1, p2 in [("W2 vs O1 on aggregation (0.8 vs 0.3)", 0.8, 0.3),
                          ("W2 vs R0 on aggregation (0.8 vs 0.1)", 0.8, 0.1),
                          ("medium gap (0.8 vs 0.6)", 0.8, 0.6)]:
        for n in [10, 20, 30, 40, 60, 80, 120]:
            curves.append({"scenario": label, "n": n, "power": pw(p1, p2, n)})
    return curves  # n = paired questions of the modelled type (concordant ones included), not discordant pairs


def costs(qs, data):
    weekly, per_arm, query = [], [], []
    for a in ARMS:
        L = data[a]["logs"]
        byw = defaultdict(lambda: {"cost": 0.0, "seconds": 0.0, "turns": 0, "input_tokens": 0, "output_tokens": 0,
                                   "sessions": 0})
        for r in L:
            w = byw[r["week"]]
            w["cost"] += r["cost"]
            w["seconds"] += r["seconds"]
            w["turns"] += r["turns"] or 0
            w["input_tokens"] += r["input_tokens"]
            w["output_tokens"] += r["output_tokens"]
            w["sessions"] += 1
        cum = 0.0
        for week in range(1, 27):
            w = byw.get(week, {"cost": 0.0, "seconds": 0.0, "turns": 0, "input_tokens": 0, "output_tokens": 0, "sessions": 0})
            cum += w["cost"]
            weekly.append({"arm": a, "week": week, **w, "cum_cost": cum})
        stages = defaultdict(lambda: {"cost": 0.0, "seconds": 0.0})
        for r in L:
            if r["stage"]:
                stages[r["stage"]]["cost"] += r["cost"]
                stages[r["stage"]]["seconds"] += r["seconds"]
        A = data[a]["answers"]
        J = data[a]["judged"]
        U = {q: (r.get("usage") or {}) for q, r in A.items()}  # failed calls may carry no usage
        for q, r in A.items():
            query.append({"arm": a, "qid": q, "type": qs[q]["type"], "cost": U[q].get("cost_usd"),
                          "input_tokens": U[q].get("input_tokens"), "output_tokens": U[q].get("output_tokens"),
                          "turns": U[q].get("turns"), "seconds": r.get("seconds"), "correct": bool(J[q]["correct"]),
                          "error": bool(J[q].get("error"))})
        # all calls count towards cost, failed ones too: the money was spent
        qc = [u["cost_usd"] for u in U.values() if u.get("cost_usd") is not None]
        k = sum(1 for q in J if J[q]["correct"] and not J[q].get("error"))
        ingest = sum(r["cost"] for r in L)
        total = ingest + sum(qc)
        per_arm.append({"arm": a, "ingest_cost": ingest, "ingest_minutes": sum(r["seconds"] for r in L) / 60,
                        "ingest_sessions": len(L), "query_cost": sum(qc), "query_cost_per_q": st.mean(qc) if qc else None,
                        "total": total, "correct": k, "cost_per_correct": total / k if k else None,
                        "query_seconds": summary([r.get("seconds") for r in A.values()]),
                        "query_input_tokens": summary([u.get("input_tokens") for u in U.values()]),
                        "query_turns": summary([u.get("turns") for u in U.values()]),
                        "stages": [{"stage": s, **v} for s, v in sorted(stages.items())]})
    r0 = next(p for p in per_arm if p["arm"] == "R0")
    for p in per_arm:
        extra = p["correct"] - r0["correct"]
        p["incremental_cost_per_extra_correct_vs_R0"] = ((p["total"] - r0["total"]) / extra) if extra > 0 else None
    return {"weekly": weekly, "per_arm": per_arm, "query": query}


def health_tables(data):
    rows = []
    for a in ARMS:
        for h in data[a]["health"]:
            rows.append({"arm": a, **{k: h[k] for k in ("week", "pages", "files_total", "bytes_curated",
                                                         "schema_violations_per_100", "misfiled_per_100", "links",
                                                         "broken_links", "one_way_links", "near_duplicates",
                                                         "fact_recall_curated", "fact_recall_all")}})
    return rows


def corpus_stats():
    w = json.loads((CORPUS / "world.json").read_text())
    facts = jl(CORPUS / "ledger.jsonl")
    qs = jl(CORPUS / "questions.jsonl")
    per_week = Counter(s["week"] for s in w["sources"])
    kinds = Counter(s["kind"] for s in w["sources"])
    noise = Counter("filler" if n["subject"] == "filler" else "rumour" for s in w["sources"] for n in s["noise"])
    return {"seed": w["seed"], "weeks": w["weeks"], "difficulty": w.get("difficulty"), "people": len(w["people"]),
            "clients": len(w["clients"]), "projects": len(w["projects"]), "sources": len(w["sources"]),
            "facts": len(facts), "superseding_facts": sum(1 for f in facts if f["supersedes"]),
            "facts_by_attribute": dict(Counter(f["attribute"] for f in facts).most_common()),
            "sources_per_week": [{"week": k, "n": per_week[k]} for k in sorted(per_week)],
            "sources_by_kind": dict(kinds), "noise": dict(noise),
            "questions_by_checkpoint_type": [{"checkpoint": cp, "type": t, "n": n} for (cp, t), n in
                                             sorted(Counter((q["checkpoint"], q["type"]) for q in qs).items())]}


def context_runs():
    """Earlier runs, for the 'how we got here' section."""
    out = []

    def acc(path, valid_only=True):
        if not Path(path).exists():
            return None
        J = jl(path)
        V = [j for j in J if not (valid_only and j.get("error"))]
        return {"k": sum(1 for j in V if j["correct"]), "n": len(V)}

    for arm, run, label, model in [("W2", "W2-claude-pilot", "Pilot, basic corpus, weeks 1-4", "Opus 5.5 / Opus 5.5"),
                                   ("R0", "R0-claude-pilot", "Pilot, basic corpus, weeks 1-4", "- / Opus 5.5"),
                                   ("R0", "R0-claude-w26", "Basic corpus, week 26 (usage limit hit; valid answers)", "- / Opus 5.5")]:
        d = RUNS / run
        a = acc(d / "judged-claude.jsonl")
        if a is None:
            continue
        ans = jl(d / "answers-claude.jsonl")
        if run == "R0-claude-w26":  # failed answers predate the error flag; drop rc != 0 / unparsed
            ok = {x["qid"] for x in ans if x["rc"] == 0 and x["parsed"]}
            J = [j for j in jl(d / "judged-claude.jsonl") if j["qid"] in ok]
            a = {"k": sum(1 for j in J if j["correct"]), "n": len(J)}
            ans = [x for x in ans if x["qid"] in ok]
        out.append({"arm": arm, "run": run, "label": label, "models": model, **a,
                    "query_cost_per_q": st.mean(x["usage"]["cost_usd"] or 0 for x in ans)})
    fake = defaultdict(lambda: [0, 0])
    for f in glob.glob(str(RUNS / "*-fake-s*" / "judged-fake.jsonl")):
        arm = Path(f).parent.name.split("-")[0]
        for j in jl(f):
            fake[arm][0] += bool(j["correct"])
            fake[arm][1] += 1
    return {"real": out, "fake": [{"arm": a, "k": k, "n": n} for a, (k, n) in sorted(fake.items())]}


def main():
    rnd = random.Random(SEED)
    qs, data = load_main()
    meta = {a: data[a]["meta"] for a in ARMS}
    res = {
        "generated": "2026-12-11",
        "seed": SEED, "bootstrap_draws": B,
        "arms": [{"id": a, "name": ARM_NAMES[a], "ingest_model": meta[a].get("ingest_model"),
                  "ingest": "copy" if a == "R0" else ("4 stages / week" if a == "I1" else "1 session / week")}
                 for a in ARMS],
        "query_model": next(iter(data["R0"]["answers"].values())).get("query_model"),
        "types": TYPES,
        "corpus": corpus_stats(),
        "accuracy": accuracy_tables(qs, data, rnd),
        "paired": paired(qs, data, rnd),
        "aggregation": aggregation(qs, data, rnd),
        "sensitivity": sensitivity(qs, data),
        "power": power(rnd),
        # the trial's own sample on the power curves' axis: aggregation questions every arm answered
        "power_observed_n": sum(1 for q in qs if qs[q]["type"] == "aggregation" and valid_in(data, ARMS, q)),
        "costs": costs(qs, data),
        "health": health_tables(data),
        "context": context_runs(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1, default=lambda o: None))
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
