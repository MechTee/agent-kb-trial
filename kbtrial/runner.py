"""Build a store for one arm (weekly ingest) and query its snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import manifest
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


def _cmd(template: List[str], prompt: str, extra_tools: Optional[List[str]] = None,
         model: Optional[str] = None, model_flag: Optional[str] = None) -> List[str]:
    """Fill a harness command template. `extra_tools` (an arm's own tools, such as W1's skills) are appended
    to the value after `--allowedTools`; templates without that flag are left as they are. `model` is passed
    with the harness's `model_flag`."""
    cmd = [a.replace("{prompt}", prompt).replace("{python}", sys.executable) for a in template]
    if model and model_flag:
        cmd += [model_flag, model]
    if extra_tools and "--allowedTools" in cmd:
        i = cmd.index("--allowedTools") + 1
        cmd[i] = ",".join([cmd[i], *extra_tools])
    return cmd


def _extra_tools(arm: Dict[str, Any], harness: str, phase: str) -> List[str]:
    return list(arm.get("extra_allowed_tools", {}).get(harness, {}).get(phase, []))


def _tools_bin(run_dir: Path) -> Optional[Path]:
    """An arm's setup may install command-line tools into <run>/tools/bin (outside the store and its
    snapshots); agents of that run get it on PATH."""
    b = run_dir / "tools" / "bin"
    return b.resolve() if b.is_dir() else None


def _git(store: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="kbtrial", GIT_AUTHOR_EMAIL="kbtrial@localhost",
               GIT_COMMITTER_NAME="kbtrial", GIT_COMMITTER_EMAIL="kbtrial@localhost")
    # Never discover a parent checkout when a build is missing its own repository.
    return subprocess.run(["git", "--git-dir=.git", *args], cwd=store, env=env,
                          check=True, capture_output=True, text=True).stdout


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


