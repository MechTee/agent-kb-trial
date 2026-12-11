"""Offline tests: generator, questions, judge and the full pipeline with the fake agent."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kbtrial import judge, questions, world  # noqa: E402
from kbtrial.runner import parse_answer  # noqa: E402


class GeneratorTest(unittest.TestCase):
    def test_deterministic(self):
        a, b = world.generate(seed=3, weeks=8), world.generate(seed=3, weeks=8)
        self.assertEqual([f.value for f in a.facts], [f.value for f in b.facts])

    def test_supersedes_chain(self):
        w = world.generate(seed=1, weeks=26)
        ids = {f.id: f for f in w.facts}
        for f in w.facts:
            if f.supersedes:
                old = ids[f.supersedes]
                self.assertEqual((old.subject, old.attribute), (f.subject, f.attribute))

    def test_question_mix_and_gold(self):
        w = world.generate(seed=1, weeks=26)
        qs = questions.generate(w, 300)
        self.assertEqual(len(qs), 300)
        for q in qs:
            if q.type in ("single", "update"):
                self.assertTrue(q.gold_sources)
            if q.type == "abstention":
                self.assertTrue(q.abstain)


class JudgeTest(unittest.TestCase):
    def q(self, **kw):
        base = dict(id="Q1", type="single", checkpoint=4, text="t", gold="Helix Pharma")
        base.update(kw)
        return questions.Question(**base)

    def test_rules(self):
        self.assertTrue(judge.rule_correct(self.q(), {"answer": "It is Helix Pharma."}))
        self.assertFalse(judge.rule_correct(self.q(), {"answer": "not in the knowledge base", "abstain": True}))
        self.assertTrue(judge.rule_correct(self.q(type="abstention", gold="x", abstain=True), {"answer": "", "abstain": True}))
        self.assertTrue(judge.rule_correct(self.q(type="aggregation", gold="2"), {"answer": "2 open items"}))
        self.assertFalse(judge.rule_correct(self.q(type="aggregation", gold="2"), {"answer": "12 open items"}))
        self.assertTrue(judge.rule_correct(self.q(type="provenance", gold="S0042"), {"answer": "x", "citations": ["_raw/_archived/2026-01-05-S0042-meeting.md"]}))

    def test_parse_answer_formats(self):
        line = '{"answer": "Kotlin", "citations": ["a.md"], "abstain": false}'
        self.assertEqual(parse_answer("blah\n" + line)["answer"], "Kotlin")
        wrapped = json.dumps({"type": "result", "result": "done\n" + line, "total_cost_usd": 0.01})
        self.assertEqual(parse_answer(wrapped)["answer"], "Kotlin")
        jsonl = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": line}})
        self.assertEqual(parse_answer(jsonl)["answer"], "Kotlin")


class ReviewFixesTest(unittest.TestCase):
    def test_usage_not_double_counted(self):
        from kbtrial.runner import find_usage
        u = find_usage(json.dumps({"usage": {"input_tokens": 100, "output_tokens": 5}, "total_cost_usd": 0.01}) + "\n")
        self.assertEqual((u["input_tokens"], u["cost_usd"]), (100, 0.01))

    def test_parent_relative_links(self):
        from kbtrial.health import _resolve
        pages = {"clients/h/index.md": "", "clients/h/p/index.md": "", "index.md": ""}
        self.assertEqual(_resolve("../index.md", "clients/h/p/index.md", pages), "clients/h/index.md")

    def test_near_duplicates_keep_dates(self):
        from kbtrial.health import near_duplicates
        recurring = ["meetings/2026-01-05-erp-cutover-weekly-sync.md", "meetings/2026-01-16-erp-cutover-weekly-sync.md"]
        self.assertEqual(near_duplicates(recurring), 0)  # two meetings of the same series
        self.assertEqual(near_duplicates(["meetings/2026-01-05-erp-sync.md", "meetings/2026-01-05-erp-synch.md"]), 1)
        self.assertEqual(near_duplicates(["projects/erp-cutover.md", "projects/2026-01-05-erp-cutover.md"]), 1)
        self.assertEqual(near_duplicates(["entities/a001.md", "entities/a002.md"]), 0)

    def test_fact_found_action_item_table_row(self):
        from kbtrial.health import fact_found
        f = world.Fact(id="F1", week=1, date="2026-01-08", subject="action:A001", attribute="item",
                       value="Quentin to send the estimate", source="S0019")
        row = "| a001 | send the estimate | [[entities/quentin-sauer]] | done |"
        self.assertTrue(fact_found(f, row))
        self.assertTrue(fact_found(f, "action item a001: quentin to send the estimate."))
        self.assertFalse(fact_found(f, "| a001 | send the estimate | [[entities/paul-lange]] |"))
        self.assertFalse(fact_found(f, "| a002 | send the estimate | [[entities/quentin-sauer]] |"))

    def test_closed_alias_and_first_provenance(self):
        w = world.generate(seed=1, weeks=26)
        done = [f for f in w.facts if f.attribute == "status" and f.value == "done"]
        self.assertTrue(all("closed" in f.aliases for f in done))
        hist = {}
        for f in w.facts:
            hist.setdefault((f.subject, f.attribute), []).append(f)
        for q in questions.generate(w, 2000):
            if q.type == "provenance":
                src = next(f for f in w.facts if f.source == q.gold)
                earlier = [f for f in hist[(src.subject, src.attribute)] if f.value == src.value and (f.date, f.id) < (src.date, src.id)]
                self.assertFalse(earlier, q.text)

    def test_token_boundaries(self):
        q = questions.Question(id="Q", type="aggregation", checkpoint=4, text="t", gold="1", aliases=["one"])
        self.assertFalse(judge.rule_correct(q, {"answer": "none"}))
        self.assertTrue(judge.rule_correct(q, {"answer": "one item"}))
        q2 = questions.Question(id="Q", type="single", checkpoint=4, text="t", gold="Java")
        self.assertFalse(judge.rule_correct(q2, {"answer": "JavaScript"}))

    def test_bootstrap_matches_point_estimate(self):
        from kbtrial.report import bootstrap_ci
        rows = [{"qid": f"A{i}", "correct": True} for i in range(100) for _ in range(3)]
        rows += [{"qid": f"B{i}", "correct": False} for i in range(100)]
        lo, hi = bootstrap_ci(rows, n=500)
        self.assertTrue(lo < 0.75 < hi)

    def test_gen_refuses_existing_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = [sys.executable, "-m", "kbtrial", "gen", "--out", tmp, "--weeks", "2", "--questions", "10", "--checkpoints", "2"]
            subprocess.run(args, cwd=ROOT, check=True, capture_output=True)
            self.assertNotEqual(subprocess.run(args, cwd=ROOT, capture_output=True).returncode, 0)
            subprocess.run(args + ["--force", "--seed", "2"], cwd=ROOT, check=True, capture_output=True)

    def test_report_keys_by_corpus(self):
        from kbtrial.report import _key
        self.assertNotEqual(_key({"corpus": "a", "qid": "Q1"}), _key({"corpus": "b", "qid": "Q1"}))


class EndToEndTest(unittest.TestCase):
    def test_fake_agent_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            run = lambda *a: subprocess.run([sys.executable, "-m", "kbtrial", *a], cwd=ROOT, check=True,
                                            capture_output=True, text=True).stdout
            run("gen", "--out", str(t / "c"), "--weeks", "6", "--questions", "60", "--checkpoints", "4,6")
            for arm in ("R0", "W2", "I1", "O1"):
                rd = t / arm
                run("build", "--corpus", str(t / "c"), "--arm", arm, "--harness", "fake", "--run-dir", str(rd),
                    "--checkpoints", "4,6")
                run("ask", "--run-dir", str(rd), "--questions", str(t / "c" / "questions.jsonl"), "--harness", "fake", "--jobs", "4")
                run("judge", "--run-dir", str(rd), "--questions", str(t / "c" / "questions.jsonl"), "--harness", "fake")
                run("health", "--run-dir", str(rd), "--ledger", str(t / "c" / "ledger.jsonl"))
                self.assertTrue((rd / "judged-fake.jsonl").read_text().strip())
            run("report", *[str(t / a) for a in ("R0", "W2", "I1", "O1")], "--out", str(t / "r.md"))
            self.assertIn("Accuracy by arm", (t / "r.md").read_text())


if __name__ == "__main__":
    unittest.main()
