"""Store-health metrics for a snapshot: size, schema, links, duplicates, misfiling, fact recall."""

from __future__ import annotations

import difflib
import json
import posixpath
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from .runner import load_arm, snapshot
from .world import Fact

WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MDLINK = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")
SKIP_NAMES = {"AGENTS.md", "README.md", "CONTEXT.md", ".gitkeep"}


def frontmatter(text: str) -> Dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    fm = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w\-]*)\s*:\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip()
    return fm


def _pages(root: Path, exclude: List[str]) -> Dict[str, str]:
    pages = {}
    for p in root.rglob("*.md"):
        rel = p.relative_to(root).as_posix()
        if p.name in SKIP_NAMES or any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in exclude):
            continue
        pages[rel] = p.read_text(encoding="utf-8", errors="replace")
    return pages


def _resolve(link: str, frm: str, pages: Dict[str, str]) -> str:
    link = link.strip()
    cands = []
    if link.startswith("/"):
        cands.append(link.lstrip("/"))
    else:
        base = posixpath.dirname(frm)
        cands.append(posixpath.normpath(posixpath.join(base, link)) if base else posixpath.normpath(link))
        cands.append(posixpath.normpath(link))
    out = []
    for c in cands:
        c = c if c.endswith(".md") else c + ".md"
        out.append(c)
    for c in out:
        if c in pages:
            return c
    stem = Path(link).name
    stem = stem[:-3] if stem.endswith(".md") else stem
    hits = [p for p in pages if Path(p).stem == stem]  # Obsidian shortest-path links
    return hits[0] if len(hits) == 1 else ""


def health(root: Path, arm_id: str, facts: List[Fact], week: int) -> Dict:
    arm = load_arm(arm_id)
    exclude = arm.get("curated_exclude", [])
    curated = _pages(root, exclude)
    everything = _pages(root, [])
    req = arm.get("required_frontmatter", [])
    tkey = arm.get("type_key")
    tfold = arm.get("type_folders", {})

    schema_viol = 0
    misfiled = 0
    links_total = broken = one_way = 0
    out_links: Dict[str, set] = defaultdict(set)
    for rel, text in curated.items():
        fm = frontmatter(text)
        if req and rel not in ("index.md", "log.md", "hot.md"):
            schema_viol += sum(1 for k in req if not fm.get(k))
        if tkey and tfold and fm.get(tkey):
            want = tfold.get(fm[tkey].strip("'\""))
            if want and not rel.startswith(want + "/"):
                misfiled += 1
        for link in WIKILINK.findall(text) + MDLINK.findall(text):
            if link.startswith("http"):
                continue
            links_total += 1
            tgt = _resolve(link, rel, everything)
            if not tgt:
                broken += 1
            elif tgt in curated:
                out_links[rel].add(tgt)
    for a, tgts in out_links.items():
        for b in tgts:
            if b not in ("index.md", "log.md") and a not in ("index.md", "log.md") and a not in out_links.get(b, set()):
                one_way += 1

    # near-duplicate pages by name within the curated layer
    names = sorted({(Path(p).parent.as_posix(), Path(p).stem.lower()) for p in curated})
    dup = 0
    by_dir = defaultdict(list)
    for d, n in names:
        by_dir[d].append(re.sub(r"^\d{4}-\d{2}-\d{2}-?", "", n))
    for d, ns in by_dir.items():
        for i in range(len(ns)):
            for j in range(i + 1, len(ns)):
                if not ns[i] or not ns[j] or re.findall(r"\d+", ns[i]) != re.findall(r"\d+", ns[j]):
                    continue  # different ids or dates are different things
                if difflib.SequenceMatcher(None, ns[i], ns[j]).ratio() > 0.9:
                    dup += 1

    # fact recall: a current fact counts as recalled if its value appears in a page that also names its subject
    cur: Dict[Tuple[str, str], Fact] = {}
    for f in facts:
        if f.week <= week:
            k = (f.subject, f.attribute)
            if k not in cur or (f.date, f.id) >= (cur[k].date, cur[k].id):
                cur[k] = f

    def recalled(layer: Dict[str, str]) -> float:
        if not cur:
            return 0.0
        low = [t.lower() for t in layer.values()]
        hit = 0
        for f in cur.values():
            subj = f.subject.split(":", 1)[1].lower()
            vals = [f.value.lower()] + [a.lower() for a in f.aliases]
            if any(subj in t and any(v in t for v in vals) for t in low):
                hit += 1
        return round(hit / len(cur), 4)

    n = max(1, len(curated))
    return {
        "arm": arm_id, "week": week, "pages": len(curated), "files_total": len(everything),
        "bytes_curated": sum(len(t) for t in curated.values()),
        "schema_violations_per_100": round(100 * schema_viol / n, 2),
        "misfiled_per_100": round(100 * misfiled / n, 2),
        "links": links_total, "broken_links": broken, "one_way_links": one_way,
        "near_duplicates": dup,
        "fact_recall_curated": recalled(curated) if exclude else None,
        "fact_recall_all": recalled(everything),
    }


def health_run(run_dir: Path, ledger: Path) -> Path:
    meta = json.loads((run_dir / "run.json").read_text())
    facts = [Fact(**json.loads(l)) for l in ledger.read_text().splitlines() if l.strip()]
    store = run_dir / "store"
    tags = sorted(t for t in subprocess.run(["git", "tag"], cwd=store, capture_output=True, text=True).stdout.split() if t.startswith("cp-"))
    out = run_dir / "health.jsonl"
    with open(out, "w") as f, tempfile.TemporaryDirectory() as tmp:
        for t in tags:
            snap = snapshot(store, t, Path(tmp) / t)
            row = health(snap, meta["arm"], facts, int(t[3:]))
            row["run"] = run_dir.name
            f.write(json.dumps(row) + "\n")
    return out
