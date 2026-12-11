// Chart registry: one function per chart kind, data from analysis/analyze.py (results.json).
// Conventions (dataviz skill): colour only where it carries identity (multi-series lines), fixed slot per arm,
// direct labels at line ends, thin marks (2px lines, r>=4 dots), recessive solid grid, hover tips on every mark.
import * as Plot from "@observablehq/plot";
import R from "../data/results.json";

const ARMS = ["R0", "W1", "W2", "O1", "I1"];
const NAMES = { R0: "Raw dump", W1: "obsidian-wiki", W2: "Agent-first wiki", O1: "OKF bundle", I1: "ICM staged" };
const label = (a) => `${a} · ${NAMES[a]}`;
const TYPE_LABEL = { single: "single", multi_hop: "multi-hop", temporal: "temporal", update: "update",
  aggregation: "aggregation", provenance: "provenance", abstention: "abstention" };

function theme() {
  const cs = getComputedStyle(document.documentElement);
  const v = (n) => cs.getPropertyValue(n).trim();
  return {
    ink: v("--ink"), ink2: v("--ink-2"), grid: v("--grid"), muted: v("--muted"), surface: v("--surface-1"),
    seqLo: v("--seq-lo"), seqHi: v("--seq-hi"),
    arm: Object.fromEntries(ARMS.map((a, i) => [a, v(`--series-${i + 1}`)])),
    s: [1, 2, 3, 4, 5].map((i) => v(`--series-${i}`)),
  };
}

function base(t, width, extra = {}) {
  return {
    width, style: { background: "transparent", color: t.ink2, fontSize: "12px", overflow: "visible" },
    marginTop: 16, marginRight: 24, marginBottom: 40, ...extra,
  };
}
const gridX = (t) => Plot.gridX({ stroke: t.grid, strokeOpacity: 1 });
const gridY = (t) => Plot.gridY({ stroke: t.grid, strokeOpacity: 1 });
const pct = (d) => `${Math.round(d * 100)}%`;

// ---------------------------------------------------------------------------- accuracy
function accByArm(t, w) {
  const rows = R.accuracy.by_arm.filter((r) => r.acc != null).map((r) => ({ ...r, label: label(r.arm) }));
  return Plot.plot({
    ...base(t, w, { marginLeft: 170, marginRight: 70, height: 230 }),
    x: { domain: [0.8, 1], label: "Accuracy at week 26 (108 questions) →", tickFormat: pct },
    y: { domain: rows.map((r) => r.label), label: null },
    marks: [
      gridX(t),
      Plot.ruleY(rows, { y: "label", x1: "wilson_lo", x2: "wilson_hi", stroke: t.s[0], strokeWidth: 2 }),
      Plot.dot(rows, { y: "label", x: "acc", r: 5, fill: t.s[0], stroke: t.surface, strokeWidth: 2 }),
      Plot.text(rows, { y: "label", x: "wilson_hi", text: (d) => `${d.k}/${d.n}`, dx: 8, textAnchor: "start", fill: t.ink }),
      Plot.tip(rows, Plot.pointerY({ y: "label", x: "acc", title: (d) =>
        `${d.label}\n${d.k}/${d.n} correct (${(d.acc * 100).toFixed(1)}%)\nWilson 95%: ${(d.wilson_lo * 100).toFixed(1)}–${(d.wilson_hi * 100).toFixed(1)}%\nBootstrap 95%: ${(d.boot_lo * 100).toFixed(1)}–${(d.boot_hi * 100).toFixed(1)}%` })),
    ],
  });
}

