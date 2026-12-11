export const pct = (v, d = 1) => (v == null ? "–" : `${(100 * v).toFixed(d)}%`);
export const usd = (v, d = 2) => (v == null ? "–" : `$${v.toFixed(d)}`);
export const num = (v, d = 0) => (v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));
export const pval = (p) => (p == null ? "–" : p < 0.001 ? "< 0.001" : p.toFixed(3));
export const ARM_ORDER = ["R0", "W1", "W2", "O1", "I1"];
export const ARM_NAMES = { R0: "Raw dump", W1: "obsidian-wiki", W2: "Agent-first wiki", O1: "OKF bundle", I1: "ICM staged ingest" };
export const armLabel = (a) => `${a} ${ARM_NAMES[a]}`;
export const fix = (v, d = 1) => (v == null ? "n/a" : Number(v).toFixed(d));
