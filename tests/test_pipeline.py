"""Offline tests: generator, questions, judge and the full pipeline with the fake agent."""

import json
import re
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

    def test_frontmatter_block_lists(self):
        from kbtrial.health import frontmatter
        fm = frontmatter("---\ntype: meeting\nsources:\n  - /a.md\nstatus:\n---\nbody")
        self.assertEqual(fm["sources"], "- /a.md")
        self.assertEqual(fm["status"], "")

    def test_arm_extra_tools(self):
        from kbtrial.runner import _cmd, _extra_tools, load_arm
        tmpl = ["claude", "-p", "{prompt}", "--allowedTools", "Read,Grep", "--max-turns", "5"]
        w1 = load_arm("W1")
        self.assertEqual(_cmd(tmpl, "q", _extra_tools(w1, "claude", "query"))[4], "Read,Grep,Skill,Bash(obsidian-wiki:*)")
        self.assertEqual(_cmd(tmpl, "q", _extra_tools(load_arm("W2"), "claude", "query"))[4], "Read,Grep")
        self.assertEqual(_cmd(["pi", "-p", "{prompt}"], "q", ["Skill"]), ["pi", "-p", "q"])

    def test_health_skips_hidden_tool_folders(self):
        from kbtrial.health import _pages
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".claude" / "skills" / "wiki-ingest").mkdir(parents=True)
            (root / ".claude" / "skills" / "wiki-ingest" / "SKILL.md").write_text("x")
            (root / "entities").mkdir()
            (root / "entities" / "a.md").write_text("x")
            self.assertEqual(list(_pages(root, [])), ["entities/a.md"])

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


class HardCorpusTest(unittest.TestCase):
    def test_basic_facts_unchanged_and_hard_adds(self):
        a, b = world.generate(seed=2, weeks=12), world.generate(seed=2, weeks=12, difficulty="hard")
        basic = [(f.subject, f.attribute, f.value, f.week) for f in a.facts]
        extra = [(f.subject, f.attribute, f.value, f.week) for f in b.facts]
        it = iter(extra)
        self.assertTrue(all(x in it for x in basic))  # basic facts appear in hard, in order
        self.assertGreater(len(b.sources), len(a.sources))
        self.assertTrue(any(s.noise for s in b.sources))

    def test_hard_facts_derivable_from_sources(self):
        from kbtrial import render
        w = world.generate(seed=3, weeks=26, difficulty="hard", n_projects=16)
        with tempfile.TemporaryDirectory() as d:
            render.render_all(w, Path(d))
            facts = {f.id: f for f in w.facts}
            texts = {s.id: (Path(d) / "sources" / f"week-{s.week:02d}" / render.file_name(s)).read_text() for s in w.sources}
            for s in w.sources:
                t = texts[s.id]
                for fid in s.facts:
                    f = facts[fid]
                    if f.attribute == "go_live" and " moves " in t:
                        continue  # relative date: derivable from the old value stated in the same line
                    if f.attribute == "state" and f.value == "done":
                        owner, _, task = next(x.value for x in w.facts if x.subject == f.subject and x.attribute == "item").partition(" to ")
                        self.assertTrue(f"{f.subject.split(':')[1]} is done" in t or f"{owner} {render.PAST[task]}" in t, (s.id, f))
                        continue
                    if f.attribute in ("owner", "role", "location") and f.subject.startswith(("project", "person")):
                        self.assertTrue(f.value in t or f.value.split()[0] in t, (s.id, f))
                        continue
                    if f.subject.startswith("action:") and f.attribute == "project":
                        code = next(x.value for x in w.facts if x.subject == f"project:{f.value}" and x.attribute == "codename")
                        self.assertTrue(f.value in t or code in t, (s.id, f))  # codename, defined in the charter
                        continue
                    if f.attribute == "item":
                        owner, _, task = f.value.partition(" to ")
                        self.assertTrue(owner in t and task in t, (s.id, f))
                        continue
                    self.assertTrue(any(v.lower() in t.lower() for v in [f.value] + f.aliases), (s.id, f))
                # an action's states keep their order within a document
                for m in set(re.findall(r"(A\d{3}) is (?:open|done)", t)):
                    seq = re.findall(m + r" is (open|done)", t)
                    self.assertNotEqual(seq[:2], ["done", "open"], (s.id, m))

    def test_hard_first_name_alias(self):
        w = world.generate(seed=1, weeks=12, difficulty="hard")
        qs = questions.generate(w, 100, (4, 12))
        owner_qs = [q for q in qs if q.gold in w.people]
        self.assertTrue(owner_qs and all(q.gold.split()[0] in q.aliases for q in owner_qs))


