"""Draws every figure of the paper and the article from analysis/results.json. Standard library only.

    python3 analysis/figures.py            writes paper/figures/*.svg and site/src/figures/*.svg

Both sets have the same shapes. The paper gets fixed colours, the site gets its CSS variables, so its figures follow the
reader's light or dark theme.
"""

import json
import math
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER = {"ink": "#191919", "soft": "#5f5f5f", "grid": "#e4e4e4", "muted": "#a8a8a8", "card": "#ffffff", "blue": "#1f6fc4", "orange": "#d9591c", "green": "#0a8f72",
         "yellow": "#b87d00", "lo": "#dbeafb", "hi": "#0e3d7e", "font": "Liberation Sans, Arial, sans-serif"}
SITE = {"ink": "var(--ink)", "soft": "var(--ink-2)", "grid": "var(--grid)", "muted": "var(--muted)", "card": "var(--surface-1)", "blue": "var(--series-1)",
        "orange": "var(--series-2)", "green": "var(--series-3)", "yellow": "var(--series-4)", "lo": "var(--seq-lo)", "hi": "var(--seq-hi)", "font": "inherit"}

NAMES = {"R0": "Raw files", "R2": "Raw + search", "C1": "Raw + contextual search", "M1": "Memory file", "T1": "Temporal fact store", "W1": "obsidian-wiki",
         "W2": "Agent-first wiki", "O1": "OKF bundle", "I1": "ICM workspace"}
LAYOUT = {"L1": "Pages", "L2": "Notes", "L3": "Journal", "L4": "Table", "L5": "Fact base"}
TYPES = {"single": "single fact", "multi_hop": "multi-hop", "temporal": "past value", "update": "changed value", "aggregation": "count", "set": "list",
         "cause": "cause", "provenance": "source", "abstention": "not recorded"}
CURATED = ["M1", "T1", "W1", "W2", "O1", "I1"]
AGENTS = {"haiku": ("Haiku", "orange"), "luna": ("Luna", "blue")}


class Svg:
    """A canvas with the few marks that these figures need. Colours are names of the theme."""

    def __init__(self, theme, width, height, title):
        self.c, self.width, self.height, self.title, self.parts = theme, width, height, title, []

    def text(self, x, y, s, size=13, color="ink", anchor="start", weight=None, italic=False):
        extra = (f' font-weight="{weight}"' if weight else "") + (' font-style="italic"' if italic else "")
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{self.c[color]}" text-anchor="{anchor}"{extra}>{escape(str(s))}</text>')

    def line(self, x1, y1, x2, y2, color="grid", width=1.0, dash=None):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{self.c[color]}" stroke-width="{width}"{extra}/>')

    def path(self, points, color, width=2.0, dash=None):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        d = "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.parts.append(f'<path d="{d}" fill="none" stroke="{self.c[color]}" stroke-width="{width}" stroke-linejoin="round"{extra}/>')

    def dot(self, x, y, r=5.0, color="ink", hollow=False, opacity=None):
        fill, stroke = (self.c["card"], self.c[color]) if hollow else (self.c[color], "none")
        extra = f' opacity="{opacity}"' if opacity else ""
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{extra}/>')

    def rect(self, x, y, w, h, color, radius=0.0, stroke=None, opacity=None):
        extra = (f' stroke="{self.c[stroke]}"' if stroke else "") + (f' fill-opacity="{opacity}"' if opacity is not None else "")
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" rx="{radius}" fill="{self.c[color]}"{extra}/>')

    def arrow(self, x1, y1, x2, y2, color="soft"):
        self.line(x1, y1, x2, y2, color, 1.5)
        a = math.atan2(y2 - y1, x2 - x1)
        tips = [(x2 - 8 * math.cos(a + s), y2 - 8 * math.sin(a + s)) for s in (0.45, -0.45)]
        self.parts.append(f'<path d="M{x2:.1f},{y2:.1f}L{tips[0][0]:.1f},{tips[0][1]:.1f}L{tips[1][0]:.1f},{tips[1][1]:.1f}Z" fill="{self.c[color]}"/>')

    def __str__(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" font-family="{self.c["font"]}" role="img" '
                f'aria-label="{escape(self.title, quote=True)}">' + "".join(self.parts) + "</svg>\n")