def run_agent(cmd: List[str], cwd: Path, timeout: int, path_prepend: Optional[Path] = None,
              stdin: Optional[str] = None) -> Dict[str, Any]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if path_prepend:
        env["PATH"] = str(path_prepend) + os.pathsep + env.get("PATH", "")
    t0 = time.time()
    try:
        feed = {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, **feed)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = -9, (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    except FileNotFoundError as e:
        rc, out, err = 127, "", str(e)
    return {"rc": rc, "seconds": round(time.time() - t0, 2), "stdout": out, "stderr": err[-4000:], "usage": find_usage(out)}


# --------------------------------------------------------------------------- build
LIMIT_RE = re.compile(r"usage limit|hit your [^\n]*limit|rate limit|out of usage credits|overloaded", re.I)
BUILD_LOG_RE = re.compile(r"(?:setup|(?:ingest-w\d{2,}(?:-s\d+)?|post-w\d{2,})(?:-try\d+)?)\.json")


def agent_failed(r: Dict[str, Any]) -> bool:
    """A harness run failed: non-zero exit, or a JSON result flagged as an error (claude -p reports usage
    limits with is_error true)."""
    if r["rc"] != 0:
        return True
    try:
        o = json.loads(r["stdout"])
    except ValueError:
        return False
    return isinstance(o, dict) and o.get("is_error") is True


def _limited(r: Dict[str, Any]) -> bool:
    return bool(LIMIT_RE.search((r.get("stdout") or "")[-2000:] + (r.get("stderr") or "")))


def corpus_id(corpus: Path) -> str:
    """Content identity of a corpus: changes if it is regenerated with other settings in place."""
    h = hashlib.sha256()
    for name in ("world.json", "ledger.jsonl"):
        f = corpus / name
        h.update(name.encode() + b"\0" + (f.read_bytes() if f.exists() else b"") + b"\0")
    return h.hexdigest()[:16]


def _add_usage(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Sum two usage records (tokens, cost, turns); None stays None only if both are None."""
    out = {}
    for k in ("input_tokens", "output_tokens", "cost_usd", "turns"):
        x, y = a.get(k), b.get(k)
        out[k] = None if x is None and y is None else (x or 0) + (y or 0)
    return out


def _last_week(store: Path) -> int:
    error = f"incomplete store at {store}; start a new run directory"
    git_dir = store / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise SystemExit(error)
    try:
        root = Path(_git(store, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
        if root != store.resolve():
            raise SystemExit(error)
        subjects = _git(store, "log", "--first-parent", "--format=%s").splitlines()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(error) from exc
    if not subjects or subjects[-1] != "setup":
        raise SystemExit(error)
    for line in subjects:
        m = re.fullmatch(r"week (\d+)", line)
        if m:
            return int(m.group(1))
    return 0


def _reset_store(store: Path) -> int:
    last_week = _last_week(store)
    _git(store, "reset", "-q", "--hard")
    _git(store, "clean", "-q", "-fd")
    return last_week


def build(corpus: Path, arm_id: str, harness: str, run_dir: Path, weeks: Optional[int] = None,
          checkpoints=(4, 12, 26), timeout: int = 3600, resume: bool = False, retries: int = 0,
          retry_wait: int = 900, model: Optional[str] = None) -> Path:
    """Weekly ingest. A week is committed only if every agent call of that week succeeded; otherwise the
    store is reset to the last good week and, after `retries` attempts (waiting `retry_wait` seconds when
    the harness reports a usage limit), the build stops. `resume` continues a stopped build."""
    corpus = corpus.resolve()
    entry = manifest.frozen_entry(corpus)
    store = run_dir / "store"
    logs = run_dir / "logs"
    metadata = run_dir / "run.json"
    if entry is not None:
        for path in (run_dir, store, logs, run_dir / "tools"):
            if path.resolve().is_relative_to(corpus):
                raise SystemExit(f"{path} is inside frozen corpus {corpus.name!r}; use a run directory outside it")
    if os.path.lexists(store):
        if not resume:
            raise SystemExit(f"{store} exists; use a new run directory or --resume")
        if not store.is_dir() or not metadata.is_file():
            raise SystemExit(f"cannot resume {run_dir}: incomplete store or missing run.json; start a new run directory")
    else:
        earlier_run = (os.path.lexists(metadata) or any(BUILD_LOG_RE.fullmatch(p.name) for p in logs.glob("*.json"))
                       or any(p.name == "health.jsonl" or p.name.startswith(("answers-", "judged-", "audit-"))
                              for p in run_dir.glob("*.jsonl")))
        if resume and (entry is not None or earlier_run):
            raise SystemExit(f"cannot resume {run_dir}: store is missing at {store}; use a new run directory")
        if earlier_run:
            raise SystemExit(f"{run_dir} holds earlier run metadata or results; use a new run directory")
        resume = False

    with ExitStack() as stack:
        inputs, corpus_sha256 = corpus, None
        if entry is not None:
            # Verify the exact tree used for ingest, not the live directory it was copied from.
            inputs = stack.enter_context(manifest.snapshot(corpus))
            corpus_sha256 = manifest.verify(inputs, entry)
        return _build(inputs, corpus, corpus_sha256, arm_id, harness, run_dir, weeks, checkpoints,
                      timeout, resume, retries, retry_wait, model)


def _build(corpus: Path, original_corpus: Path, corpus_sha256: Optional[str], arm_id: str, harness: str,
           run_dir: Path, weeks: Optional[int], checkpoints, timeout: int, resume: bool, retries: int,
           retry_wait: int, model: Optional[str]) -> Path:
    arm = load_arm(arm_id)
    h = load_harness(harness)
    world = json.loads((corpus / "world.json").read_text(encoding="utf-8"))
    weeks = weeks or world["weeks"]
    store = run_dir / "store"
    logs = run_dir / "logs"
    if resume:
        meta = json.loads((run_dir / "run.json").read_text())
        if (meta["arm"], meta["harness"], meta.get("ingest_model")) != (arm_id, harness, model):
            raise SystemExit(f"{run_dir} was built with {meta['arm']}/{meta['harness']}/{meta.get('ingest_model')}")
        same = (meta["corpus_id"] == corpus_id(corpus)) if meta.get("corpus_id") \
            else Path(meta["corpus"]).resolve() == original_corpus  # runs from before corpus_id was recorded
        if not same:
            raise SystemExit(f"{run_dir} was built from a different corpus ({meta['corpus']}); "
                             f"resume it with the same, unchanged corpus or start a new run directory")
        if meta.get("corpus_sha256") != corpus_sha256:
            raise SystemExit(f"{run_dir} was built with a different corpus freeze status or checksum; "
                             "start a new run directory")
        if corpus_sha256 is not None and meta.get("snapshot_verified") is not True:
            raise SystemExit(f"{run_dir} was not built from a verified corpus snapshot; start a new run directory")
        first = _reset_store(store) + 1
    else:
        shutil.copytree(arm["dir"] / "template", store)
        logs.mkdir(parents=True, exist_ok=True)
        meta = {"arm": arm_id, "harness": harness, "corpus": str(original_corpus),
                "corpus_id": corpus_id(corpus), "corpus_sha256": corpus_sha256, "weeks": weeks,
                "checkpoints": list(checkpoints), "ingest_model": model}
        if world.get("difficulty") == "structural":
            rates = json.loads((corpus / "rates.json").read_text(encoding="utf-8"))
            if "reworded_questions" in rates:
                meta["requires_question_text"] = True
        if corpus_sha256 is not None:
            meta["snapshot_verified"] = True
        (run_dir / "run.json").write_text(json.dumps(meta, indent=1))
        _git(store, "init", "-q", "-b", "main")
        if arm.get("setup"):
            r = run_agent(arm["setup"], store, timeout)
            (logs / "setup.json").write_text(json.dumps(r, indent=1))
            if r["rc"] != 0:
                raise SystemExit(f"setup failed: {r['stderr'][-500:]}")
        _git(store, "add", "-A")
        _git(store, "commit", "-q", "--allow-empty", "-m", "setup")
        first = 1
    logs.mkdir(parents=True, exist_ok=True)
    prompt_t = (ROOT / "prompts" / "ingest.md").read_text(encoding="utf-8")
    tools = _extra_tools(arm, harness, "ingest")
    tbin = _tools_bin(run_dir)

    def attempt(week: int, n: int) -> Optional[Dict[str, Any]]:
        """Run one week's ingest; return the failing harness result, or None on success."""
        sfx = f"-try{n}" if n else ""
        src = corpus / "sources" / f"week-{week:02d}"
        dst = store / arm["inbox"] / f"week-{week:02d}"
        if not src.exists() or not any(src.iterdir()):
            if any(s["week"] == week for s in world["sources"]):
                raise SystemExit(f"missing scheduled sources for week {week:02d} in {src}")
            # No deliveries: still commit and tag this week's unchanged snapshot.
            return None
        shutil.copytree(src, dst)
        fmt = dict(week=week, inbox=arm["inbox"], date_from=week_date(week, 0).isoformat(),
                   date_to=week_date(week, 6).isoformat())
        calls = []
        if arm["ingest"] == "agent":
            prompt = prompt_t.format(**fmt) + ("\n" + arm["ingest_instruction"] if arm.get("ingest_instruction") else "")
            calls.append((f"ingest-w{week:02d}", _cmd(h["cmd"], prompt, tools, model, h.get("model_flag")), tbin))
        elif arm["ingest"] == "stages":
            for i, stage in enumerate(arm["stages"], 1):
                prompt = (prompt_t.format(**fmt) + f"\nRun only the stage described in `{stage}` for week {week:02d}"
                          f" (write week-{week:02d} outputs). Read AGENTS.md for the store rules.")
                calls.append((f"ingest-w{week:02d}-s{i}", _cmd(h["cmd"], prompt, tools, model, h.get("model_flag")), tbin))
        for c in arm.get("post_ingest", []):
            calls.append((f"post-w{week:02d}", c, None))
        for name, cmd, pp in calls:
            r = run_agent(cmd, store, timeout, pp)
            (logs / f"{name}{sfx}.json").write_text(json.dumps(r, indent=1))
            if agent_failed(r):
                return r
        return None

    for week in range(first, weeks + 1):
        for n in range(retries + 1):
            fail = attempt(week, n)
            if fail is None:
                break
            _reset_store(store)  # drop the failed week's partial edits and inbox copy
            if n < retries:
                time.sleep(retry_wait if _limited(fail) else 5)
        else:
            tail = (fail.get("stdout") or "")[-300:] or fail.get("stderr", "")[-300:]
            raise SystemExit(f"week {week:02d} failed after {retries + 1} attempt(s); store is at week "
                             f"{week - 1:02d}. Fix the cause and rerun with --resume.\n{tail}")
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


def full_context(snap: Path) -> str:
    """Every file of a snapshot, headed by its relative path, in path order. AGENTS.md and hidden files are
    left out: they tell an agent how to use tools, and the full-context condition has none."""
    parts = []
    for p in sorted(snap.rglob("*")):
        rel = p.relative_to(snap)
        if not p.is_file() or rel.as_posix() == "AGENTS.md" or any(x.startswith(".") for x in rel.parts):
            continue
        parts.append(f"=== {rel.as_posix()} ===\n{p.read_text(encoding='utf-8', errors='replace').rstrip()}\n")
    return "\n".join(parts)


def snapshot(store: Path, tag: str, dest: Path) -> Path:
    """Export a tag without .git, so agents cannot read history."""
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "archive", tag], cwd=store, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
    return dest


CONDITIONS = ("tools", "curated-only", "full-context")


def stem(harness: str, condition: str = "tools") -> str:
    """File-name stem of one query condition's answers, verdicts and audit sheet in a run directory."""
    if condition not in CONDITIONS:
        raise SystemExit(f"unknown condition {condition!r}; choose one of {', '.join(CONDITIONS)}")
    return harness if condition == "tools" else f"{harness}-{condition}"


def ask(run_dir: Path, qfile: Path, harness: str, jobs: int = 1, timeout: int = 900, limit: Optional[int] = None,
        retries: int = 0, retry_wait: int = 900, model: Optional[str] = None, condition: str = "tools") -> Path:
    """Ask each question once in a fresh snapshot. Failed harness runs are kept in the file (flagged
    `error`) but do not count as done, so a rerun asks them again; the rerun replaces them.

    `condition`: "tools" (the agent searches the snapshot), "curated-only" (as tools, with the arm's raw
    folders, `curated_exclude`, removed from the snapshot) or "full-context" (every file of the snapshot is
    put into the prompt and the agent gets no tools)."""
    h = load_harness(harness)
    store = run_dir / "store"
    meta = json.loads((run_dir / "run.json").read_text())
    arm = load_arm(meta["arm"])
    out_path = run_dir / f"answers-{stem(harness, condition)}.jsonl"
    if condition == "curated-only" and not arm.get("curated_exclude"):
        raise SystemExit(f"arm {meta['arm']} has no curated layer (empty curated_exclude); curated-only does not apply")
    if condition == "full-context" and arm.get("curated_exclude"):
        raise SystemExit(f"full-context is the raw sources alone: run it on a raw-dump arm (R0), not {meta['arm']}, "
                         f"whose curated pages would enter the prompt and the ceiling verdict")
    full = condition == "full-context"
    if full and "full_cmd" not in h:
        raise SystemExit(f"harness {harness} has no full_cmd in harnesses.json; full-context cannot run with it")
    tools = [] if full else _extra_tools(arm, harness, "query")
    tbin = None if full else _tools_bin(run_dir)
    qs = qmod.load(qfile)
    tags = set(_git(store, "tag").split())
    prompt_t = (ROOT / "prompts" / ("query-full.md" if full else "query.md")).read_text(encoding="utf-8")
    kept: List[Dict[str, Any]] = []
    if out_path.exists():
        rows = [json.loads(l) for l in out_path.read_text().splitlines() if l.strip()]
        other = sorted({str(r.get("query_model")) for r in rows if r.get("query_model") != model})
        if other:
            raise SystemExit(f"{out_path} holds answers from query model {', '.join(other)}, not {model}; "
                             f"answers from different models must not be mixed: move that file away or use another run directory")
        kept = [r for r in rows if not r.get("error") and r.get("rc", 0) == 0]
        qmod.check_recorded({q.id: q for q in qs}, kept, run_dir, qfile)
        if len(kept) != len(rows):  # drop failed rows; they are asked again below
            out_path.write_text("".join(json.dumps(r, ensure_ascii=True) + "\n" for r in kept), encoding="utf-8")
    done = {r["qid"] for r in kept}
    todo = [q for q in qs if f"cp-{q.checkpoint:02d}" in tags and q.id not in done]
    if limit:
        todo = todo[:limit]
    snaps: Dict[int, Path] = {}
    tmp_root = Path(tempfile.mkdtemp(prefix="kbt-"))
    for cp in sorted({q.checkpoint for q in todo}):
        snaps[cp] = snapshot(store, f"cp-{cp:02d}", tmp_root / f"snap-{cp:02d}")
        if condition == "curated-only":
            for d in arm["curated_exclude"]:
                shutil.rmtree(snaps[cp] / d, ignore_errors=True)
    contexts = {cp: full_context(s) for cp, s in snaps.items()} if full else {}

    def call(prompt: str, work: Path) -> Dict[str, Any]:
        if full:  # the prompt is too large for argv; the agent runs in an empty directory
            return run_agent(_cmd(h["full_cmd"], "", None, model, h.get("model_flag")), work, timeout, None, stdin=prompt)
        return run_agent(_cmd(h["query_cmd"], prompt, tools, model, h.get("model_flag")), work, timeout, tbin)

    def one(q):
        work = tmp_root / f"q-{q.id}"
        if full:
            work.mkdir()
        else:
            shutil.copytree(snaps[q.checkpoint], work)
        prompt = prompt_t.format(question=q.text, today=week_date(q.checkpoint, 4).isoformat(),
                                 context=contexts.get(q.checkpoint, ""))
        usage: Dict[str, Any] = {}
        seconds = 0.0
        attempts = 0
        for n in range(retries + 1):
            r = call(prompt, work)
            attempts += 1
            usage = _add_usage(usage, r["usage"] or {})  # failed attempts cost tokens and time too
            seconds += r["seconds"]
            if not agent_failed(r):
                break
            if n < retries:
                time.sleep(retry_wait if _limited(r) else 5)  # waiting is not counted in seconds
        shutil.rmtree(work, ignore_errors=True)
        a = parse_answer(r["stdout"])
        return {"qid": q.id, "arm": meta["arm"], "harness": harness, "run": run_dir.name, "checkpoint": q.checkpoint,
                "question": q.text,
                "type": q.type, "condition": condition, **a, "query_model": model, "ingest_model": meta.get("ingest_model"),
                "rc": r["rc"], "error": agent_failed(r), "seconds": round(seconds, 2),
                "attempts": attempts, "usage": usage, "stderr_tail": r["stderr"][-300:]}

    with open(out_path, "a", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        for res in ex.map(one, todo):
            f.write(json.dumps(res, ensure_ascii=True) + "\n")
            f.flush()
    shutil.rmtree(tmp_root, ignore_errors=True)
    return out_path
