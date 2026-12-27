"""Run a whole plan: build every store, ask every question, as many at once as limits allow.

A plan (benchmark/plan.json) lists blocks in order of priority. Each block crosses corpora, arms and query conditions
for one agent. Questions of a checkpoint are asked as soon as a store reaches it, in one random order that is the same
for every arm: question 1 on all arms, then question 2 on all arms, and so on. If a budget ends a block early, what
is left out is therefore the same for every arm.

The run stops an agent's new work, not work in progress, when its budget is used up: money for API keys, a share of the
quota for subscriptions. Everything resumes where it stopped. A file control.json in the runs directory lowers the numbers
of the plan while it runs, e.g. {"min_free_mb": 6000, "agents": {"haiku": {"asks": 4}}}. Two processes can share a runs
directory if one only builds and the others only ask; the plan's "control" then names a file for each. The budget counts
what all of them spend there.
"""

from __future__ import annotations

import json
import random
import subprocess
import threading
import time
import traceback
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import runner

FRESH = 3  # seconds for which one look at the disk serves all workers; idle ones ask again and again


def _free_mb() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    return 0


def _usd(record: str) -> float:
    try:
        r = json.loads(record)
    except ValueError:  # another process is still writing it: the file will change once more and is read again
        return 0.0
    return ((r.get("usage") or {}).get("cost_usd") or 0) + (r.get("lost_usd") or 0)


def spent(root: Path, agent: str, known: Optional[Dict[Path, tuple]] = None) -> float:
    """List-price USD of everything an agent did under `root`, failed attempts and those lost to rate limits included.

    `known` keeps the sum of every file from one call to the next, so that only changed files are read.
    """
    known, total = {} if known is None else known, 0.0
    files = [*root.glob(f"*-{agent}/logs/*.json")]
    for condition in runner.CONDITIONS:
        for kind in ("answers", "failed"):
            files += root.glob(f"*/{kind}-{runner.stem(agent, condition)}.jsonl")
    for f in files:
        state = f.stat()
        stamp = state.st_size, state.st_mtime_ns
        if f not in known or known[f][0] != stamp:
            text = f.read_text()
            known[f] = stamp, sum(map(_usd, [text] if f.suffix == ".json" else text.splitlines()))
        total += known[f][1]
    return total


def sample(questions, corpus: str, checkpoint: int, size: Optional[int] = None) -> List[tuple]:
    """(position, question) of a checkpoint in the order of asking; `size` limits it to a subset with the same mix of types.

    The order depends on the world alone, so every arm gets the same questions, and a smaller sample is part of a larger one.
    Worlds with one question list in several sizes get the same questions through `same_questions_as` in the plan.
    """
    chosen = [x for x in questions if x.checkpoint == checkpoint]
    random.Random(f"{corpus}:{checkpoint}").shuffle(chosen)
    ranked = list(enumerate(chosen))
    if size:
        by_type = defaultdict(list)
        for pos, x in ranked:
            by_type[x.type].append((pos, x))
        share = size / len(chosen)
        ranked = sorted((p for rows in by_type.values() for p in rows[:max(1, round(len(rows) * share))]), key=lambda p: p[0])
    return ranked