def scale(lo, hi, a, b, log=False):
    f = math.log if log else float
    return lambda v: a + (f(v) - f(lo)) / (f(hi) - f(lo)) * (b - a)


def ticks(lo, hi, count=5):
    step = next(s for s in (0.5, 1, 2, 5, 10, 20, 25, 50) if (hi - lo) / s <= count)
    first = math.ceil(lo / step) * step
    return [first + i * step for i in range(int((hi - first) / step + 1e-9) + 1)]


def grid_x(s, x, values, top, bottom, label, fmt=str):
    for v in values:
        s.line(x(v), top, x(v), bottom)
        s.text(x(v), bottom + 17, fmt(v), 12, "soft", "middle")
    s.text((x(values[0]) + x(values[-1])) / 2, bottom + 36, label, 12, "soft", "middle")


def number(v):
    return f"{v:g}"


def dollars(v):
    return f"${v:,.0f}" if v >= 10 else f"${v:.2f}".rstrip("0").rstrip(".") if v < 1 else f"${v:g}"


def legend(s, x, y, entries):
    """(label, colour, hollow, radius) side by side."""
    for label, color, hollow, r in entries:
        s.dot(x, y - 4, r, color, hollow)
        s.text(x + 10, y, label, 12, "soft")
        x += 26 + 6.6 * len(label)


# ---------------------------------------------------------------------------- figures

def design(R, theme):
    s = Svg(theme, 760, 330, "Design of the study: one ledger of facts feeds a part with perfect stores and a part with stores that agents build")

    def box(x, y, w, h, head, lines, color="soft"):
        s.rect(x, y, w, h, "card", 7, color)
        s.text(x + w / 2, y + 22, head, 13.5, "ink", "middle", 700)
        for i, line in enumerate(lines):
            s.text(x + w / 2, y + 41 + 16 * i, line, 12, "soft", "middle")

    box(8, 118, 130, 92, "Ledger", ["dated facts with", "their sources,", "from a seed"])
    box(186, 24, 236, 96, "Part A: form", ["code writes the same facts", "in five layouts;", "the documents are removed"], "green")
    box(186, 206, 110, 96, "Documents", ["26 weeks of", "minutes, mail,", "chat, lists"])
    box(334, 206, 218, 96, "Part B: packages", ["an agent files each week by", "one of six methods, or not at all;", "the documents stay"], "blue")
    box(600, 118, 152, 92, "Same questions", ["weeks 4, 12 and 26,", "one fresh session", "per question"])
    s.arrow(138, 146, 184, 92)
    s.arrow(138, 184, 184, 238)
    s.arrow(296, 254, 332, 254)
    s.arrow(422, 72, 598, 140)
    s.arrow(552, 254, 598, 190)
    s.text(8, 320, "A solver that shares no code with the generator derives every expected answer from the documents.", 12, "soft", italic=True)
    return s


def dots(s, x, y, arm, r=5.5):
    """The mean, each agent if there are two, and each world as a thin tick."""
    for v in arm["by_world"].values():
        s.line(x(v), y - 7, x(v), y + 7, "muted", 1.5)
    for agent, v in arm["by_agent"].items():
        if len(arm["by_agent"]) > 1:
            s.dot(x(v["accuracy"]), y, 4.5, AGENTS[agent][1], hollow=True)
    s.dot(x(arm["accuracy"]), y, r, "ink")


