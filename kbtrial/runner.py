"""Build a store for one arm (weekly ingest) and query its snapshots."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import questions as qmod
from .world import week_date

ROOT = Path(__file__).resolve().parent.parent


def load_arm(arm: str) -> Dict[str, Any]:
    d = ROOT / "arms" / arm
    cfg = json.loads((d / "arm.json").read_text(encoding="utf-8"))
    cfg["dir"] = d
    cfg["id"] = arm
    return cfg


def load_harness(name: str) -> Dict[str, Any]:
    return json.loads((ROOT / "harnesses.json").read_text(encoding="utf-8"))[name]


def _cmd(template: List[str], prompt: str) -> List[str]:
    return [a.replace("{prompt}", prompt).replace("{python}", sys.executable) for a in template]


def _git(store: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="kbtrial", GIT_AUTHOR_EMAIL="kbtrial@localhost",
               GIT_COMMITTER_NAME="kbtrial", GIT_COMMITTER_EMAIL="kbtrial@localhost")
    return subprocess.run(["git", *args], cwd=store, env=env, check=True, capture_output=True, text=True).stdout


def find_usage(text: str) -> Dict[str, Any]:
    """Best-effort token and cost extraction from JSON / JSONL harness output."""
    usage: Dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "cost_usd": None, "turns": None}

    def walk(o):
        if isinstance(o, dict):
            u = o.get("usage")
            if isinstance(u, dict):
                usage["input_tokens"] += int(u.get("input_tokens", 0) or 0) + int(u.get("cache_read_input_tokens", 0) or 0) \
                    + int(u.get("cache_creation_input_tokens", 0) or 0)
                usage["output_tokens"] += int(u.get("output_tokens", 0) or 0)
            for k in ("total_cost_usd", "cost_usd"):
                if isinstance(o.get(k), (int, float)):
                    usage["cost_usd"] = (usage["cost_usd"] or 0) + o[k]
            if isinstance(o.get("num_turns"), int):
                usage["turns"] = o["num_turns"]
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    whole = text.strip()
    if whole.startswith("{") or whole.startswith("["):
        try:
            walk(json.loads(whole))
            return usage  # one complete JSON payload; do not count it again line by line
        except ValueError:
            pass
    for line in text.splitlines():  # JSONL event stream
        line = line.strip()
        if line.startswith("{") or line.startswith("["):
            try:
                walk(json.loads(line))
            except ValueError:
                continue
    return usage


def run_agent(cmd: List[str], cwd: Path, timeout: int) -> Dict[str, Any]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = -9, (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    except FileNotFoundError as e:
        rc, out, err = 127, "", str(e)
    return {"rc": rc, "seconds": round(time.time() - t0, 2), "stdout": out, "stderr": err[-4000:], "usage": find_usage(out)}


# --------------------------------------------------------------------------- build
def build(corpus: Path, arm_id: str, harness: str, run_dir: Path, weeks: Optional[int] = None,
          checkpoints=(4, 12, 26), timeout: int = 3600) -> Path:
    arm = load_arm(arm_id)
    h = load_harness(harness)
    world = json.loads((corpus / "world.json").read_text(encoding="utf-8"))
    weeks = weeks or world["weeks"]
    store = run_dir / "store"
    logs = run_dir / "logs"
    if store.exists():
        raise SystemExit(f"{store} exists; use a new run directory")
    shutil.copytree(arm["dir"] / "template", store)
    logs.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps({"arm": arm_id, "harness": harness, "corpus": str(corpus),
                                                   "weeks": weeks, "checkpoints": list(checkpoints)}, indent=1))
    _git(store, "init", "-q", "-b", "main")
    if arm.get("setup"):
        r = run_agent(arm["setup"], store, timeout)
        (logs / "setup.json").write_text(json.dumps(r, indent=1))
        if r["rc"] != 0:
            raise SystemExit(f"setup failed: {r['stderr'][-500:]}")
    _git(store, "add", "-A")
    _git(store, "commit", "-q", "--allow-empty", "-m", "setup")
    prompt_t = (ROOT / "prompts" / "ingest.md").read_text(encoding="utf-8")

    for week in range(1, weeks + 1):
        src = corpus / "sources" / f"week-{week:02d}"
        dst = store / arm["inbox"] / f"week-{week:02d}"
        if src.exists():
            shutil.copytree(src, dst)
        fmt = dict(week=week, inbox=arm["inbox"], date_from=week_date(week, 0).isoformat(),
                   date_to=week_date(week, 6).isoformat())
        if arm["ingest"] == "agent":
            prompt = prompt_t.format(**fmt) + ("\n" + arm["ingest_instruction"] if arm.get("ingest_instruction") else "")
            r = run_agent(_cmd(h["cmd"], prompt), store, timeout)
            (logs / f"ingest-w{week:02d}.json").write_text(json.dumps(r, indent=1))
        elif arm["ingest"] == "stages":
            for i, stage in enumerate(arm["stages"], 1):
                prompt = (prompt_t.format(**fmt) + f"\nRun only the stage described in `{stage}` for week {week:02d}"
                          f" (write week-{week:02d} outputs). Read AGENTS.md for the store rules.")
                r = run_agent(_cmd(h["cmd"], prompt), store, timeout)
                (logs / f"ingest-w{week:02d}-s{i}.json").write_text(json.dumps(r, indent=1))
        for c in arm.get("post_ingest", []):
            r = run_agent(c, store, timeout)
            (logs / f"post-w{week:02d}.json").write_text(json.dumps(r, indent=1))
        _git(store, "add", "-A")
        _git(store, "commit", "-q", "--allow-empty", "-m", f"week {week:02d}")
        if week in checkpoints or week == weeks:
            _git(store, "tag", "-f", f"cp-{week:02d}")
    return store


# --------------------------------------------------------------------------- ask
ANSWER_RE = re.compile(r"\{[^{}]*\"answer\"[^{}]*\}", re.S)


def parse_answer(text: str) -> Dict[str, Any]:
    """Find the agent's final JSON answer, also inside JSON-wrapped or JSONL harness output."""
    wrapped: List[str] = []
    events: List[str] = []
    try:  # claude --output-format json wraps the reply in {"result": "..."}
        o = json.loads(text)
        if isinstance(o, dict) and isinstance(o.get("result"), str):
            wrapped.append(o["result"])
    except ValueError:
        pass
    for line in text.splitlines():  # JSONL event streams (codex --json, pi --mode json)
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        for k in ("text", "message", "result", "content"):
            if isinstance(ev.get(k), str):
                events.append(ev[k])
        item = ev.get("item")
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            events.append(item["text"])
    for c in wrapped + list(reversed(events)) + [text]:
        for m in reversed(ANSWER_RE.findall(c)):
            try:
                a = json.loads(m)
            except ValueError:
                continue
            return {"answer": str(a.get("answer", "")), "citations": list(a.get("citations", []) or []),
                    "abstain": bool(a.get("abstain", False)), "parsed": True}
    return {"answer": text[-500:], "citations": [], "abstain": False, "parsed": False}