function typeHeatmap(t, w) {
  const rows = R.accuracy.by_type.map((r) => ({ ...r, label: label(r.arm), tl: TYPE_LABEL[r.type] }));
  return Plot.plot({
    ...base(t, w, { marginLeft: 170, height: 250, marginBottom: 30 }),
    x: { domain: R.types.map((x) => TYPE_LABEL[x]), label: null, axis: "top" },
    y: { domain: ARMS.map(label), label: null },
    color: { type: "linear", domain: [0, 1], range: [t.seqLo, t.seqHi], legend: false },
    marks: [
      Plot.cell(rows, { x: "tl", y: "label", fill: "acc", inset: 1, rx: 4 }),
      Plot.text(rows, { x: "tl", y: "label", text: (d) => `${d.k}/${d.n}`,
        fill: (d) => (d.acc > 0.55 ? "#ffffff" : t.ink) }),
      Plot.tip(rows, Plot.pointer({ x: "tl", y: "label", title: (d) =>
        `${d.label} · ${d.tl}\n${d.k}/${d.n} correct\nWilson 95%: ${(d.lo * 100).toFixed(0)}–${(d.hi * 100).toFixed(0)}%` })),
    ],
  });
}

function aggMatrix(t, w) {
  const qs = R.accuracy.question_matrix.filter((q) => ARMS.some((a) => q[a] !== q.R0) || q.type === "aggregation");
  const rows = qs.flatMap((q) => ARMS.map((a) => ({ q: q.text.replace(/^How many action items are open on the | project\?$/g, ""),
    arm: label(a), ok: q[a], gold: q.gold })));
  return Plot.plot({
    ...base(t, w, { marginLeft: 150, height: 60 + 28 * qs.length, marginBottom: 20 }),
    x: { domain: ARMS.map(label), label: null, axis: "top", tickRotate: 0 },
    y: { label: null },
    marks: [
      Plot.cell(rows, { x: "arm", y: "q", fill: (d) => (d.ok ? t.s[0] : d.ok === null ? "none" : t.muted),
        stroke: (d) => (d.ok === null ? t.muted : "none"), inset: 1.5, rx: 4 }),
      Plot.text(rows, { x: "arm", y: "q", text: (d) => (d.ok ? "✓" : d.ok === null ? "error" : "✗"),
        fill: (d) => (d.ok ? "#ffffff" : t.ink) }),
      Plot.tip(rows, Plot.pointer({ x: "arm", y: "q", title: (d) =>
        `${d.q} (gold: ${d.gold})\n${d.arm}: ${d.ok ? "correct" : d.ok === null ? "harness failure, not counted" : "wrong"}` })),
    ],
  });
}

function aggScatter(t, w) {
  const rows = R.aggregation.rows.filter((r) => r.pred != null).map((r) => ({ ...r, label: label(r.arm) }));
  const max = Math.max(...rows.map((r) => Math.max(r.gold, r.pred))) + 1;
  return Plot.plot({
    ...base(t, w, { height: 260, marginLeft: 40, marginBottom: 44 }),
    fx: { domain: ARMS.map(label), label: null },
    x: { domain: [0, max], label: "Gold count →", ticks: 4 },
    y: { domain: [0, max], label: "↑ Agent's count", ticks: 4 },
    marks: [
      Plot.frame({ stroke: t.grid }),
      Plot.line([[0, 0], [max, max]], { stroke: t.ink2, strokeWidth: 1 }),
      Plot.dot(rows, { fx: "label", x: "gold", y: "pred", r: 4, fill: (d) => (d.correct ? t.s[0] : t.s[1]),
        stroke: t.surface, strokeWidth: 1.5 }),
      Plot.tip(rows, Plot.pointer({ fx: "label", x: "gold", y: "pred", title: (d) =>
        `${d.label}\n${d.project}: gold ${d.gold}, answered ${d.pred} (${d.error > 0 ? "+" : ""}${d.error})` })),
    ],
  });
}