def form(R, theme):
    A = R["part_a"]["arms"]
    order = [a for a in LAYOUT if a in A]
    s = Svg(theme, 760, 110 + 34 * len(order), "Accuracy and cost of five layouts that hold the same facts")
    top, bottom, left = 52, 52 + 34 * len(order), 118
    lowest = min(min(a["by_world"].values()) for a in A.values())
    lowest = min(lowest, min(v["accuracy"] for a in A.values() for v in a["by_agent"].values()))
    x = scale(max(0, math.floor((lowest - 1) / 5) * 5), 100, left, 430)
    lo = max(0, math.floor((lowest - 1) / 5) * 5)
    grid_x(s, x, ticks(lo, 100), top, bottom, "Correct answers (%)", number)
    costs = [v["cost_per_1000"] for a in A.values() for v in a["by_agent"].values()]
    candidates = [0.2, 0.5, 1, 2, 5, 10, 20, 50]
    shown = [c for c in candidates if min(costs) / 2.3 <= c <= max(costs) * 2.3]
    z = scale(min(shown[0], min(costs) * 0.9), max(shown[-1], max(costs) * 1.1), 490, 742, log=True)
    grid_x(s, z, shown, top, bottom, "Cost per 1,000 questions (log scale)", dollars)
    for i, a in enumerate(order):
        y = top + 17 + 34 * i
        s.text(left - 12, y + 4.5, LAYOUT[a], 13, "ink", "end", 600)
        dots(s, x, y, A[a])
        for agent, (_, color) in AGENTS.items():
            s.dot(z(A[a]["by_agent"][agent]["cost_per_1000"]), y, 4.5, color, hollow=True)
        s.dot(z(A[a]["cost_per_1000"]), y, 5.5, "ink")
    legend(s, left, 24, [("mean of both agents", "ink", False, 5.5), ("Haiku", "orange", True, 4.5), ("Luna", "blue", True, 4.5)])
    s.line(left + 330, 13, left + 330, 27, "muted", 1.5)
    s.text(left + 338, 24, "one company", 12, "soft")
    return s


def packages(R, theme):
    """Every arm: accuracy, and the difference to the raw files with its 95% interval."""
    B, versus = R["part_b"]["arms"], R["part_b"]["B2_each_vs_raw"]
    order = sorted((a for a in NAMES if a in B), key=lambda a: -B[a]["accuracy"])
    rows = [("L1", "Perfect pages")] * ("L1" in B) + [(a, NAMES[a]) for a in order]
    s = Svg(theme, 760, 128 + 30 * len(rows), "Accuracy of every arm and its difference to the raw files")
    top, bottom, left = 52, 60 + 30 * len(rows), 178
    values = [v for a in B.values() for v in a["by_world"].values()]
    lo = max(0, math.floor((min(values) - 1) / 10) * 10)
    x = scale(lo, 100, left, 440)
    grid_x(s, x, ticks(lo, 100), top, bottom, "Correct answers (%)", number)
    s.line(x(B["R0"]["accuracy"]), top, x(B["R0"]["accuracy"]), bottom, "soft", 1.2, "4 3")
    ends = [e for v in versus.values() for e in (v["low"], v["high"])] + [0]
    a, b = math.floor(min(ends) / 5) * 5, math.ceil(max(ends) / 5) * 5
    z = scale(a, b, 500, 738)
    grid_x(s, z, ticks(a, b), top, bottom, "Difference to raw files (points, 95% CI)", lambda v: f"{v:+g}" if v else "0")
    s.line(z(0), top, z(0), bottom, "soft", 1.2, "4 3")
    for i, (arm, name) in enumerate(rows):
        y = top + 17 + 30 * i + (8 if i and rows[0][0] == "L1" else 0)
        color = {"L1": "green"}.get(arm, "blue" if arm in CURATED else "ink")
        s.text(left - 12, y + 4.5, name, 13, color, "end", 600)
        dots(s, x, y, B[arm])
        if arm in versus:
            v = versus[arm]
            sure = v["p_holm"] < 0.05
            s.line(z(v["low"]), y, z(v["high"]), y, color, 2)
            s.dot(z(v["estimate"]), y, 5, color, hollow=not sure)
        elif arm == "L1":
            s.text(z(0) + 8, y + 4.5, "reference, not tested", 12, "soft", italic=True)
        else:
            s.text(z(0) + 8, y + 4.5, "baseline", 12, "soft", italic=True)
    legend(s, left, 24, [("mean", "ink", False, 5.5)])
    s.line(left + 62, 13, left + 62, 27, "muted", 1.5)
    s.text(left + 70, 24, "one company", 12, "soft")
    legend(s, 460, 24, [("differs from raw files", "blue", False, 5), ("undecided", "blue", True, 5)])
    return s


