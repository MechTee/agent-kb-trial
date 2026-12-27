"""Call the agents under test. An agent is one harness with one model at one reasoning effort (harnesses.json).

`work` starts the agent in a sandbox on a store. `chat` sends one prompt without any tools; the controls (closed
book, oracle, full context) and the judges use it. Both return the same record: exit code, seconds, final text,
tokens, list-price cost, and the event trace without the parts that repeat other events.
"""

from __future__ import annotations

import gzip
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import sandbox

ROOT = Path(__file__).resolve().parent.parent
USAGE_KEYS = ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "cost_usd", "turns", "tool_calls")
_NOISE = {"message_update", "tool_execution_update", "message_start", "turn_end", "agent_end", "item.started"}


def _path(p: str) -> Path:
    """`~` and absolute paths as they are, others from the root of the repository."""
    return ROOT / os.path.expanduser(p)


def cost(h: Dict[str, Any], fresh: int, cached: int, written: int, output: int, one_request: bool = False) -> float:
    """List price in USD. A subscription run costs its tokens at the same public price, so arms stay comparable.

    The surcharge for long prompts goes by the size of a single request, but most harnesses report only the sum of a
    session. Luna's requests stay below its limit; for Haiku, Claude Code reports the cost itself."""
    p = h["price"]
    if one_request and "long" in p and fresh + cached + written > p["long"]["above"]:
        p = {**p, **p["long"]}
    return (fresh * p["input"] + cached * p["cached"] + written * p["cache_write"] + output * p["output"]) / 1e6


def _usage(h, fresh, cached, written, output, turns, tool_calls) -> Dict[str, Any]:
    return {"input_tokens": fresh + cached + written, "cached_tokens": cached, "cache_write_tokens": written,
            "output_tokens": output, "cost_usd": cost(h, fresh, cached, written, output, turns == 1 and not tool_calls), "turns": turns,
            "tool_calls": tool_calls}


def add_usage(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k in USAGE_KEYS:
        x, y = a.get(k), b.get(k)
        out[k] = None if x is None and y is None else (x or 0) + (y or 0)
    return out


def used_since(h: Dict[str, Any], total: Dict[str, Any], before: Dict[str, Any]) -> Dict[str, Any]:
    """What one turn of a resumed session used. Codex counts everything from the start of the session, Claude Code only the cost.

    A turn that broke off reports nothing. That takes back nothing of what the turns before it used."""
    counted = {"codex": [k for k in USAGE_KEYS if k not in ("turns", "tool_calls")], "claude": ["cost_usd"]}.get(h["format"], [])
    return {**total, **{k: max(0, total[k] - (before.get(k) or 0)) for k in counted if total.get(k) is not None}}


def _events(stdout: str) -> List[dict]:
    out = []
    for line in stdout.splitlines():
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _parse_claude(h, events):
    end = next((e for e in reversed(events) if e.get("type") == "result"), None)
    calls = sum(1 for e in events if e.get("type") == "assistant" for c in e["message"]["content"] if c.get("type") == "tool_use")
    if end is None:
        return "", _usage(h, 0, 0, 0, 0, 0, calls), "no result event"
    u = end["usage"]
    usage = _usage(h, u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0),
                   u.get("output_tokens", 0), end.get("num_turns"), calls)
    # Claude Code knows the size of every request. Haiku 5.5 costs five times as much in requests above 100,000 tokens.
    usage["cost_usd"] = end.get("total_cost_usd", usage["cost_usd"])
    if end.get("subtype") == "error_max_turns":
        return "", usage, None  # the agent used up its turns: that is its answer, not a harness failure
    return end.get("result") or "", usage, (str(end.get("result"))[:500] or "error") if end.get("is_error") else None