class FailureHandlingTest(unittest.TestCase):
    def test_build_stops_on_failure_and_resumes(self):
        import os
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            subprocess.run([sys.executable, "-m", "kbtrial", "gen", "--out", str(t / "c"), "--weeks", "4",
                            "--questions", "30", "--checkpoints", "2,4"], cwd=ROOT, env=env, check=True, capture_output=True)
            rd = t / "W2"
            os.environ["KBT_FAKE_FAIL_WEEK"] = "3"
            try:
                with self.assertRaises(SystemExit):
                    runner.build(t / "c", "W2", "fake", rd, checkpoints=(2, 4), retries=1, retry_wait=0)
            finally:
                del os.environ["KBT_FAKE_FAIL_WEEK"]
            store = rd / "store"
            self.assertEqual(runner._last_week(store), 2)
            self.assertFalse((store / "_raw" / "week-03").exists())  # failed week rolled back
            self.assertTrue((rd / "logs" / "ingest-w03-try1.json").exists())
            runner.build(t / "c", "W2", "fake", rd, checkpoints=(2, 4), resume=True)
            self.assertEqual(runner._last_week(store), 4)
            self.assertIn("cp-04", runner._git(store, "tag").split())

            q = t / "c" / "questions.jsonl"
            os.environ["KBT_FAKE_FAIL_QUERY"] = "1"
            try:
                runner.ask(rd, q, "fake", jobs=2)
            finally:
                del os.environ["KBT_FAKE_FAIL_QUERY"]
            rows = [json.loads(l) for l in (rd / "answers-fake.jsonl").read_text().splitlines()]
            self.assertTrue(rows and all(r["error"] for r in rows))
            runner.ask(rd, q, "fake", jobs=2)  # failed rows are asked again and replaced
            rows = [json.loads(l) for l in (rd / "answers-fake.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), len({r["qid"] for r in rows}))
            self.assertFalse(any(r["error"] for r in rows))


class Pr3ReviewTest(unittest.TestCase):
    """Findings from the review of PR #3."""

    def _gen(self, out, seed=1):
        import os
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        subprocess.run([sys.executable, "-m", "kbtrial", "gen", "--out", str(out), "--weeks", "4", "--seed", str(seed),
                        "--questions", "30", "--checkpoints", "2,4"], cwd=ROOT, env=env, check=True, capture_output=True)

    def test_llm_render_keeps_template_when_facts_cannot_be_checked(self):
        import os
        from kbtrial import render
        for diff in ("basic", "hard"):
            w = world.generate(seed=1, weeks=26, difficulty=diff)
            with tempfile.TemporaryDirectory() as d:
                t = Path(d)
                render.render_all(w, t / "tpl", "template")
                os.environ["KBT_RENDER_CMD"] = f"{sys.executable} -c pass"  # a renderer that returns nothing
                try:
                    fb = render.render_all(w, t / "llm", "llm", ROOT / "prompts" / "render.md")
                finally:
                    del os.environ["KBT_RENDER_CMD"]
                self.assertEqual(fb, len(w.sources))
                for f in (t / "tpl").rglob("*.md"):
                    self.assertEqual(f.read_text(), (t / "llm" / f.relative_to(t / "tpl")).read_text())

    def test_preserves_facts(self):
        from kbtrial.render import preserves_facts
        from types import SimpleNamespace as F
        draft = "- Owner is Ada Lovelace.\n- A008 was closed."
        facts = [F(value="Ada Lovelace"), F(value="done")]  # "done" is worded as "closed": not checkable
        self.assertFalse(preserves_facts(draft, "Ada Lovelace owns it.", facts))
        self.assertTrue(preserves_facts(draft, "Ada Lovelace owns it.", facts[:1]))
        self.assertFalse(preserves_facts(draft, "Someone owns it.", facts[:1]))
        self.assertFalse(preserves_facts(draft, "  ", []))

    def test_resume_refuses_another_corpus(self):
        import os
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            self._gen(t / "c1", seed=1)
            self._gen(t / "c2", seed=2)
            rd = t / "W2"
            os.environ["KBT_FAKE_FAIL_WEEK"] = "3"
            try:
                with self.assertRaises(SystemExit):
                    runner.build(t / "c1", "W2", "fake", rd, checkpoints=(2, 4), retry_wait=0)
            finally:
                del os.environ["KBT_FAKE_FAIL_WEEK"]
            with self.assertRaises(SystemExit) as e:
                runner.build(t / "c2", "W2", "fake", rd, checkpoints=(2, 4), resume=True)
            self.assertIn("different corpus", str(e.exception))
            self.assertEqual(runner._last_week(rd / "store"), 2)
            self._gen(t / "c1b", seed=1)  # an identical regeneration elsewhere is the same corpus
            runner.build(t / "c1b", "W2", "fake", rd, checkpoints=(2, 4), resume=True)
            self.assertEqual(runner._last_week(rd / "store"), 4)

            q = t / "c1" / "questions.jsonl"
            runner.ask(rd, q, "fake", jobs=2, limit=3)
            with self.assertRaises(SystemExit) as e:  # answers of another model are not reused or mixed
                runner.ask(rd, q, "fake", jobs=2, model="other-model")
            self.assertIn("query model", str(e.exception))
            runner.ask(rd, q, "fake", jobs=2)  # same model: continues

    def test_query_retries_count_all_attempts(self):
        from unittest import mock
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            self._gen(t / "c")
            rd = t / "R0"
            runner.build(t / "c", "R0", "fake", rd, checkpoints=(2, 4))
            fail = {"rc": 1, "seconds": 10.0, "stdout": json.dumps({"is_error": True, "result": "boom"}),
                    "stderr": "", "usage": {"input_tokens": 1000, "output_tokens": 10, "cost_usd": 0.10, "turns": 2}}
            ok = {"rc": 0, "seconds": 2.0, "stdout": json.dumps({"result": '{"answer": "x", "citations": []}'}),
                  "stderr": "", "usage": {"input_tokens": 200, "output_tokens": 5, "cost_usd": 0.02, "turns": 1}}
            with mock.patch.object(runner, "run_agent", side_effect=[fail, ok]), mock.patch.object(runner.time, "sleep"):
                runner.ask(rd, t / "c" / "questions.jsonl", "fake", limit=1, retries=1)
            row = json.loads((rd / "answers-fake.jsonl").read_text().splitlines()[0])
            self.assertFalse(row["error"])
            self.assertEqual(row["attempts"], 2)
            self.assertAlmostEqual(row["usage"]["cost_usd"], 0.12)
            self.assertEqual(row["usage"]["input_tokens"], 1200)
            self.assertAlmostEqual(row["seconds"], 12.0)


if __name__ == "__main__":
    unittest.main()
