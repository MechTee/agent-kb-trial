"""Offline tests for analysis/analyze.py on synthetic judged answers (no runs needed)."""

import importlib.util
import random
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("analyze", ROOT / "analysis" / "analyze.py")
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)


def _data(qs, wrong=(), errors=()):
    """Every arm correct on every question, except (arm, qid) pairs in `wrong` and harness failures in `errors`."""
    data = {}
    for a in analyze.ARMS:
        J, A = {}, {}
        for q in qs:
            err = (a, q) in errors
            J[q] = {"correct": not err and (a, q) not in wrong, "error": err}
            A[q] = {"answer": "" if err else str(qs[q]["gold"])}
        data[a] = {"judged": J, "answers": A}
    return data


class HarnessFailureTest(unittest.TestCase):
    def setUp(self):
        self.B = analyze.B
        analyze.B = 200
        self.qs = {f"q{i}": {"type": "aggregation", "text": f"How many action items are open on the p{i} project?",
                             "gold": 3} for i in range(10)}

    def tearDown(self):
        analyze.B = self.B

    def test_failures_are_not_differences(self):
        # Codex review of PR #12: seven failed W2 calls must not read as a 70-point gap
        data = _data(self.qs, errors={("W2", f"q{i}") for i in range(7)})
        res = analyze.paired(self.qs, data, random.Random(1))
        r0w2 = next(p for p in res["pairs"] if (p["a"], p["b"]) == ("R0", "W2"))
        self.assertEqual((r0w2["n"], r0w2["excluded_for_errors"]), (3, 7))
        self.assertEqual((r0w2["a_only"], r0w2["b_only"], r0w2["diff"], r0w2["p"]), (0, 0, 0, 1.0))
        self.assertEqual((res["cochran"]["n"], res["cochran"]["excluded_for_errors"]), (3, 7))
        self.assertEqual(res["cochran"]["discordant_questions"], 0)
        agg = {r["arm"]: r for r in analyze.aggregation(self.qs, data, random.Random(1))["per_arm"]}
        self.assertEqual((agg["W2"]["k"], agg["W2"]["n"], agg["W2"]["excluded_for_errors"]), (3, 3, 7))
        acc = {r["arm"]: r for r in analyze.accuracy_tables(self.qs, data, random.Random(1))["by_arm"]}
        self.assertEqual((acc["W2"]["acc"], acc["W2"]["errors"]), (1.0, 7))

    def test_real_differences_remain(self):
        data = _data(self.qs, wrong={("R0", f"q{i}") for i in range(7)})
        r0w2 = next(p for p in analyze.paired(self.qs, data, random.Random(1))["pairs"] if (p["a"], p["b"]) == ("R0", "W2"))
        self.assertEqual((r0w2["n"], r0w2["a_only"], r0w2["b_only"]), (10, 0, 7))
        self.assertAlmostEqual(r0w2["p"], 0.015625)


if __name__ == "__main__":
    unittest.main()
