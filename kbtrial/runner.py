"""Build a store for one arm (weekly ingest) and query its snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import agents, contextual, layouts, manifest, sandbox
from . import questions as qmod
from .world import week_date

ROOT = Path(__file__).resolve().parent.parent


def load_arm(arm: str) -> Dict[str, Any]:
    d = ROOT / "arms" / arm
    cfg = json.loads((d / "arm.json").read_text(encoding="utf-8"))
    if "variant_of" in cfg:  # the same store with another instruction for the ingest
        return {**load_arm(cfg["variant_of"]), **cfg, "id": arm}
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
LIMIT_RE = re.compile(r"usage limit|hit your [^\n]*limit|rate.limit|out of usage credits|overloaded", re.I)
BUILD_LOG_RE = re.compile(r"(?:setup|(?:ingest-w\d{2,}(?:-s\d+)?|post-w\d{2,})(?:-try\d+)?)\.json")


def agent_failed(r: Dict[str, Any]) -> bool:
    """A harness run failed: non-zero exit, or a JSON result flagged as an error (claude -p reports usage
    limits with is_error true)."""
    if "error" in r:  # a sandboxed agent; its parser has already looked at the events
        return r["error"] is not None
    if r["rc"] != 0:
        return True
    try:
        o = json.loads(r["stdout"])
    except ValueError:
        return False
    return isinstance(o, dict) and o.get("is_error") is True


def _limited(r: Dict[str, Any]) -> bool:
    return bool(LIMIT_RE.search((r.get("stdout") or "")[-2000:] + (r.get("stderr") or "") + str(r.get("error") or "")))


def _in_sandbox(cmd: List[str], cwd: Path, timeout: int) -> Dict[str, Any]:
    """Run an arm's own script on a store, without network."""
    argv, env = sandbox.wrap(cmd, cwd, True, {}, network=False)
    p = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return {"rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr[-4000:]}


def corpus_id(corpus: Path) -> str:
    """Content identity of a corpus: changes if it is regenerated with other settings in place."""
    h = hashlib.sha256()
    for name in ("world.json", "ledger.jsonl"):
        f = corpus / name
        h.update(name.encode() + b"\0" + (f.read_bytes() if f.exists() else b"") + b"\0")
    return h.hexdigest()[:16]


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


def _check_origin(meta: Dict[str, Any], corpus: Path, original_corpus: Path, corpus_sha256: Optional[str], arm_id: str,
                  harness: str, run_dir: Path, model: Optional[str]) -> None:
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


def check_store(corpus: Path, arm_id: str, harness: str, run_dir: Path, model: Optional[str] = None) -> None:
    """Stop unless the store of `run_dir` comes from this arm, this harness and the corpus as it is now. Changes nothing."""
    corpus = corpus.resolve()
    meta, entry = json.loads((run_dir / "run.json").read_text()), manifest.frozen_entry(corpus)
    if entry is None:
        return _check_origin(meta, corpus, corpus, None, arm_id, harness, run_dir, model)
    with manifest.snapshot(corpus) as inputs:
        _check_origin(meta, inputs, corpus, manifest.verify(inputs, entry), arm_id, harness, run_dir, model)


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
        _check_origin(json.loads((run_dir / "run.json").read_text()), corpus, original_corpus, corpus_sha256, arm_id, harness, run_dir, model)
        first = _reset_store(store) + 1
    else:
        shutil.copytree(arm["dir"] / "template", store)
        logs.mkdir(parents=True, exist_ok=True)
        meta = {"arm": arm_id, "harness": harness, "corpus": str(original_corpus),
                "corpus_id": corpus_id(corpus), "corpus_sha256": corpus_sha256, "weeks": weeks,
                "checkpoints": list(checkpoints), "ingest_model": model}
        if "sandbox" in h:
            meta.update(harness_label=h["label"], harness_version=_version(h), seed=world["seed"], size_rung=world.get("size_rung"))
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
                   date_to=week_date(week, 6).isoformat(), count=len(list(dst.iterdir())),
                   files="\n".join(p.name for p in sorted(dst.iterdir())))
        calls = []
        prompt = "\n".join([prompt_t.format(**fmt), *filter(None, [arm.get("ingest_instruction"), h.get("ingest_note")])])
        name = f"ingest-w{week:02d}{sfx}"
        if arm["ingest"] == "ledger":
            layouts.write(arm["layout"], store, corpus, min(week, arm.get("stops_after", week)))
        elif arm["ingest"] == "context" or ("sandbox" in h and arm["ingest"] == "agent"):
            if arm["ingest"] == "context":
                r = contextual.situate(store, week, h)
                (logs / f"{name}.json").write_text(json.dumps(r, indent=1))
                return r if agent_failed(r) else None
            with tempfile.TemporaryDirectory(prefix="home-", dir=run_dir) as home:  # kept for this week's sessions only
                thread: Dict[str, Any] = {}
                for turn in range(MAX_TURNS):
                    part = f"{name}-part{turn + 1}" if turn else name
                    r = agents.work(h, CONTINUE if turn else prompt, store, True, tbin.parent if tbin else None, timeout,
                                    logs / f"{part}.trace.jsonl.gz", Path(home), resume=turn > 0)
                    r["usage"], thread = agents.used_since(h, r["usage"], thread), r["usage"]
                    r["complete"] = bool(_COMPLETE.search(r.get("text") or ""))
                    (logs / f"{part}.json").write_text(json.dumps(r, indent=1))
                    if agent_failed(r):
                        return r
                    if r["complete"]:
                        break
        elif arm["ingest"] == "agent":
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

    def attempts_logged(week: int) -> int:
        """A resumed build counts on, so that the logs of earlier attempts, and what they cost, are kept."""
        found = [re.fullmatch(r"(?:ingest|post)-w\d+(?:-s\d+)?(?:-try(\d+))?(?:-part\d+)?", f.stem) for f in logs.glob(f"*-w{week:02d}*.json")]
        return max((int(m[1] or 0) + 1 for m in found if m), default=0)

    for week in range(first, weeks + 1):
        before = attempts_logged(week)
        for n in range(before, before + retries + 1):
            fail = attempt(week, n)
            if fail is None:
                break
            _reset_store(store)  # drop the failed week's partial edits and inbox copy
            if n < before + retries:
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
# An agent may end its turn before a week's work is done. Then it gets the reply a user would give, in the same session.
# The rule is the same for every arm and agent, and every turn counts towards the cost.
MAX_TURNS = 12
_COMPLETE = re.compile(r"STATUS:\W*complete\b", re.I)
CONTINUE = """The work is not finished. Go on now: read what you have not read in full, and process every remaining file by the rules
in `AGENTS.md`. End your turn with the status line again."""