def agents(R, theme):
    """Difference to the raw files at the checkpoints that both agents reached."""
    both = R["both_agents"]
    shown = [w for w in ("4", "12") if all(w in both[g] for g in AGENTS)]
    order = [a for a in NAMES if a != "R0" and any(a in both[g][w]["arms"] for g in AGENTS for w in shown)]
    s = Svg(theme, 760, 112 + 28 * len(order), "Difference to the raw files with both agents after 4 and 12 weeks")
    top, bottom, left = 52, 58 + 28 * len(order), 178
    values = [v["vs_raw"] for g in AGENTS for w in shown for a, v in both[g][w]["arms"].items() if a in order] + [0]
    lo, hi = math.floor((min(values) - 1) / 5) * 5, math.ceil((max(values) + 1) / 5) * 5
    for j, week in enumerate(shown):
        x = scale(lo, hi, left + 300 * j, left + 262 + 300 * j)
        grid_x(s, x, ticks(lo, hi), top, bottom, "Difference to raw files (points)", lambda v: f"{v:+g}" if v else "0")
        s.line(x(0), top, x(0), bottom, "soft", 1.2, "4 3")
        s.text(x(lo), 42, f"After {week} weeks", 13, "ink", weight=600)
        for i, a in enumerate(order):
            y = top + 17 + 28 * i
            if j == 0:
                s.text(left - 12, y + 4.5, NAMES[a], 13, "blue" if a in CURATED else "ink", "end", 600)
            found = {g: both[g][week]["arms"][a]["vs_raw"] for g in AGENTS if a in both[g][week]["arms"]}
            if len(found) == 2:
                s.line(x(found["haiku"]), y, x(found["luna"]), y, "muted", 1.5)
            for g, v in found.items():
                s.dot(x(v), y, 5, AGENTS[g][1])
    legend(s, left, 20, [("Haiku", "orange", False, 5), ("Luna", "blue", False, 5)])
    return s


def spread(labels, gap=15):
    """Move labels apart that would overlap; returns the new y values in the given order."""
    order = sorted(range(len(labels)), key=lambda i: labels[i])
    y = [labels[i] for i in order]
    for _ in range(200):
        moved = False
        for i in range(len(y) - 1):
            if y[i + 1] - y[i] < gap - 1e-6:
                push = (gap - (y[i + 1] - y[i])) / 2
                y[i], y[i + 1], moved = y[i] - push, y[i + 1] + push, True
        if not moved:
            break
    out = [0.0] * len(labels)
    for place, i in enumerate(order):
        out[i] = y[place]
    return out


def weeks(R, theme):
    """Accuracy at weeks 4, 12 and 26, for the groups of arms."""
    B = R["part_b"]["arms"]
    curated = [a for a in CURATED if a in B]
    mean = {w: sum(B[a]["by_week"][w] for a in curated) / len(curated) for w in ("4", "12", "26")}
    series = [("Perfect pages", B["L1"]["by_week"], "green", None)] * ("L1" in B) + [("Six curated packages", mean, "blue", None)]
    series += [(NAMES[a], B[a]["by_week"], "ink" if a == "R0" else "soft", {"R0": None, "R2": "6 3", "C1": "2 3"}[a]) for a in ("R0", "R2", "C1") if a in B]
    s = Svg(theme, 760, 330, "Accuracy after 4, 12 and 26 weeks")
    left, right, top, bottom = 48, 560, 18, 280
    values = [v for _, by, _, _ in series for v in by.values()] + [B[a]["by_week"][w] for a in curated for w in mean]
    lo = max(0, math.floor((min(values) - 1) / 10) * 10)
    y = scale(lo, 100, bottom, top)
    x = scale(4, 26, left + 20, right)
    for v in ticks(lo, 100):
        s.line(left, y(v), right + 8, y(v))
        s.text(left - 8, y(v) + 4, number(v), 12, "soft", "end")
    for w in (4, 12, 26):
        s.text(x(w), bottom + 20, f"week {w}", 12, "soft", "middle")
    s.text((left + right) / 2, bottom + 42, "Correct answers (%) by the week in which the question is asked; thin lines: each curated package", 12, "soft", "middle")
    for a in curated:
        s.path([(x(int(w)), y(B[a]["by_week"][w])) for w in ("4", "12", "26")], "blue", 0.8)
    places = spread([y(by["26"]) for _, by, _, _ in series], 17)
    for (name, by, color, dash), place in zip(series, places):
        s.path([(x(int(w)), y(by[w])) for w in ("4", "12", "26")], color, 2.4, dash)
        for w in ("4", "12", "26"):
            s.dot(x(int(w)), y(by[w]), 4, color)
        s.text(right + 16, place + 4.5, f"{name} {by['26']:.0f}", 13, color, weight=600)
    return s


