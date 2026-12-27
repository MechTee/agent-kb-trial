"""Contextual retrieval (Anthropic, 2024): a model writes a short context for every passage before it is indexed.

The wording of the request is the authors'. One call situates all passages of a document instead of one call per
passage. The index over the result is lexical (BM25); the authors also add embeddings.
"""

from __future__ import annotations

import importlib.util
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

from . import agents

PROMPT = """<document>
{document}
</document>
Here are the chunks we want to situate within the whole document
{chunks}
Please give a short succinct context to situate each chunk within the overall document for the purposes of improving \
search retrieval of the chunk. Answer only with the succinct contexts and nothing else: a JSON array with one string \
per chunk, in order ({n} strings)."""


def _search_tool(store: Path):
    """The arm's own search tool decides where a passage starts and ends."""
    spec = importlib.util.spec_from_file_location("kb_search", store / "_tools" / "search.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _contexts(text: str, n: int) -> List[str]:
    m = re.search(r"\[.*\]", text, re.S)
    found = json.loads(m[0]) if m else None
    if isinstance(found, list):  # now and then a model wraps each string: [{"context": "..."}]
        found = [c["context"] if isinstance(c, dict) and "context" in c else c for c in found]
    if not isinstance(found, list) or len(found) != n or not all(isinstance(c, str) for c in found):
        raise ValueError(f"expected {n} contexts, got {text[:200]!r}")
    return [" ".join(c.split()) for c in found]


def situate(store: Path, week: int, h: Dict[str, Any], jobs: int = 8) -> Dict[str, Any]:
    """Write a context for every passage of one week's sources to _index/contexts.jsonl."""
    tool = _search_tool(store)
    paths = sorted((store / "sources" / f"week-{week:02d}").glob("*.md"))

    def one(path: Path):
        passages = tool.passages(path)
        prompt = PROMPT.format(document=path.read_text(encoding="utf-8").strip(), n=len(passages),
                               chunks="\n".join(f"<chunk>\n{text}\n</chunk>" for *_, text in passages))
        usage: Dict[str, Any] = {}
        seconds = 0.0
        for _ in range(4):
            r = agents.chat(h, prompt)
            usage, seconds = agents.add_usage(usage, r["usage"]), seconds + r["seconds"]
            try:
                contexts = _contexts(r["text"], len(passages))
            except ValueError as e:
                error = r["error"] or str(e)
                continue
            rel = path.relative_to(store).as_posix()
            return [{"path": rel, "line": first, "context": c} for (first, *_), c in zip(passages, contexts)], usage, seconds, None
        return [], usage, seconds, f"{path.name}: {error}"

    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, paths))
    usage: Dict[str, Any] = {}
    for _, u, *_ in results:
        usage = agents.add_usage(usage, u)
    errors = [e for *_, e in results if e]
    if not errors:
        out = store / "_index" / "contexts.jsonl"
        out.parent.mkdir(exist_ok=True)
        with open(out, "a", encoding="utf-8") as f:
            for rows, *_ in results:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    return {"rc": 1 if errors else 0, "seconds": round(sum(s for _, _, s, _ in results), 2),
            "text": f"{sum(len(r[0]) for r in results)} passages", "usage": usage, "error": "; ".join(errors[:3]) or None, "stderr": ""}
