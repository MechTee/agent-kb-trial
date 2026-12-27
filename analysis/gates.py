# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy==2.3.5", "scipy==1.16.3"]
# ///
"""The gates of docs/validation.md that compare answers: positive control, harm control, A/A test, oracle failures.

    uv run analysis/gates.py runs/gate runs/gate-wording

One development world, so the intervals come from resampling questions, paired by question. dev3-M and dev4-M hold the same
documents; dev4-M has the questions as they are worded in the main runs. dev3b-M is dev3-M under a second name.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import stats  # noqa: E402
from kbtrial import judge, questions  # noqa: E402

GATES = [("G3 perfect store against raw folder", "dev4-M-L1", "dev4-M-R0", None),
         ("G3 the same, week 26 only", "dev4-M-L1", "dev4-M-R0", lambda q: q.checkpoint == 26),
         ("G4 outdated against perfect store, update questions", "dev3-M-X0", "dev3-M-L1", lambda q: q.type == "update"),
         ("G4 outdated against perfect store, all questions", "dev3-M-X0", "dev3-M-L1", None),
         ("G5 raw folder against itself", "dev3b-M-R0", "dev3-M-R0", None)]
READERS = {"haiku": "haiku", "luna": "luna-api"}


def main(roots: list) -> None:
    worlds = {}

    def graded(run: str, agent: str, condition: str = "tools") -> dict:
        """Question id -> right or wrong, by the rule judge; failed sessions are left out here."""
        world = run[:run.index("-M") + 2].replace("dev3b", "dev3")
        qs = worlds.setdefault(world, {q.id: q for q in questions.load(ROOT / "corpus" / world / "questions.jsonl")})
        name = f"answers-{READERS[agent]}{'' if condition == 'tools' else '-' + condition}.jsonl"
        path = next((r / f"{run}-{agent}" / name for r in roots if (r / f"{run}-{agent}" / name).exists()), None)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path else []
        return {a["qid"]: (judge.rule_correct(qs[a["qid"]], a), qs[a["qid"]]) for a in rows if not a["error"]}

    for agent in READERS:
        for name, a, b, keep in GATES:
            left, right = graded(a, agent), graded(b, agent)
            both = sorted(q for q in left.keys() & right.keys() if keep is None or keep(left[q][1]))
            if not both:
                continue
            diff = [100.0 * (left[q][0] - right[q][0]) for q in both]
            low, high = stats.question_bootstrap([diff])
            share = lambda side: 100 * sum(side[q][0] for q in both) / len(both)
            print(f"{agent:5}  {name:52}  n={len(both):3}  {share(left):5.1f} vs {share(right):5.1f}  {sum(diff) / len(diff):+6.1f} [{low:+.1f}, {high:+.1f}]")
    for world in ("dev3-M", "dev4-M"):
        failed = {agent: {q for q, (ok, _) in graded(f"{world}-R0", agent, "oracle").items() if not ok} for agent in READERS}
        print(f"{world} oracle failures: haiku {len(failed['haiku'])}, luna {len(failed['luna'])}, shared {sorted(failed['haiku'] & failed['luna'])}")


if __name__ == "__main__":
    main([Path(p) for p in sys.argv[1:]])