// ---------------------------------------------------------------------------- statistics
function forest(t, w) {
  const rows = R.paired.pairs.filter((p) => p.diff != null).map((p) => ({ ...p, pair: `${p.a} − ${p.b}` }))
    .sort((a, b) => b.diff - a.diff);
  return Plot.plot({
    ...base(t, w, { marginLeft: 90, marginRight: 200, height: 40 + 26 * rows.length }),
    x: { label: "Paired accuracy difference, A − B (percentage points) →", tickFormat: (d) => `${Math.round(d * 100)}` },
    y: { domain: rows.map((r) => r.pair), label: null },
    marks: [
      gridX(t),
      Plot.ruleX([0], { stroke: t.ink2 }),
      Plot.ruleY(rows, { y: "pair", x1: "diff_lo", x2: "diff_hi", stroke: t.s[0], strokeWidth: 2 }),
      Plot.dot(rows, { y: "pair", x: "diff", r: 4.5, fill: t.s[0], stroke: t.surface, strokeWidth: 2 }),
      Plot.text(rows, { y: "pair", x: "diff_hi", dx: 8, textAnchor: "start", fill: t.ink,
        text: (d) => `p=${d.p < 0.001 ? "<.001" : d.p.toFixed(3)} · Holm ${d.p_holm.toFixed(2)}` }),
      Plot.tip(rows, Plot.pointerY({ y: "pair", x: "diff", title: (d) =>
        `${d.pair}: ${(d.diff * 100).toFixed(1)} pts\nbootstrap 95%: ${(d.diff_lo * 100).toFixed(1)} to ${(d.diff_hi * 100).toFixed(1)}\nA only correct ${d.a_only}, B only correct ${d.b_only}\nexact McNemar p=${d.p.toFixed(4)}, Holm ${d.p_holm.toFixed(3)}` })),
    ],
  });
}

function posterior(t, w) {
  const rows = R.aggregation.density.map((d) => ({ ...d, label: label(d.arm) }));
  const peaks = ARMS.map((a) => {
    const pts = rows.filter((r) => r.arm === a);
    return pts.reduce((m, p) => (p.y > m.y ? p : m), pts[0]);
  });
  // Arms with identical posteriors (R0, W1, I1) share one curve: label them together.
  const groups = {};
  for (const p of peaks) { const k = `${p.x.toFixed(3)}`; (groups[k] ??= []).push(p); }
  const labels = Object.values(groups).map((g) => ({ ...g[0], text: g.map((p) => p.arm).join(", ") }));
  return Plot.plot({
    ...base(t, w, { height: 260, marginLeft: 44 }),
    x: { domain: [0, 1], label: "Aggregation accuracy (posterior, Beta(1,1) prior) →", tickFormat: pct },
    y: { label: "↑ Density", ticks: 4 },
    marks: [
      gridY(t),
      Plot.ruleY([0], { stroke: t.grid }),
      Plot.line(rows, { x: "x", y: "y", z: "arm", stroke: (d) => t.arm[d.arm], strokeWidth: 2 }),
      Plot.text(labels, { x: "x", y: "y", text: "text", dy: -8, fill: t.ink, fontWeight: 600 }),
      Plot.tip(rows, Plot.pointerX({ x: "x", y: "y", z: "arm", title: (d) => `${d.label}\naccuracy ${(d.x * 100).toFixed(0)}%: density ${d.y.toFixed(2)}` })),
    ],
  });
}