def trace_name(qid: str, attempt: int) -> str:
    """The file of one session. The row of an answer says how many attempts and waits it took; the last session gave the answer."""
    return f"{qid}{f'-try{attempt}' if attempt else ''}.jsonl.gz"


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
            value = a.get("answer", "")
            return {"answer": "; ".join(map(str, value)) if isinstance(value, list) else str(value),
                    "note": str(a.get("note") or ""), "citations": list(a.get("citations", []) or []),
                    "abstain": bool(a.get("abstain", False)), "parsed": True}
    return {"answer": text[-500:], "note": "", "citations": [], "abstain": False, "parsed": False}


def _version(h: Dict[str, Any]) -> str:
    out = subprocess.run([h["cmd"][0], "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return out.stdout.strip().splitlines()[-1] if out.stdout.strip() else "unknown"


def full_context(snap: Path, only: Optional[List[str]] = None) -> str:
    """Every file of a snapshot, headed by its relative path, in path order. AGENTS.md and hidden files are
    left out: they tell an agent how to use tools, and the full-context condition has none. `only` limits the
    files to these source ids."""
    parts = []
    for p in sorted(snap.rglob("*")):
        rel = p.relative_to(snap)
        if not p.is_file() or rel.as_posix() == "AGENTS.md" or any(x.startswith(".") for x in rel.parts):
            continue
        if only is not None and not re.search(rf"-(?:{'|'.join(only)})-", p.name):
            continue
        parts.append(f"=== {rel.as_posix()} ===\n{p.read_text(encoding='utf-8', errors='replace').rstrip()}\n")
    return "\n".join(parts)


def snapshot(store: Path, tag: str, dest: Path, without: Iterable[str] = ()) -> Path:
    """Export a tag without .git, so agents cannot read history. `without` names top-level folders to leave out."""
    dest.mkdir(parents=True, exist_ok=True)
    names = [n for n in _git(store, "ls-tree", "-z", "--name-only", tag).split("\0") if n and n not in without]
    if names:
        archive = subprocess.run(["git", "archive", tag, "--", *names], cwd=store, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
    return dest


CONDITIONS = ("tools", "curated-only", "full-context", "oracle", "closed-book")
CHAT_CONDITIONS = ("full-context", "oracle", "closed-book")  # one prompt, no tools
NOT_IN_ORACLE = ("provenance", "abstention")  # the evidence would be the answer, or there is none


def stem(harness: str, condition: str = "tools") -> str:
    """File-name stem of one query condition's answers, verdicts and audit sheet in a run directory."""
    if condition not in CONDITIONS:
        raise SystemExit(f"unknown condition {condition!r}; choose one of {', '.join(CONDITIONS)}")
    return harness if condition == "tools" else f"{harness}-{condition}"


class Asker:
    """The questions of one run under one condition.

    Failed harness runs are kept in the answer file (flagged `error`) but do not count as done, so a rerun asks
    them again. It moves their rows to `failed-….jsonl`, because they cost money all the same.

    `condition`: "tools" (the agent searches the snapshot), "curated-only" (as tools, with the arm's raw folders,
    `curated_exclude`, removed from the snapshot), or one prompt without tools: "full-context" (every file of the
    snapshot), "oracle" (only the sources a question's gold rests on) and "closed-book" (no file at all).

    A sandboxed agent cannot write to a snapshot, so all its questions share one. Other harnesses get a copy each."""

    def __init__(self, run_dir: Path, qfile: Path, harness: str, condition: str = "tools", model: Optional[str] = None,
                 timeout: int = 900, retries: int = 0, retry_wait: int = 900, patience: int = 0):
        """`patience`: how many times to wait out a provider's rate limit without using up a retry."""
        self.run_dir, self.harness, self.condition = run_dir, harness, condition
        self.timeout, self.retries, self.retry_wait, self.patience = timeout, retries, retry_wait, patience
        self.h = h = load_harness(harness)
        self.sandboxed = "sandbox" in h
        self.model = h["model"] if self.sandboxed else model
        self.meta = json.loads((run_dir / "run.json").read_text())
        self.arm = arm = load_arm(self.meta["arm"])
        self.out_path = run_dir / f"answers-{stem(harness, condition)}.jsonl"
        if condition == "curated-only" and not arm.get("curated_exclude"):
            raise SystemExit(f"arm {arm['id']} has no curated layer (empty curated_exclude); curated-only does not apply")
        if condition in CHAT_CONDITIONS and arm.get("curated_exclude"):
            raise SystemExit(f"{condition} rests on the raw sources alone: run it on a raw-dump arm (R0), not {arm['id']}, "
                             f"whose curated pages would enter the prompt and the ceiling verdict")
        self.chat = condition in CHAT_CONDITIONS
        if self.chat and "chat" not in h and "full_cmd" not in h:
            raise SystemExit(f"harness {harness} has no full_cmd in harnesses.json; {condition} cannot run with it")
        self.questions = [q for q in qmod.load(qfile) if condition != "oracle" or q.type not in NOT_IN_ORACLE]
        name = {"full-context": "query-full.md", "oracle": "query-full.md", "closed-book": "query-closed.md"}.get(condition, "query.md")
        self.prompt = (ROOT / "prompts" / name).read_text(encoding="utf-8")
        self.snaps: Dict[int, Path] = {}
        self.contexts: Dict[int, str] = {}
        self.locks: Dict[int, threading.Lock] = {q.checkpoint: threading.Lock() for q in self.questions}
        self.writing = threading.Lock()
        self.tmp = Path(tempfile.mkdtemp(prefix="snapshots-", dir=run_dir)).resolve()  # /tmp is often RAM
        kept: List[Dict[str, Any]] = []
        if self.out_path.exists():
            rows = [json.loads(l) for l in self.out_path.read_text().splitlines() if l.strip()]
            other = sorted({str(r.get("query_model")) for r in rows if r.get("query_model") != self.model})
            if other:
                raise SystemExit(f"{self.out_path} holds answers from query model {', '.join(other)}, not {self.model}; "
                                 f"answers from different models must not be mixed: move that file away or use another run directory")
            failed = lambda r: r.get("error") or r.get("rc", 0) != 0  # noqa: E731
            kept = [r for r in rows if not failed(r)]
            qmod.check_recorded({q.id: q for q in self.questions}, kept, run_dir, qfile)
            if len(kept) != len(rows):
                lines = lambda some: "".join(json.dumps(r, ensure_ascii=True) + "\n" for r in some)  # noqa: E731
                with open(run_dir / f"failed-{stem(harness, condition)}.jsonl", "a", encoding="utf-8") as f:
                    f.write(lines(filter(failed, rows)))
                self.out_path.write_text(lines(kept), encoding="utf-8")
        self.done = {r["qid"] for r in kept}

    def ready(self) -> List[qmod.Question]:
        """Questions without an answer whose checkpoint the store has reached."""
        tags = set(_git(self.run_dir / "store", "tag").split())
        return [q for q in self.questions if f"cp-{q.checkpoint:02d}" in tags and q.id not in self.done]

    def snapshot(self, cp: int) -> Path:
        with self.locks[cp]:
            if cp not in self.snaps:
                # curated-only drops the source documents; the arm keeps its tools and working files
                snap = snapshot(self.run_dir / "store", f"cp-{cp:02d}", self.tmp / f"snap-{cp:02d}",
                                self.arm["raw"] if self.condition == "curated-only" else ())
                for cmd in self.arm.get("prepare", ()):
                    r = _in_sandbox(cmd, snap, 1800)
                    if r["rc"] != 0:
                        raise SystemExit(f"{' '.join(cmd)} failed on {self.run_dir.name} cp-{cp:02d}: {r['stderr'][-500:]}")
                if self.condition == "full-context":
                    self.contexts[cp] = full_context(snap)
                self.snaps[cp] = snap
            return self.snaps[cp]

    def _call(self, q: qmod.Question, snap: Optional[Path], attempt: int) -> Dict[str, Any]:
        context = full_context(snap, q.gold_sources) if self.condition == "oracle" else self.contexts.get(q.checkpoint, "")
        prompt = self.prompt.format(question=q.text, today=week_date(q.checkpoint, 4).isoformat(), context=context)
        if self.condition == "curated-only":
            prompt += ("\nThe source documents have been removed. Everything you can use is in the curated part of the knowledge base; "
                       "a source can still be named by the id that the curated part gives.")
        if self.arm.get("query_instruction") and not self.chat:
            prompt += "\n" + self.arm["query_instruction"]
        if self.chat and "chat" in self.h:
            before, mark, after = prompt.rpartition("\nQuestion: ")
            return agents.chat(self.h, mark + after, before, self.timeout)
        tools = _tools_bin(self.run_dir)
        if self.sandboxed:
            trace = self.run_dir / "traces" / stem(self.harness, self.condition) / trace_name(q.id, attempt)
            return agents.work(self.h, prompt, snap, False, tools.parent if tools else None, self.timeout, trace)
        work = self.tmp / f"q-{q.id}"
        try:
            if self.chat:  # the prompt is too large for argv; the agent runs in an empty directory
                work.mkdir()
                return run_agent(_cmd(self.h["full_cmd"], "", None, self.model, self.h.get("model_flag")), work, self.timeout, None, stdin=prompt)
            shutil.copytree(snap, work)
            return run_agent(_cmd(self.h["query_cmd"], prompt, _extra_tools(self.arm, self.harness, "query"), self.model,
                                  self.h.get("model_flag")), work, self.timeout, tools)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def answer(self, q: qmod.Question) -> Dict[str, Any]:
        """Ask one question and append its row to the answer file."""
        snap = None if self.condition == "closed-book" else self.snapshot(q.checkpoint)
        usage: Dict[str, Any] = {}
        seconds = lost = 0.0
        attempts = waits = 0
        while True:
            r = self._call(q, snap, attempts + waits)
            if agent_failed(r) and _limited(r) and waits < self.patience:
                # The load of this experiment, not the arm, hit the limit: the attempt counts neither as a try nor as its cost.
                waits += 1
                lost += (r["usage"] or {}).get("cost_usd") or 0
                time.sleep(self.retry_wait * random.uniform(0.5, 1.5))
                continue
            attempts += 1
            usage = agents.add_usage(usage, r["usage"] or {})  # failed attempts cost tokens and time too
            seconds += r["seconds"]
            if not agent_failed(r) or attempts > self.retries:
                break
            time.sleep(self.retry_wait if _limited(r) else 5)  # waiting is not counted in seconds
        row = {"qid": q.id, "arm": self.meta["arm"], "harness": self.harness, "run": self.run_dir.name, "checkpoint": q.checkpoint,
               "question": q.text,
               "type": q.type, "condition": self.condition, **parse_answer(r["text"] if "text" in r else r["stdout"]),
               "query_model": self.model, "ingest_model": self.meta.get("ingest_model"),
               "rc": r["rc"], "error": agent_failed(r), "seconds": round(seconds, 2),
               "attempts": attempts, "waits": waits, "lost_usd": round(lost, 6), "usage": usage, "stderr_tail": (r["stderr"] or str(r.get("error") or ""))[-300:]}
        with self.writing:
            with open(self.out_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=True) + "\n")
            if not row["error"]:
                self.done.add(q.id)
        return row

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


def ask(run_dir: Path, qfile: Path, harness: str, jobs: int = 1, timeout: int = 900, limit: Optional[int] = None,
        retries: int = 0, retry_wait: int = 900, model: Optional[str] = None, condition: str = "tools") -> Path:
    """Ask every open question of a run once (see Asker)."""
    asker = Asker(run_dir, qfile, harness, condition, model, timeout, retries, retry_wait)
    try:
        todo = asker.ready()[:limit or None]
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
            for done in as_completed([ex.submit(asker.answer, q) for q in todo]):
                done.result()
        # answers arrive in any order; the file keeps the order of the questions
        order = {q.id: i for i, q in enumerate(asker.questions)}
        rows = [json.loads(l) for l in asker.out_path.read_text().splitlines()] if asker.out_path.exists() else []
        asker.out_path.write_text("".join(json.dumps(r, ensure_ascii=True) + "\n" for r in sorted(rows, key=lambda r: order[r["qid"]])),
                                  encoding="utf-8")
    finally:
        asker.close()
    return asker.out_path