def _parse_codex(h, events):
    text, calls, error, done = "", 0, None, False
    fresh = cached = written = output = 0
    for e in events:
        item = e.get("item") or {}
        if e["type"] == "item.completed":
            if item.get("type") == "agent_message":
                text = item.get("text", "")
            calls += item.get("type") in ("command_execution", "file_change", "mcp_tool_call")
        elif e["type"] == "turn.completed":
            u = e["usage"]
            cached += u.get("cached_input_tokens", 0)
            written += u.get("cache_write_input_tokens", 0)
            fresh += u["input_tokens"] - u.get("cached_input_tokens", 0) - u.get("cache_write_input_tokens", 0)
            output += u["output_tokens"]
            done = True
        elif e["type"] == "turn.failed":
            error = json.dumps(e.get("error"))[:500]
    return text, _usage(h, fresh, cached, written, output, None, calls), error or (None if done else "no completed turn")


def _parse_omp(h, events):
    text, calls, turns, error = "", 0, 0, "no answer"
    total = [0, 0, 0, 0]
    for e in events:
        if e["type"] == "tool_execution_start":
            calls += 1
        if e["type"] != "message_end" or e["message"].get("role") != "assistant":
            continue
        m = e["message"]
        turns += 1
        u = m.get("usage") or {}
        for i, k in enumerate(("input", "cacheRead", "cacheWrite", "output")):
            total[i] += u.get(k, 0) or 0
        said = "".join(c.get("text", "") for c in m["content"] if c.get("type") == "text")
        text = said or text
        error = (m.get("errorMessage") or m["stopReason"])[:500] if m.get("stopReason") in ("error", "aborted") else None
    return text, _usage(h, *total, turns, calls), error


_PARSE = {"claude": _parse_claude, "codex": _parse_codex, "omp": _parse_omp}


def _save(trace: Optional[Path], stdout: str) -> None:
    if trace is None:
        return
    trace.parent.mkdir(parents=True, exist_ok=True)
    keep = []
    for line in stdout.splitlines():
        try:
            if json.loads(line).get("type") in _NOISE:
                continue
        except (ValueError, AttributeError):
            pass
        keep.append(line)
    with gzip.open(trace, "wt", encoding="utf-8") as f:
        f.write("\n".join(keep) + "\n")