function powerCurves(t, w) {
  const rows = R.power;
  const scen = [...new Set(rows.map((r) => r.scenario))];
  const color = Object.fromEntries(scen.map((s, i) => [s, t.s[i]]));
    return Plot.plot({
    ...base(t, w, { height: 280, marginLeft: 44 }),
    color: { domain: scen, range: scen.map((s) => color[s]), legend: true },
    x: { label: "Paired questions of the modelled type, concordant ones included →", domain: [0, 120] },
    y: { domain: [0, 1], label: "↑ Power (exact McNemar, α = 0.05)", tickFormat: pct },
    marks: [
      gridY(t),
      Plot.ruleY([0.8], { stroke: t.ink2, strokeWidth: 1 }),
      Plot.text([{ x: 10, y: 0.8 }], { x: "x", y: "y", text: () => "80%", dy: -7, textAnchor: "start", fill: t.ink2 }),
      Plot.ruleX([R.power_observed_n], { stroke: t.ink2, strokeWidth: 1 }),
      Plot.text([{ x: R.power_observed_n, y: 0.03 }], { x: "x", y: "y", text: () => `this trial: ${R.power_observed_n} aggregation questions`, dx: 4, textAnchor: "start", fill: t.ink2 }),
      Plot.line(rows, { x: "n", y: "power", z: "scenario", stroke: (d) => color[d.scenario], strokeWidth: 2 }),
      Plot.dot(rows, { x: "n", y: "power", fill: (d) => color[d.scenario], r: 4, stroke: t.surface, strokeWidth: 1.5 }),
      Plot.tip(rows, Plot.pointer({ x: "n", y: "power", title: (d) => `${d.scenario}\nn=${d.n}: power ${(d.power * 100).toFixed(0)}%` })),
    ],
  });
}

// ---------------------------------------------------------------------------- costs
function cumIngest(t, w) {
  const rows = R.costs.weekly.map((r) => ({ ...r, label: label(r.arm) }));
  const ends = ARMS.map((a) => rows.filter((r) => r.arm === a).at(-1));
  return Plot.plot({
    ...base(t, w, { height: 300, marginLeft: 48, marginRight: 150 }),
    x: { domain: [1, 26], label: "Ingest week →" },
    y: { label: "↑ Cumulative ingest cost (USD, list-price equivalent)", tickFormat: (d) => `$${d}` },
    marks: [
      gridY(t),
      Plot.line(rows, { x: "week", y: "cum_cost", z: "arm", stroke: (d) => t.arm[d.arm], strokeWidth: 2 }),
      Plot.text(ends, { x: "week", y: "cum_cost", text: (d) => `${d.arm} $${d.cum_cost.toFixed(2)}`, dx: 8, textAnchor: "start", fill: t.ink }),
      Plot.tip(rows, Plot.pointerX({ x: "week", y: "cum_cost", z: "arm", title: (d) =>
        `${d.label}, week ${d.week}\nthis week $${d.cost.toFixed(2)} (${(d.seconds / 60).toFixed(1)} min, ${d.sessions} session${d.sessions === 1 ? "" : "s"})\ncumulative $${d.cum_cost.toFixed(2)}` })),
    ],
  });
}

function weeklyMinutes(t, w) {
  const rows = R.costs.weekly.filter((r) => r.arm !== "R0").map((r) => ({ ...r, minutes: r.seconds / 60, label: label(r.arm) }));
  return Plot.plot({
    ...base(t, w, { height: 300, marginLeft: 44 }),
    fy: { domain: ["W1", "W2", "O1", "I1"].map(label), label: null },
    x: { domain: [1, 26], label: "Ingest week →" },
    y: { label: "↑ min", ticks: 2 },
    marks: [
      Plot.frame({ stroke: t.grid }),
      Plot.areaY(rows, { fy: "label", x: "week", y: "minutes", fill: (d) => t.arm[d.arm], fillOpacity: 0.18 }),
      Plot.lineY(rows, { fy: "label", x: "week", y: "minutes", stroke: (d) => t.arm[d.arm], strokeWidth: 2 }),
      Plot.tip(rows, Plot.pointerX({ fy: "label", x: "week", y: "minutes", title: (d) => `${d.label}, week ${d.week}: ${d.minutes.toFixed(1)} min, $${d.cost.toFixed(2)}` })),
    ],
  });
}

