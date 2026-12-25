"""Offline tests of analysis/ on made-up answers. The analysis needs numpy and scipy, which the benchmark itself does not:

    uv run --with numpy==2.3.5 --with scipy==1.16.3 python -m unittest tests.test_analysis
"""

import json
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
try:
    import numpy as np
    from scipy import stats as reference

    import analyze
    import stats
    from kbtrial import questions
except ImportError:
    analyze = None

TYPES = ["single", "multi_hop", "temporal", "update", "aggregation", "set", "cause", "provenance", "abstention"]


def rows(worlds, arms, accuracy, condition="tools", questions=90, seed=1):
    """One answer per question, world, arm and agent; `accuracy(world, arm)` is the chance that it is right."""
    rng = random.Random(seed)
    return [{"world": w, "arm": a, "agent": g, "reader": g, "builder": g, "condition": condition, "qid": f"Q{i:04d}", "type": TYPES[i % 9],
             "week": (4, 12, 26)[i // 9 % 3], "correct": rng.random() < accuracy(w, a), "error": None,
             "cost": 0.002 if a in analyze.CURATED else 0.004, "tokens": 1000, "calls": 3, "run": "r", "verdict": {"false_abstain": False}, "second": None}
            for w in worlds for a in arms for g in analyze.AGENTS for i in range(questions)]


@unittest.skipIf(analyze is None, "numpy and scipy are not installed")
class AnalysisTest(unittest.TestCase):
    ARMS_B = ["R0", "R2", "C1", "M1", "T1", "W1", "W2", "O1", "I1", "L1"]

    def test_only_complete_worlds_and_finished_arms_count(self):
        worlds = ["b2-M", "b3-M", "b4-M", "b5-M"]
        data = rows(worlds, self.ARMS_B, lambda w, a: 0.8)

        def without(*gaps):  # one answer of W2 by luna is missing in these worlds
            return analyze.part_b([r for r in data if not (r["world"] in gaps and (r["arm"], r["agent"], r["qid"]) == ("W2", "luna", "Q0007"))])

        self.assertEqual(without()["worlds"], worlds)
        self.assertEqual((without("b5-M")["worlds"], without("b5-M")["unfinished"]), (worlds[:3], []))
        late = without("b4-M", "b5-M")
        self.assertEqual((late["worlds"], late["unfinished"]), (worlds, ["W2"]))
        self.assertNotIn("W2", late["B2_each_vs_raw"])
        with self.assertRaises(ValueError):  # two runs that both answer for one arm
            analyze.part_b(data + data[:1])
        # An arm that never reached week 26 leaves the main tests and is back in those on weeks 4 and 12.
        gap = [r for r in data if (r["arm"], r["week"]) != ("W2", 26)]
        self.assertEqual(analyze.part_b(gap)["unfinished"], ["W2"])
        early = analyze.part_b([r for r in gap if r["week"] <= 12])
        self.assertEqual((early["worlds"], early["unfinished"]), (worlds, []))
        self.assertIn("W2", early["B2_each_vs_raw"])
        self.assertEqual(sorted(early["arms"]["W2"]["by_week"]), [4, 12])

    def test_only_the_planned_sample_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpora = Path(tmp)
            (corpora / "b2-M").mkdir()
            asked = [questions.Question(f"Q{i:02d}", TYPES[i % 9], (4, 12)[i % 2], "?", "x") for i in range(72)]
            (corpora / "b2-M" / "questions.jsonl").write_text("".join(json.dumps(q.__dict__) + "\n" for q in asked))
            block = {"agent": "luna", "reader": "luna-api", "corpora": ["b2-M"], "arms": ["R0"], "conditions": ["tools"], "checkpoints": [4, 12]}
            plan = lambda n: {"blocks": [{**block, "questions_per_checkpoint": n}]}  # noqa: E731
            data = [{"world": "b2-M", "arm": "R0", "reader": "luna-api", "condition": "tools", "qid": q.id} for q in asked]
            small, large = ({r["qid"] for r in analyze.planned(data, plan(n), corpora)[0]} for n in (9, 27))
            self.assertEqual((len(small), len(large)), (18, 54))
            self.assertLess(small, large)
            self.assertEqual({TYPES[int(q[1:]) % 9] for q in small}, set(TYPES))
            for other in ({"reader": "luna-sub"}, {"arm": "T1n"}, {"condition": "oracle"}):  # same questions, but not in the plan
                self.assertEqual(analyze.planned([{**r, **other} for r in data], plan(27), corpora), ([], {"b2-M R0 luna-api tools": 54}))
            self.assertEqual(analyze.planned(data, {"blocks": [{**block, "follow_up": True}]}, corpora), ([], {}))
            self.assertEqual([analyze.planned([r for r in data if r["qid"] != q], plan(27), corpora)[1] for q in (min(large), "Q99")], [{"b2-M R0 luna-api tools": 1}, {}])
            # the same company in another size gets the same questions, but only if the plan says so
            shutil.copytree(corpora / "b2-M", corpora / "s2-L")
            other = [{**r, "world": "s2-L"} for r in data]
            chosen = lambda extra: {r["qid"] for r in analyze.planned(other, {"blocks": [{**block, "corpora": ["s2-L"], "questions_per_checkpoint": 9, **extra}]}, corpora)[0]}  # noqa: E731
            self.assertEqual(chosen({"same_questions_as": {"s2-L": "b2-M"}}), small)
            self.assertNotEqual(chosen({}), small)

    def test_the_size_curve_compares_the_same_questions(self):
        data = rows(("s2-S", "b2-M", "s2-L", "s3-S", "b3-M", "s3-L"), ["R0", "R2"], lambda w, a: float(a == "R2"), questions=60)
        out = analyze.size_curve([r for r in data if r["world"].startswith("b") or int(r["qid"][1:]) < 40])
        self.assertEqual((out["n"], out["arms"]["R0"]["M"]["n"]), (80, 80))
        self.assertEqual(out["search_minus_raw"]["L"], {"estimate": 100.0, "low": 100.0, "high": 100.0})
        self.assertEqual(analyze.size_curve([r for r in data if r["world"] != "s3-L"]), {})

    def test_a_verdict_belongs_to_the_condition_it_was_given_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "b2-M-R0-luna"
            run.mkdir()
            (run / "run.json").write_text(json.dumps({"corpus": "corpus/b2-M", "arm": "R0", "harness": "luna"}))
            for name, condition, right in (("luna-api", "tools", True), ("luna-api-closed-book", "closed-book", False)):
                answer = {"qid": "Q0001", "harness": "luna-api", "condition": condition, "type": "single", "checkpoint": 4, "answer": "x", "error": None}
                (run / f"answers-{name}.jsonl").write_text(json.dumps(answer) + "\n")
                (run / f"judged-{name}.jsonl").write_text(json.dumps({"qid": "Q0001", "correct": right}) + "\n")
                (run / f"panel-{name}-haiku.jsonl").write_text(json.dumps({"qid": "Q0001", "correct": right, "reason": ""}) + "\n")
            self.assertEqual({r["condition"]: r["second"]["correct"] for r in analyze.load(Path(tmp))}, {"tools": True, "closed-book": False})

    def test_a_failed_session_is_a_wrong_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "b2-M-R0-haiku"
            run.mkdir()
            (run / "run.json").write_text(json.dumps({"corpus": "corpus/b2-M", "arm": "R0", "harness": "haiku"}))
            answer = {"qid": "Q1", "harness": "luna-api", "condition": "tools", "type": "single", "checkpoint": 4, "answer": "x", "usage": None}
            (run / "answers-luna-api.jsonl").write_text(json.dumps({**answer, "error": "timeout"}) + "\n" + json.dumps({**answer, "qid": "Q2", "error": None}) + "\n")
            (run / "judged-luna-api.jsonl").write_text("".join(json.dumps({"qid": q, "correct": c}) + "\n" for q, c in (("Q1", True), ("Q2", True), ("Q2", False))))
            loaded = analyze.load(Path(tmp))
        self.assertEqual([(r["agent"], r["correct"]) for r in loaded], [("luna", False), ("luna", True)])

    def test_a_question_that_no_arm_has_answered_is_missing(self):
        worlds = ["b2-M", "b3-M", "b4-M", "b5-M"]
        planned = {r["qid"] for r in rows(worlds[:1], ["R0"], lambda w, a: 1.0)}
        stopped = [r | {"planned": planned} for r in rows(worlds, self.ARMS_B, lambda w, a: 0.8) if r["week"] <= 12]
        self.assertEqual(analyze.part_b(stopped)["unfinished"], self.ARMS_B)
        self.assertEqual(analyze.part_b([r | {"planned": None} for r in stopped])["unfinished"], [])

    def test_two_worlds_are_too_few_for_a_test(self):
        self.assertEqual(analyze.part_b(rows(["b2-M", "b3-M"], self.ARMS_B, lambda w, a: 0.8))["unfinished"], self.ARMS_B)

    def test_the_answers_to_one_question_are_no_independent_cases(self):
        cases = [{"question": ("b2-M", q), "with": 100.0 * (q == "Q1"), "without": 0.0} for q in ("Q1", "Q2") for _ in range(50)]
        self.assertEqual(analyze.question_interval(cases, "with", "without", 200), {"estimate": 50.0, "low": 0.0, "high": 100.0})

    def test_false_finds_are_taken_off_the_share_of_stated_facts(self):
        store = {"all": {"n": 20}, "properties": {"n": 10, "stated": 0.9}, "items": {"n": 10, "stated": 0.5},
                 "decoys": {"properties": {"n": 10, "found": 5}, "items": {"n": 10, "found": 0}}}
        self.assertAlmostEqual(analyze.corrected(store), (10 * 0.8 + 10 * 0.5) / 20)

    def test_the_agents_are_compared_on_what_both_of_them_answered(self):
        worlds = ["b2-M", "b3-M", "b4-M", "b5-M"]
        # Haiku has more questions and no obsidian-wiki in week 12; its extra questions are all wrong.
        data = [r | {"correct": r["agent"] == "luna" or int(r["qid"][1:]) < 90} for r in rows(worlds, self.ARMS_B, lambda w, a: 1.0, questions=120)
                if (r["agent"] == "haiku" or int(r["qid"][1:]) < 90) and (r["agent"], r["arm"], r["week"]) != ("haiku", "W1", 12) and (r["agent"], r["world"], r["week"]) != ("haiku", "b2-M", 12)]
        both = analyze.beside(data)
        self.assertEqual({g: (both[g]["12"]["worlds"], both[g]["12"]["arms"]["R0"]) for g in both}["haiku"], {g: (both[g]["12"]["worlds"], both[g]["12"]["arms"]["R0"]) for g in both}["luna"])
        self.assertEqual((both["luna"]["12"]["worlds"], "W1" in both["haiku"]["12"]["arms"], "W1" in both["luna"]["12"]["arms"]), (worlds[1:], False, True))

    def test_a_large_difference_is_found_and_its_size_is_right(self):
        result = analyze.part_b(rows(["b2-M", "b3-M", "b4-M", "b5-M"], self.ARMS_B, lambda w, a: 0.9 if a in analyze.CURATED else 0.7, questions=450))
        b1 = result["B1_curated_vs_raw"]
        self.assertLess(b1["p"], 0.001)
        self.assertTrue(b1["low"] < 20 < b1["high"], b1)
        self.assertAlmostEqual(result["B4_cheaper_and_not_worse"]["cost_ratio"], 0.5)
        self.assertLess(result["B4_cheaper_and_not_worse"]["p_holm"], 0.01)
        self.assertGreater(result["B2_each_vs_raw"]["R2"]["p_holm"], 0.05)

    def test_with_two_arms_the_block_analysis_is_the_paired_t_test(self):
        y = np.array([[81.0, 88.5], [77.5, 84.0], [85.0, 86.5], [79.0, 87.0]])
        expected = reference.ttest_rel(y[:, 1], y[:, 0])
        got = stats.contrast(y, [-1, 1])
        self.assertAlmostEqual(got["p"], expected.pvalue)
        self.assertAlmostEqual(got["low"], expected.confidence_interval().low)
        self.assertAlmostEqual(stats.all_pairs(y, ["a", "b"])["a", "b"]["p"], expected.pvalue, places=6)
        more = np.column_stack([y, [10.0, 90.0, 20.0, 80.0]])  # a third arm with a lot of scatter changes the pooled error, not the arm's own
        self.assertAlmostEqual(stats.paired(more, ["a", "b", "c"], "a")["b"]["p"], expected.pvalue)

    def test_holm(self):
        self.assertEqual([round(p, 10) for p in stats.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])


if __name__ == "__main__":
    unittest.main()