def types(R, theme):
    """Accuracy per question type and arm as a heat map with numbers."""
    B = R["part_b"]["arms"]
    arms = ["R0", "R2", "C1", *sorted((a for a in CURATED if a in B), key=lambda a: -B[a]["accuracy"]), "L1"]
    arms = [a for a in arms if a in B]
    kinds = [k for k in TYPES if k in B[arms[0]]["by_type"]]
    left, top, w, h = 178, 34, 63, 27
    s = Svg(theme, left + w * len(kinds) + 8, top + h * len(arms) + 26, "Accuracy per question type and arm")
    lo = min(B[a]["by_type"][k] for a in arms for k in kinds)
    for j, k in enumerate(kinds):
        words = TYPES[k].split(" ") if len(TYPES[k]) > 9 else [TYPES[k]]
        for i, word in enumerate(words):
            s.text(left + w * j + w / 2, top - 8 - 13 * (len(words) - 1 - i), word, 11.5, "soft", "middle")
    for i, a in enumerate(arms):
        y = top + h * i
        name = "Perfect pages" if a == "L1" else NAMES[a]
        s.text(left - 12, y + h / 2 + 4.5, name, 13, {"L1": "green"}.get(a, "blue" if a in CURATED else "ink"), "end", 600)
        for j, k in enumerate(kinds):
            v = B[a]["by_type"][k]
            wrong = (100 - v) / max(100 - lo, 1)
            s.rect(left + w * j + 1, y + 1, w - 2, h - 2, "orange", 3, opacity=round(0.75 * wrong, 3))
            s.text(left + w * j + w / 2, y + h / 2 + 4.5, f"{v:.0f}", 12.5, "ink", "middle")
    s.text(left, top + h * len(arms) + 18, "Correct answers in %, agent Luna. The darker a cell, the more answers are wrong.", 12, "soft")
    return s


def contents(R, theme):
    """What the curated stores state at weeks 4, 12 and 26: current, outdated or missing."""
    P = R["packages"]
    arms = [a for a in CURATED if any(P.get(f"{a} {g}", {}).get("states") for g in AGENTS)]
    left, w, gap, h = 190, 240, 34, 12
    block = 3 * (h + 3) + 14
    s = Svg(theme, left + 2 * w + gap + 20, 84 + block * len(arms), "What the curated stores state about the current facts")
    for j, (agent, (name, _)) in enumerate(AGENTS.items()):
        x0 = left + j * (w + gap)
        s.text(x0, 44, f"Built by {name}", 13, "ink", weight=600)
        for i, a in enumerate(arms):
            top = 56 + block * i
            if j == 0:
                s.text(left - 46, top + 1.5 * (h + 3) + 3, NAMES[a], 13, "blue", "end", 600)
            states = P.get(f"{a} {agent}", {}).get("states", {})
            for k, tag in enumerate(("cp-04", "cp-12", "cp-26")):
                y = top + k * (h + 3)
                if j == 0:
                    s.text(left - 8, y + h - 2, f"wk {int(tag[3:])}", 10.5, "soft", "end")
                if tag not in states:
                    s.text(x0, y + h - 2, "not reached", 10.5, "soft", italic=True)
                    continue
                st = states[tag]
                s.rect(x0, y, w, h, "grid")
                s.rect(x0, y, w * st["stated"], h, "blue")
                s.rect(x0 + w * st["stated"], y, w * st["stale"], h, "orange")
                s.text(x0 + w * st["stated"] - 5, y + h - 2, f"{100 * st['stated']:.0f}", 10.5, "card", "end", 700)
    x = left
    for label, color in (("current value", "blue"), ("only an outdated value", "orange"), ("nothing", "grid")):
        s.rect(x, 12, 12, 12, color)
        s.text(x + 18, 22, label, 12, "soft")
        x += 40 + 6.6 * len(label)
    s.text(left, 72 + block * len(arms), "Share of the facts that hold in that week (%), found by text search in the curated files.", 12, "soft")
    return s


