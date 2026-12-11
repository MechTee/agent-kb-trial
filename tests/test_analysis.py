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
            A[q] = {"answer": "" if err else str(qs[q]["gold"]), "seconds": 3.0,
                    "usage": None if err else {"cost_usd": 0.01, "input_tokens": 1000, "output_tokens": 10, "turns": 3}}
        data[a] = {"judged": J, "answers": A, "logs": []}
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


class EmptySubsetTest(unittest.TestCase):
    """Codex review of PR #12: no subset left after excluding failures must abort the analysis."""

    def setUp(self):
        self.B = analyze.B
        analyze.B = 100
        self.qs = {f"a{i}": {"type": "aggregation", "text": f"How many action items are open on the p{i} project?",
                             "gold": 2} for i in range(10)}
        self.qs.update({f"s{i}": {"type": "single", "text": f"Who owns p{i}?", "gold": "Ada"} for i in range(20)})

    def tearDown(self):
        analyze.B = self.B

    def _all(self, data):
        rnd = random.Random(1)
        return (analyze.accuracy_tables(self.qs, data, rnd), analyze.paired(self.qs, data, rnd),
                analyze.aggregation(self.qs, data, rnd), analyze.sensitivity(self.qs, data))

    def test_aggregation_subset_empty(self):
        data = _data(self.qs, errors={("W2", f"a{i}") for i in range(10)})
        _, pr, _, sens = self._all(data)
        c = pr["cochran"]
        self.assertEqual((c["Q_aggregation"], c["p_aggregation_permutation"], c["n_aggregation"]), (None, None, 0))
        self.assertEqual(c["n"], 20)
        self.assertIsNotNone(c["Q"])
        self.assertEqual(sens["non_aggregation_n"], 20)

    def test_arm_with_no_valid_answer(self):
        data = _data(self.qs, errors={("W2", q) for q in self.qs})
        acc, pr, agg, sens = self._all(data)
        w2 = next(r for r in acc["by_arm"] if r["arm"] == "W2")
        self.assertEqual((w2["n"], w2["acc"], w2["boot_lo"], w2["wilson_lo"]), (0, None, None, None))
        with_w2 = [p for p in pr["pairs"] if "W2" in (p["a"], p["b"])]
        self.assertTrue(all(p["n"] == 0 and p["p"] is None and p["p_holm"] is None for p in with_w2))
        others = [p for p in pr["pairs"] if "W2" not in (p["a"], p["b"])]
        self.assertTrue(all(p["p_holm"] == 1.0 for p in others))  # Holm over the 6 comparisons that exist
        self.assertEqual((pr["cochran"]["Q"], pr["cochran"]["p_permutation"], pr["cochran"]["n"]), (None, None, 0))
        self.assertIsNone(sens["non_aggregation_accuracy"]["W2"])
        self.assertEqual(next(r for r in agg["per_arm"] if r["arm"] == "W2")["n"], 0)
        cost = {r["arm"]: r for r in analyze.costs(self.qs, data)["per_arm"]}  # must not divide by zero correct
        self.assertEqual((cost["W2"]["correct"], cost["W2"]["cost_per_correct"], cost["W2"]["query_cost_per_q"]),
                         (0, None, None))
        self.assertIsNone(cost["W2"]["incremental_cost_per_extra_correct_vs_R0"])
        self.assertAlmostEqual(cost["R0"]["cost_per_correct"], 0.01)


class FragilityTest(unittest.TestCase):
    """Codex review of PR #12: 6-1 is a paired reversal, not one changed answer. One changed answer on a W2-only
    question gives 6-0 (p = .031, still significant), but one on a question both arms got right gives 7-1
    (p = .070): the minimum is still one answer, by that route."""

    def test_answer_changes_vs_paired_reversals(self):
        qs = {f"q{i}": {"type": "aggregation", "text": f"q{i}", "gold": 1} for i in range(10)}
        wrong = {(a, f"q{i}") for a in ("R0", "W1", "I1") for i in range(7)} | {("O1", f"q{i}") for i in range(5)}
        flips = {f["vs"]: f for f in analyze.sensitivity(qs, _data(qs, wrong=wrong))["flips"]}
        r0 = flips["R0"]
        self.assertEqual((r0["w2_only"], r0["other_only"]), (7, 0))
        self.assertEqual(r0["answer_changes_to_lose_raw_significance"], 1)
        self.assertEqual((r0["answer_change_result"]["w2_only"], r0["answer_change_result"]["other_only"]), (7, 1))
        self.assertAlmostEqual(r0["answer_change_result"]["p"], 18 / 256)
        self.assertEqual(r0["paired_reversals_to_lose_raw_significance"], 1)  # 7-0 -> 6-1, p = .125
        self.assertEqual(flips["O1"]["answer_changes_to_lose_raw_significance"], 0)  # 5-0 is already p = .0625


if __name__ == "__main__":
    unittest.main()