function i1Stages(t, w) {
  const st = R.costs.per_arm.find((p) => p.arm === "I1").stages;
  const names = { 1: "01 extract", 2: "02 file", 3: "03 link", 4: "04 lint" };
  const rows = st.map((s) => ({ ...s, name: names[s.stage] }));
  const total = rows.reduce((a, b) => a + b.cost, 0);
  return Plot.plot({
    ...base(t, w, { height: 170, marginLeft: 90 }),
    x: { label: "Cost over 26 weeks (USD) →", tickFormat: (d) => `$${d}`, domain: [0, Math.max(...rows.map((r) => r.cost)) * 1.35] },
    y: { domain: rows.map((r) => r.name), label: null },
    marks: [
      gridX(t),
      Plot.barX(rows, { y: "name", x: "cost", fill: t.s[0], rx: 4, insetTop: 4, insetBottom: 4 }),
      Plot.text(rows, { y: "name", x: "cost", text: (d) => `$${d.cost.toFixed(2)} · ${Math.round((100 * d.cost) / total)}%`, dx: 6, textAnchor: "start", fill: t.ink }),
      Plot.tip(rows, Plot.pointerY({ y: "name", x: "cost", title: (d) => `${d.name}: $${d.cost.toFixed(2)}, ${(d.seconds / 60).toFixed(0)} min` })),
    ],
  });
}

function queryBox(t, w, { metric }) {
  const lab = { cost: "Cost per question (USD) →", input_tokens: "Input tokens per question →", seconds: "Seconds per question →",
    turns: "Agent turns per question →" }[metric];
  const rows = R.costs.query.map((r) => ({ ...r, label: label(r.arm) }));
  return Plot.plot({
    ...base(t, w, { marginLeft: 170, height: 210 }),
    x: { label: lab, tickFormat: metric === "cost" ? (d) => `$${d.toFixed(3)}` : metric === "input_tokens" ? (d) => `${Math.round(d / 1000)}k` : undefined, grid: true },
    y: { domain: ARMS.map(label), label: null },
    marks: [
      Plot.boxX(rows, { y: "label", x: metric, fill: t.s[0], fillOpacity: 0.25, stroke: t.s[0], r: 2.5 }),
      Plot.tip(rows, Plot.pointer({ y: "label", x: metric, title: (d) => `${d.label} · ${d.qid} (${d.type})\n${metric}: ${d[metric]}` })),
    ],
  });
}

function costAccuracy(t, w) {
  const acc = Object.fromEntries(R.accuracy.by_arm.map((r) => [r.arm, r]));
  const rows = R.costs.per_arm.filter((p) => acc[p.arm].acc != null)
    .map((p) => ({ ...p, acc: acc[p.arm].acc, n: acc[p.arm].n, label: label(p.arm) }));
  return Plot.plot({
    ...base(t, w, { height: 280, marginLeft: 50, marginRight: 140 }),
    x: { label: "Total cost: ingest + 108 queries (USD) →", tickFormat: (d) => `$${d}`, domain: [0, 26] },
    y: { label: "↑ Accuracy", tickFormat: pct, domain: [0.9, 1] },
    marks: [
      gridX(t), gridY(t),
      Plot.dot(rows, { x: "total", y: "acc", r: 6, fill: t.s[0], stroke: t.surface, strokeWidth: 2 }),
      Plot.text(rows, { x: "total", y: "acc", text: "label", dx: 10, textAnchor: "start", fill: t.ink }),
      Plot.tip(rows, Plot.pointer({ x: "total", y: "acc", title: (d) =>
        `${d.label}\n${d.correct}/${d.n} correct\ningest $${d.ingest_cost.toFixed(2)} + queries $${d.query_cost.toFixed(2)}\ncost per correct answer ${d.cost_per_correct == null ? "n/a" : `$${d.cost_per_correct.toFixed(3)}`}` })),
    ],
  });
}

