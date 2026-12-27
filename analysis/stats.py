"""The statistics of the study, in one place so that analyze.py and simulate.py use the same code.

A world is the unit of replication. Both agents work in the same worlds, so an arm's score in a world is its accuracy there,
averaged over the agents; more questions or a second agent do not make up for few worlds. Arms are compared inside worlds,
so that a hard world hits every arm alike: a randomised complete block design, analysed with one pooled error.
"""

from __future__ import annotations

import numpy as np
from scipy import stats


def blocks(scores: dict, arms: list) -> np.ndarray:
    """scores[world][arm] -> accuracy; rows are the worlds that have every arm."""
    return np.array([[row[a] for a in arms] for _, row in sorted(scores.items()) if all(a in row for a in arms)], dtype=float)


def residual(y: np.ndarray) -> tuple:
    """Mean square of what neither block nor arm explains (build luck, question sampling, arm by world), and its df."""
    b, k = y.shape
    fitted = y.mean(axis=1, keepdims=True) + y.mean(axis=0, keepdims=True) - y.mean()
    df = (b - 1) * (k - 1)
    return float(((y - fitted) ** 2).sum() / df), df


def contrast(y: np.ndarray, weights, level: float = 0.95) -> dict:
    """A weighted sum of arm means with its t interval and p value; `weights` sum to zero."""
    w = np.asarray(weights, dtype=float)
    ms, df = residual(y)
    estimate = float(y.mean(axis=0) @ w)
    se = float(np.sqrt(ms * (w ** 2).sum() / y.shape[0]))
    half = float(stats.t.ppf(0.5 + level / 2, df)) * se
    p = float(2 * stats.t.sf(abs(estimate) / se, df)) if se else float(estimate == 0)
    return {"estimate": estimate, "low": estimate - half, "high": estimate + half, "se": se, "df": df, "p": p}


def versus(y: np.ndarray, arms: list, base: str) -> dict:
    """Every arm against `base`, with Holm's correction across the arms."""
    out = {a: contrast(y, [(x == a) - (x == base) for x in arms]) for a in arms if a != base}
    for a, p in zip(out, holm([r["p"] for r in out.values()])):
        out[a]["p_holm"] = p
    return out


def paired(y: np.ndarray, arms: list, base: str) -> dict:
    """The comparisons of `versus`, but each judged by its own scatter over the worlds (a paired t test) instead of the pooled error."""
    column = {a: y[:, arms.index(a)] for a in arms}
    out = {a: contrast(np.column_stack([column[base], column[a]]), [-1, 1]) | {"by_world": (column[a] - column[base]).tolist()} for a in arms if a != base}
    for a, p in zip(out, holm([r["p"] for r in out.values()])):
        out[a]["p_holm"] = p
    return out


def all_pairs(y: np.ndarray, arms: list) -> dict:
    """Tukey's comparison of all pairs: the simultaneous intervals and p values that a claim about "the best" needs."""
    ms, df = residual(y)
    b, k = y.shape
    means, se = y.mean(axis=0), np.sqrt(ms / b)
    reach = float(stats.studentized_range.ppf(0.95, k, df)) * se
    out = {}
    for i in range(k):
        for j in range(i + 1, k):
            d = float(means[i] - means[j])
            out[arms[i], arms[j]] = {"estimate": d, "low": d - reach, "high": d + reach,
                                     "p": float(stats.studentized_range.sf(abs(d) / se, k, df)) if se else float(d == 0)}
    return out


def holm(p: list) -> list:
    order, adjusted, running = np.argsort(p), np.empty(len(p)), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(p) - rank) * p[i]))
        adjusted[i] = running
    return adjusted.tolist()


def question_bootstrap(diff: list, draws: int = 4000, seed: int = 1) -> tuple:
    """Percentile interval for the mean of per-world means when only the questions are resampled.

    It says how sure we are about these very stores, not about the arm.
    """
    rng = np.random.default_rng(seed)
    means = np.zeros(draws)
    for world in diff:
        d = np.asarray(world, dtype=float)
        means += d[rng.integers(0, len(d), (draws, len(d)))].mean(axis=1) / len(diff)
    return tuple(np.percentile(means, [2.5, 97.5]).tolist())