def snapshot(store: Path, tag: str, dest: Path) -> Path:
    """Export a tag without .git, so agents cannot read history."""
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "archive", tag], cwd=store, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
    return dest


def ask(run_dir: Path, qfile: Path, harness: str, jobs: int = 1, timeout: int = 900, limit: Optional[int] = None) -> Path:
    h = load_harness(harness)
    store = run_dir / "store"
    meta = json.loads((run_dir / "run.json").read_text())
    qs = qmod.load(qfile)
    tags = set(_git(store, "tag").split())
    prompt_t = (ROOT / "prompts" / "query.md").read_text(encoding="utf-8")
    out_path = run_dir / f"answers-{harness}.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(l)["qid"] for l in out_path.read_text().splitlines() if l.strip()}
    todo = [q for q in qs if f"cp-{q.checkpoint:02d}" in tags and q.id not in done]
    if limit:
        todo = todo[:limit]
    snaps: Dict[int, Path] = {}
    tmp_root = Path(tempfile.mkdtemp(prefix="kbt-"))
    for cp in sorted({q.checkpoint for q in todo}):
        snaps[cp] = snapshot(store, f"cp-{cp:02d}", tmp_root / f"snap-{cp:02d}")

    def one(q):
        work = tmp_root / f"q-{q.id}"
        shutil.copytree(snaps[q.checkpoint], work)
        prompt = prompt_t.format(question=q.text, today=week_date(q.checkpoint, 4).isoformat())
        r = run_agent(_cmd(h["query_cmd"], prompt), work, timeout)
        shutil.rmtree(work, ignore_errors=True)
        a = parse_answer(r["stdout"])
        return {"qid": q.id, "arm": meta["arm"], "harness": harness, "run": run_dir.name, "checkpoint": q.checkpoint,
                "type": q.type, **a, "rc": r["rc"], "seconds": r["seconds"], "usage": r["usage"],
                "stderr_tail": r["stderr"][-300:]}

    with open(out_path, "a", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        for res in ex.map(one, todo):
            f.write(json.dumps(res, ensure_ascii=True) + "\n")
            f.flush()
    shutil.rmtree(tmp_root, ignore_errors=True)
    return out_path