// ---------------------------------------------------------------------------- health
function healthMetric(t, w, { metric, title }) {
  const rows = R.health.filter((r) => r[metric] != null).map((r) => ({ ...r, label: label(r.arm) }));
  const arms = ARMS.filter((a) => rows.some((r) => r.arm === a));
  const ends = arms.map((a) => rows.filter((r) => r.arm === a).at(-1));
  // spread end labels that would overlap
  const sorted = [...ends].sort((a, b) => a[metric] - b[metric]);
  const span = Math.max(...rows.map((r) => r[metric])) - Math.min(0, ...rows.map((r) => r[metric])) || 1;
  const minGap = span * 0.07;
  sorted.forEach((e, i) => { e._y = i && e[metric] - sorted[i - 1]._y < minGap ? sorted[i - 1]._y + minGap : e[metric]; });
  return Plot.plot({
    ...base(t, w, { height: 220, marginLeft: 56, marginRight: 70 }),
    x: { domain: [4, 26], ticks: [4, 12, 26], label: "Week →" },
    y: { label: `↑ ${title}`, ticks: 4, zero: true,
      ...(metric.startsWith("fact_recall") ? { domain: [0, 1] } : {}),
      ...(metric.startsWith("bytes") ? { tickFormat: (d) => `${Math.round(d / 1000)} kB` } : {}) },
    marks: [
      gridY(t),
      Plot.line(rows, { x: "week", y: metric, z: "arm", stroke: (d) => t.arm[d.arm], strokeWidth: 2 }),
      Plot.dot(rows, { x: "week", y: metric, fill: (d) => t.arm[d.arm], r: 4, stroke: t.surface, strokeWidth: 1.5 }),
      Plot.text(sorted, { x: "week", y: "_y", text: "arm", dx: 8, textAnchor: "start", fill: t.ink, fontWeight: 600 }),
      Plot.tip(rows, Plot.pointer({ x: "week", y: metric, title: (d) => `${d.label}, week ${d.week}\n${title}: ${d[metric]}` })),
    ],
  });
}

// ---------------------------------------------------------------------------- corpus
function sourcesPerWeek(t, w) {
  const rows = R.corpus.sources_per_week;
  return Plot.plot({
    ...base(t, w, { height: 200, marginLeft: 40 }),
    x: { label: "Week →", tickFormat: (d) => (d % 2 ? d : "") },
    y: { label: "↑ Source documents", grid: true },
    marks: [
      Plot.barY(rows, { x: "week", y: "n", fill: t.s[0], rx: 3, insetLeft: 1, insetRight: 1 }),
      Plot.tip(rows, Plot.pointerX({ x: "week", y: "n", title: (d) => `week ${d.week}: ${d.n} documents` })),
    ],
  });
}

function questionMix(t, w) {
  const rows = R.corpus.questions_by_checkpoint_type.filter((r) => r.checkpoint === 26).map((r) => ({ ...r, tl: TYPE_LABEL[r.type] }));
  return Plot.plot({
    ...base(t, w, { height: 220, marginLeft: 90 }),
    x: { label: "Questions asked at week 26 →", grid: true },
    y: { domain: R.types.map((x) => TYPE_LABEL[x]), label: null },
    marks: [
      Plot.barX(rows, { y: "tl", x: "n", fill: (d) => (d.type === "aggregation" ? t.s[1] : t.s[0]), rx: 4, insetTop: 3, insetBottom: 3 }),
      Plot.text(rows, { y: "tl", x: "n", text: "n", dx: 6, textAnchor: "start", fill: t.ink }),
      Plot.tip(rows, Plot.pointerY({ y: "tl", x: "n", title: (d) => `${d.tl}: ${d.n} questions` })),
    ],
  });
}

const KINDS = {
  "acc-by-arm": accByArm, "type-heatmap": typeHeatmap, "agg-matrix": aggMatrix, "agg-scatter": aggScatter,
  forest, posterior, power: powerCurves, "cum-ingest": cumIngest, "weekly-minutes": weeklyMinutes,
  "i1-stages": i1Stages, "query-box": queryBox, "cost-accuracy": costAccuracy, health: healthMetric,
  "sources-per-week": sourcesPerWeek, "question-mix": questionMix,
};

export function render(kind, opts, width) {
  const f = KINDS[kind];
  if (!f) throw new Error(`unknown chart ${kind}`);
  return f(theme(), Math.max(320, Math.min(width, 1000)), opts);
}