def costs(R, theme):
    """What 26 weeks of curation cost, and what every question adds."""
    B, P = R["part_b"]["arms"], R["packages"]
    s = Svg(theme, 760, 360, "Cost of 26 weeks of curation and of the questions after it")
    left, right, top, bottom, n_max = 56, 590, 20, 310, 5000
    arms = ["R0", *[a for a in CURATED if P.get(f"{a} luna", {}).get("build_cost") is not None]]
    build = {a: P[f"{a} luna"]["build_cost"] if a != "R0" else 0.0 for a in arms}
    ask = {a: B[a]["by_agent"]["luna"]["cost_per_1000"] / 1000 for a in arms}
    ends = {a: build[a] + n_max * ask[a] for a in arms}
    x, y_hi = scale(0, n_max, left, right), max(ends.values()) * 1.03
    y = scale(0, y_hi, bottom, top)
    for v in ticks(0, y_hi, 7):
        s.line(left, y(v), right, y(v))
        s.text(left - 8, y(v) + 4, dollars(v), 12, "soft", "end")
    for v in (0, 1000, 2000, 3000, 4000, 5000):
        s.text(x(v), bottom + 18, f"{v:,}", 12, "soft", "middle")
    s.text((left + right) / 2, bottom + 40, "number of questions, at the mean cost of weeks 4, 12 and 26", 12, "soft", "middle")
    places = dict(zip(arms, spread([y(ends[a]) for a in arms], 16)))
    for a in arms:
        color = "ink" if a == "R0" else "blue"
        s.path([(x(0), y(build[a])), (x(n_max), y(ends[a]))], color, 2.8 if a == "R0" else 1.4)
        s.text(right + 8, places[a] + 4, NAMES[a], 12.5, color, weight=600)
    return s


def sizes(R, theme):
    """Raw files and search at three sizes of the document pile."""
    S = R["size"]["arms"]
    s = Svg(theme, 760, 300, "Raw files and search at three sizes")
    for j, (key, label) in enumerate((("accuracy", "Correct answers (%)"), ("cost_per_1000", "Cost per 1,000 questions"))):
        left, right, top, bottom = 58 + 372 * j, 306 + 372 * j, 40, 240
        values = [S[a][size][key] for a in S for size in S[a]]
        lo = 0 if key != "accuracy" else max(0, math.floor((min(values) - 1) / 10) * 10)
        hi = 100 if key == "accuracy" else max(values) * 1.08
        y, x = scale(lo, hi, bottom, top), {"S": left + 30, "M": (left + right) / 2, "L": right - 20}
        for v in ticks(lo, hi):
            s.line(left, y(v), right, y(v))
            s.text(left - 8, y(v) + 4, number(v) if key == "accuracy" else dollars(v), 12, "soft", "end")
        for size, words in (("S", "30,000"), ("M", "400,000"), ("L", "1.8 million")):
            s.text(x[size], bottom + 18, words, 12, "soft", "middle")
        s.text((left + right) / 2, bottom + 38, "words", 12, "soft", "middle")
        s.text(left, 22, label, 13, "ink", weight=600)
        names = list(S)
        places = spread([y(S[a]["L"][key]) for a in names], 16)
        for a, place in zip(names, places):
            color, dash = ("ink", None) if a == "R0" else ("yellow", None)
            s.path([(x[k], y(S[a][k][key])) for k in ("S", "M", "L")], color, 2.4, dash)
            for k in ("S", "M", "L"):
                s.dot(x[k], y(S[a][k][key]), 4, color)
            s.text(x["L"] + 10, place + 4.5, "raw" if a == "R0" else "search", 12.5, color, weight=600)
    return s