def _run(h: Dict[str, Any], cmd: List[str], store: Path, writable: bool, tools: Optional[Path], timeout: int,
         stdin: Optional[str], trace: Optional[Path], home: Optional[Path] = None) -> Dict[str, Any]:
    box = h["sandbox"]
    env = {**box.get("env", {}), **{k: _path(p).read_text().strip() for k, p in box.get("secrets", {}).items()}}
    argv, env = sandbox.wrap(cmd, store, writable, env, {t: _path(p) for t, p in box.get("files", {}).items()},
                             {t: _path(p) for t, p in box.get("binds", {}).items()}, tools, home=home)
    t0 = time.time()
    # Files instead of pipes: a trace can reach tens of megabytes, and many agents run at once.
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out, \
            tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as err:
        feed = {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
        try:
            rc = subprocess.run(argv, env=env, stdout=out, stderr=err, text=True, timeout=timeout, **feed).returncode
        except subprocess.TimeoutExpired:
            rc = -9
        seconds = time.time() - t0
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()[-4000:]
    text, usage, error = _PARSE[h["format"]](h, _events(stdout))
    _save(trace, stdout)
    if rc == -9:
        error = "timeout"
    elif rc != 0 and error is None and not text:
        error = f"exit code {rc}"
    return {"rc": rc, "seconds": round(seconds, 2), "text": text, "usage": usage, "error": error, "stderr": stderr}


def work(h: Dict[str, Any], prompt: str, store: Path, writable: bool, tools: Optional[Path] = None, timeout: int = 1800,
         trace: Optional[Path] = None, home: Optional[Path] = None, resume: bool = False) -> Dict[str, Any]:
    """One agent session on a store. Without `writable` the store is mounted read-only.

    `resume` sends the prompt as the next message of the last session that used the same `home`.
    """
    cmd = [a.replace("{prompt}", prompt) for a in h["resume_cmd" if resume else "cmd" if writable else "query_cmd"]]
    return _run(h, cmd, store, writable, tools, timeout, None, trace, home)


# --------------------------------------------------------------------------- plain chat
class _Pace:
    """Keep a provider's tokens per minute under its limit."""

    def __init__(self, per_minute: int):
        self.per_minute, self.used, self.lock = per_minute, [], threading.Lock()

    def wait(self, tokens: int) -> None:
        while True:
            with self.lock:
                now = time.time()
                self.used = [(t, n) for t, n in self.used if now - t < 60]
                if not self.used or sum(n for _, n in self.used) + tokens <= self.per_minute:
                    self.used.append((now, tokens))
                    return
            time.sleep(1)


_paces: Dict[str, _Pace] = {}
_paces_lock = threading.Lock()


def _post(url: str, headers: Dict[str, str], body: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _anthropic(h, context, prompt, timeout):
    blocks = [{"type": "text", "text": prompt}]
    if context:
        blocks.insert(0, {"type": "text", "text": context, "cache_control": {"type": "ephemeral"}})
    r = _post("https://api.anthropic.com/v1/messages",
              {"x-api-key": _path(h["chat"]["key"]).read_text().strip(), "anthropic-version": "2023-06-01"},
              {"model": h["model"], "max_tokens": 16000, "output_config": {"effort": h["effort"]},
               "messages": [{"role": "user", "content": blocks}]}, timeout)
    u = r["usage"]
    return ("".join(c.get("text", "") for c in r["content"]),
            _usage(h, u["input_tokens"], u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0),
                   u["output_tokens"], 1, 0), None)


def _openai(h, context, prompt, timeout):
    r = _post("https://api.openai.com/v1/responses", {"Authorization": "Bearer " + _path(h["chat"]["key"]).read_text().strip()},
              {"model": h["model"], "reasoning": {"effort": h["effort"]}, "store": False, "input": (context or "") + prompt}, timeout)
    error = None if r.get("status") == "completed" else f"response {r.get('status')}: {r.get('incomplete_details') or r.get('error')}"
    u = r.get("usage") or {"input_tokens": 0, "output_tokens": 0}
    d = u.get("input_tokens_details") or {}
    cached, written = d.get("cached_tokens", 0), d.get("cache_write_tokens", 0)
    text = "".join(c.get("text", "") for o in r.get("output") or [] if o["type"] == "message" for c in o["content"])
    return text, _usage(h, u["input_tokens"] - cached - written, cached, written, u["output_tokens"], 1, 0), error


def chat(h: Dict[str, Any], prompt: str, context: str = "", timeout: int = 600, retries: int = 6) -> Dict[str, Any]:
    """One answer without tools. `context` is the long shared prefix, placed first so that providers can cache it."""
    how = h["chat"]
    t0 = time.time()
    if how["api"] == "cli":
        with tempfile.TemporaryDirectory(prefix="kbt-chat-") as empty:
            return _run(h, how["cmd"], Path(empty), False, None, timeout, context + prompt, None)
    call = {"anthropic": _anthropic, "openai": _openai}[how["api"]]
    with _paces_lock:
        pace = _paces.setdefault(how["api"], _Pace(how["tokens_per_minute"]))
    error, usage = None, _usage(h, 0, 0, 0, 0, 0, 0)
    for n in range(retries + 1):
        pace.wait((len(context) + len(prompt)) // 4)
        try:
            text, used, error = call(h, context, prompt, timeout)
            usage = add_usage(usage, used)  # an incomplete response costs tokens, too
            if error is None:
                return {"rc": 0, "seconds": round(time.time() - t0, 2), "text": text, "usage": usage, "error": None, "stderr": ""}
        except urllib.error.HTTPError as e:
            error = f"HTTP {e.code} {e.read()[:300].decode(errors='replace')}"
            if e.code not in (408, 409, 429, 500, 502, 503, 504, 529):
                break
        except (OSError, ValueError, KeyError) as e:
            error = f"{type(e).__name__}: {e}"[:300]
        time.sleep(min(60, 2 ** n))
    return {"rc": 1, "seconds": round(time.time() - t0, 2), "text": "", "usage": usage, "error": error, "stderr": ""}