class Matrix:
    def __init__(self, plan: Dict[str, Any], corpora: Path, root: Path):
        self.plan, self.corpora, self.root = plan, corpora, root
        self.agents = {name: dict(a, busy_builds=0, busy_asks=0, usd=0.0, looked=float("-inf"), used=None, paused_until=0.0, failures=0, why="")
                       for name, a in plan["agents"].items()}
        self.costs: Dict[Path, tuple] = {}
        self.lock = threading.Lock()
        self.builds: List[Dict[str, Any]] = []
        self.queues: List[Dict[str, Any]] = []
        self.askers: Dict[tuple, runner.Asker] = {}
        self.tags: Dict[tuple, tuple] = {}
        self.stop = False
        seen = set()
        for prio, block in enumerate(plan["blocks"]):
            for corpus in block["corpora"]:
                for order, arm in enumerate(block["arms"]):
                    run = (corpus, arm, block["agent"])
                    if run not in seen:
                        seen.add(run)
                        self.builds.append({"run": run, "prio": prio, "weeks": block.get("weeks"), "state": "waiting", "tries": 0})
                    for condition in block.get("conditions", ["tools"]):
                        for cp in block["checkpoints"]:
                            self.queues.append({"run": run, "agent": block.get("reader", block["agent"]), "prio": prio, "order": order, "condition": condition, "cp": cp,
                                                "like": block.get("same_questions_as", {}).get(corpus, corpus),
                                                "per_checkpoint": block.get("questions_per_checkpoint"), "todo": None, "asked": 0})
        # Builds in parallel are limited by the slowest one, so the plan names the slow arms first, across all blocks.
        order = plan.get("build_order", [])
        self.builds.sort(key=lambda b: (order.index(b["run"][1]) if b["run"][1] in order else len(order), b["prio"]))

    def dir(self, run) -> Path:
        return self.root / "-".join(run)

    # ---- guards
    def control(self) -> Dict[str, Any]:
        try:
            return json.loads((self.root / self.plan.get("control", "control.json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _paid(self, agent: str) -> float:
        """What the agent has cost so far. The files say it, because other processes spend from the same budget."""
        a = self.agents[agent]
        if time.monotonic() - a["looked"] >= FRESH:
            a["usd"], a["looked"] = spent(self.root, agent, self.costs), time.monotonic()
        return a["usd"]

    def allowed(self, agent: str, kind: str) -> bool:
        """May the agent start another job of this kind ("builds" or "asks")?"""
        a, control = self.agents[agent], self.control()
        if a["busy_" + kind] >= control.get("agents", {}).get(agent, {}).get(kind, a[kind]):
            return False
        a["why"] = ""
        if a.get("max_usd") is not None and self._paid(agent) >= a["max_usd"]:
            a["why"] = "budget"
        elif a.get("max_used") is not None and a["used"] is not None and a["used"] >= a["max_used"]:
            a["why"] = "quota"
        elif time.time() < a["paused_until"]:
            a["why"] = "pause"
        elif _free_mb() < control.get("min_free_mb", self.plan.get("min_free_mb", 2500)):
            a["why"] = "memory"
        return not a["why"]

    def report(self, agent: str, failed: bool) -> None:
        a = self.agents[agent]
        with self.lock:
            a["failures"] = a["failures"] + 1 if failed else 0
            if a["failures"] >= 8:  # a limit or an outage: wait instead of burning attempts
                a["paused_until"], a["failures"] = time.time() + 600, 0

    def meter(self) -> None:
        """Poll the subscriptions' own usage numbers."""
        while not self.stop:
            try:
                out = subprocess.run(["omp", "usage", "--json", "--redact"], capture_output=True, text=True, timeout=60).stdout
                used = {}

                def walk(o):
                    if isinstance(o, dict):
                        if o.get("provider") and o.get("limits"):
                            used[o["provider"]] = max(l["amount"]["used"] for l in o["limits"] if (l.get("amount") or {}).get("used") is not None)
                        for v in o.values():
                            walk(v)
                    elif isinstance(o, list):
                        for v in o:
                            walk(v)

                walk(json.loads(out))
                for a in self.agents.values():
                    if a.get("meter") in used:
                        a["used"] = used[a["meter"]]
            except Exception:  # noqa: BLE001  a missing reading must not stop the run; the last one stays valid
                pass
            time.sleep(60)

    # ---- builds
    def build_worker(self, agent: str) -> None:
        while not self.stop:
            job = None
            with self.lock:
                if self.allowed(agent, "builds"):
                    job = next((b for b in self.builds if b["run"][2] == agent and b["state"] == "waiting"), None)
                if job:
                    job["state"] = "building"
                    self.agents[agent]["busy_builds"] += 1
            if job is None:
                if not any(b["state"] in ("waiting", "building") for b in self.builds if b["run"][2] == agent):
                    return
                time.sleep(5)
                continue
            corpus, arm, _ = job["run"]
            d = self.dir(job["run"])
            try:  # of a finished store only the origin is checked
                runner.build(self.corpora / corpus, arm, agent, d, weeks=job["weeks"], timeout=self.plan.get("ingest_timeout", 2400),
                             resume=(d / "store").exists(), retries=2, retry_wait=300)
                self._ended(job, "built")
                self.report(agent, False)
            except (SystemExit, Exception) as e:  # noqa: BLE001
                job["tries"] += 1
                self._ended(job, "waiting" if job["tries"] < 5 else "failed")
                self.log(f"BUILD {'-'.join(job['run'])} stopped ({job['tries']}): {type(e).__name__} {str(e)[-300:]}")
                self.report(agent, True)
                time.sleep(20)
            finally:
                with self.lock:
                    self.agents[agent]["busy_builds"] -= 1

    def _ended(self, job: Dict[str, Any], state: str) -> None:
        with self.lock:  # askers leave when no build is open, and must not go by an old list of tags then
            self.tags.pop(job["run"], None)
            job["state"] = state

    # ---- questions
    def _reached(self, run) -> set:
        """The checkpoint tags of a store. Git has to say, because a packed tag has no file of its own."""
        at, tags = self.tags.get(run, (float("-inf"), set()))
        git_dir = self.dir(run) / "store" / ".git"
        if time.monotonic() - at >= FRESH and git_dir.is_dir():
            said = subprocess.run(["git", "--git-dir", str(git_dir), "tag"], capture_output=True, text=True)
            tags = set(said.stdout.split())  # none while the repository is being set up
            self.tags[run] = time.monotonic(), tags
        return tags

    def _load(self, q: Dict[str, Any]) -> bool:
        """Fill a queue once its store has reached the checkpoint."""
        if q["todo"] is not None:
            return bool(q["todo"])
        if f"cp-{q['cp']:02d}" not in self._reached(q["run"]):
            return False
        key, corpus = (q["run"], q["agent"], q["condition"]), self.corpora / q["run"][0]
        if key not in self.askers:
            try:  # a corpus that was generated again in place asks for facts that the store has never seen
                runner.check_store(corpus, q["run"][1], q["run"][2], self.dir(q["run"]))
                self.askers[key] = runner.Asker(self.dir(q["run"]), corpus / "questions.jsonl", q["agent"], q["condition"],
                                                timeout=self.plan.get("query_timeout", 900), retries=2, retry_wait=30, patience=20)
            except SystemExit as e:
                q["todo"] = []
                self.log(f"ASK {'-'.join(q['run'])} {q['condition']} cp-{q['cp']:02d} left out: {e}")
                return False
        asker = self.askers[key]
        ranked = sample(asker.questions, q["like"], q["cp"], q["per_checkpoint"])
        q["todo"] = [(pos, x) for pos, x in ranked if x.id not in asker.done]
        return bool(q["todo"])

    def ask_worker(self, agent: str) -> None:
        while not self.stop:
            pick = None
            with self.lock:
                if self.allowed(agent, "asks"):
                    ready = [q for q in self.queues if q["agent"] == agent and self._load(q)]
                    if ready:
                        best = min(ready, key=lambda q: (q["prio"], q["todo"][0][0], q["order"], q["cp"]))
                        pick = best, best["todo"].pop(0)[1]
                        self.agents[agent]["busy_asks"] += 1
            if pick is None:
                with self.lock:
                    mine = [q for q in self.queues if q["agent"] == agent]
                    open_runs = {b["run"] for b in self.builds if b["state"] in ("waiting", "building")}
                    if not any(self._load(q) or (q["todo"] is None and q["run"] in open_runs) for q in mine):
                        return
                time.sleep(3)
                continue
            q, question = pick
            try:
                row = self.askers[q["run"], agent, q["condition"]].answer(question)
                self.report(agent, row["error"])
                q["asked"] += 1
                if row["error"]:
                    self.log(f"ASK {'-'.join(q['run'])} {q['condition']} {question.id}: {row['stderr_tail'][-200:]!r}")
            except (SystemExit, Exception):  # noqa: BLE001
                self.log(f"ASK {'-'.join(q['run'])} {question.id} crashed: {traceback.format_exc()[-400:]}")
                self.report(agent, True)
            finally:
                with self.lock:
                    self.agents[agent]["busy_asks"] -= 1

    # ---- status
    def log(self, line: str) -> None:
        with open(self.root / "matrix.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {line}\n")

    def status(self) -> str:
        parts = []
        for name, a in self.agents.items():
            builds = [b for b in self.builds if b["run"][2] == name]
            answered = sum(len(x.done) for (_, reader, _), x in self.askers.items() if reader == name)
            left = sum(len(q["todo"]) for q in self.queues if q["agent"] == name and q["todo"])
            states = defaultdict(int)
            for b in builds:
                states[b["state"]] += 1
            parts.append(f"{name}: builds {dict(states)}, answers {answered} (+{left} ready), ${self._paid(name):.2f}"
                         f"{'' if a['used'] is None else ', quota %.1f%%' % a['used']}{' [' + a['why'] + ']' if a['why'] else ''}")
        return " | ".join(parts) + f" | free {_free_mb()} MB"

    def run(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        threads = [threading.Thread(target=self.meter, daemon=True)]
        workers = []
        for name, a in self.agents.items():
            workers += [threading.Thread(target=self.build_worker, args=(name,)) for _ in range(a["builds"])]
            workers += [threading.Thread(target=self.ask_worker, args=(name,)) for _ in range(a["asks"])]
        for t in threads + workers:
            t.start()
        while any(t.is_alive() for t in workers):
            self.log(self.status())
            for _ in range(30):
                if (self.root / "STOP").exists():
                    self.stop = True
                time.sleep(1)
        self.stop = True
        for a in self.askers.values():
            a.close()
        self.log("done: " + self.status())


def run(plan: Path, corpora: Path, root: Path) -> None:
    Matrix(json.loads(plan.read_text(encoding="utf-8")), corpora, root).run()