def facts(R, theme):
    """One dot per store: how much of the current facts it states, and how often a reader is right without the documents."""
    F = R["contents_and_answers"]
    s = Svg(theme, 760, 372, "Facts stated by a store and answers given from it")
    left, right, top, bottom = 58, 560, 34, 318
    x_lo = max(0, math.floor((min(p["stated"] for p in F["points"]) - 2) / 10) * 10)
    y_lo = max(0, math.floor((min(p["accuracy"] for p in F["points"]) - 2) / 10) * 10)
    x, y = scale(x_lo, 100, left, right), scale(y_lo, 100, bottom, top)
    for v in ticks(y_lo, 100, 7):
        s.line(left, y(v), right, y(v))
        s.text(left - 8, y(v) + 4, number(v), 12, "soft", "end")
    for v in ticks(x_lo, 100, 7):
        s.text(x(v), bottom + 18, number(v), 12, "soft", "middle")
    s.text((left + right) / 2, bottom + 38, "Current facts that the store states (%)", 12, "soft", "middle")
    s.text(left - 30, 18, "Correct answers without the documents (%)", 12, "soft")
    at = lambda v: F["intercept"] + F["slope"] * v
    ends = [v for v in (x_lo, 100)]
    ends = [max(ends[0], (y_lo - F["intercept"]) / F["slope"]), min(ends[1], (100 - F["intercept"]) / F["slope"])]
    s.path([(x(v), y(at(v))) for v in ends], "soft", 1.4, "5 4")
    marks = {a: str(i + 1) for i, a in enumerate(a for a in CURATED if any(p["arm"] == a for p in F["points"]))}
    for p in F["points"]:
        color = AGENTS[p["agent"]][1]
        s.dot(x(p["stated"]), y(p["accuracy"]), 7.5, color)
        s.text(x(p["stated"]), y(p["accuracy"]) + 3.8, marks[p["arm"]], 10.5, "card", "middle", 700)
    for i, (a, mark) in enumerate(marks.items()):
        s.dot(right + 34, top + 6 + 22 * i, 7.5, "blue")
        s.text(right + 34, top + 9.8 + 22 * i, mark, 10.5, "card", "middle", 700)
        s.text(right + 48, top + 10 + 22 * i, NAMES[a], 12, "soft")
    return s


def told(R, theme):
    """Follow-up experiment: what a store states after four weeks without and with the sentence that names what to record."""
    T = R["told"]
    rows = list(T["all"]["arms"])
    top, bottom = 62, 64 + 30 * len(rows)
    s = Svg(theme, 760, bottom + 46, "Facts stated by five stores without and with one more sentence")
    for (kind, label), (left, right) in zip((("all", "All current facts"), ("items", "Tasks and promises")), ((188, 448), (490, 750))):
        x = scale(0, 100, left, right)
        grid_x(s, x, [0, 25, 50, 75, 100], top, bottom, "stated by the store after 4 weeks (%)")
        s.text(left, 48, label, 13, "ink", weight=600)
        for i, a in enumerate(rows):
            y, v = top + 18 + 30 * i, T[kind]["arms"][a]
            if kind == "all":
                s.text(176, y + 4.5, NAMES[a], 13, "ink", "end", 600)
            s.line(x(v["without"]), y, x(v["with"]), y, "soft", 2)
            s.dot(x(v["without"]), y, 5, "blue", hollow=True)
            s.dot(x(v["with"]), y, 5.5, "blue")
    legend(s, 194, 20, (("without the sentence", "blue", True, 5), ("with it", "blue", False, 5.5)))
    return s


FIGURES = {"design": (design, None), "form": (form, "part_a.arms"), "packages": (packages, "part_b.arms"), "agents": (agents, "both_agents.haiku.4"), "weeks": (weeks, "part_b.arms"), "types": (types, "part_b.arms"),
           "contents": (contents, "packages"), "facts": (facts, "contents_and_answers.slope"), "costs": (costs, "packages"), "sizes": (sizes, "size.arms"), "told": (told, "told.all")}


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "analysis" / "results.json"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT
    R = json.loads(source.read_text(encoding="utf-8"))
    for folder, theme in (("paper/figures", PAPER), ("site/src/figures", SITE)):
        (out / folder).mkdir(parents=True, exist_ok=True)
        for old in (out / folder).glob("*.svg"):  # a figure without data must not survive from an earlier run
            old.unlink()
        for name, (draw, needs) in FIGURES.items():
            node = R
            for key in needs.split(".") if needs else ():
                node = (node or {}).get(key)
            if node:
                (out / folder / f"{name}.svg").write_text(str(draw(R, theme)), encoding="utf-8")


if __name__ == "__main__":
    main()
