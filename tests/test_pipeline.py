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
