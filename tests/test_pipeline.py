"""Offline tests: generator, questions, judge and the full pipeline with the fake agent."""

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kbtrial import audit, judge, questions, world  # noqa: E402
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

    def test_provenance_distinguishes_the_original_from_explanatory_source_mentions(self):
        q = self.q(type="provenance", gold="S0013", gold_sources=["S0013"])
        for answer in ("S0013 is the original introduction; S0078 is only a later forward, not the first recording.",
                       "S0013, not S0078.", "Not S0078 but S0013.", "S0078 is a copy of S0013.",
                       "S0013 was repeated in S0078.", "The original was S0013; the near-duplicate was S0078.",
                       "S0078 was the request; S0013 recorded the answer."):
            with self.subTest(answer=answer):
                self.assertTrue(judge.rule_correct(q, {"answer": answer}))
        for answer in ("S0078, not S0013.", "S0013 or S0078", "S0078; S0013 is a later copy.",
                       "S0013 wasn't the original.", "S0078", "S00130"):
            with self.subTest(answer=answer):
                self.assertFalse(judge.rule_correct(q, {"answer": answer, "citations": ["S0013-email.md"]}))

    def test_provenance_distinguishes_codename_context_from_competing_sources(self):
        q = self.q(type="provenance", gold="S0042", gold_sources=["S0042"],
                   text="Which source first recorded the support window for the Falcon project?")
        for answer in ("S0042 recorded the support window; S0001 establishes the Falcon codename.",
                       "S0001 defines the codename Falcon. The original source is S0042.",
                       "S0042; the Falcon codename was established in S0001."):
            self.assertTrue(judge.rule_correct(q, {"answer": answer}), answer)
        for answer in ("S0001 establishes the Falcon codename.", "S0001, not S0042.",
                       "S0042 or S0001", "S0042 or possibly S0001 establishes the Falcon codename.",
                       "S0001 originally recorded it; S0042 defines the codename."):
            self.assertFalse(judge.rule_correct(q, {"answer": answer, "citations": ["S0042"]}), answer)

    def test_charter_can_both_explain_a_codename_and_record_the_answer(self):
        q = self.q(type="provenance", gold="S0001", gold_sources=["S0001"],
                   text="Which source first recorded that CR means change reviewer on Falcon?")
        for answer in ("S0001 defines the codename Falcon and records that CR means change reviewer.",
                       "The Falcon codename was established in S0001, which also states the CR role."):
            self.assertTrue(judge.rule_correct(q, {"answer": answer}), answer)
        for answer in ("S0001 defines the codename Falcon.",
                       "S0001 defines the codename Falcon and S0002 records the CR role.",
                       "S0002 defines the codename Falcon and records the CR role; S0001 is a copy."):
            self.assertFalse(judge.rule_correct(q, {"answer": answer, "citations": ["S0001"]}), answer)

    def test_aggregation_grades_the_leading_count(self):
        q = self.q(type="aggregation", gold="1", aliases=["one"])
        self.assertFalse(judge.rule_correct(q, {"answer": "3 open; 1 is ambiguous"}))
        self.assertFalse(judge.rule_correct(q, {"answer": "6 open action items (A005, A061); one may be moot"}))
        self.assertTrue(judge.rule_correct(q, {"answer": "1 open action item (A113: Lena Hahn to draft the cutover plan)"}))
        self.assertTrue(judge.rule_correct(q, {"answer": "As of 2026-07-03 there is one open item, A113"}))
        zero = self.q(type="aggregation", gold="0", aliases=["zero"])
        self.assertTrue(judge.rule_correct(zero, {"answer": "0 open action items (all seven recorded items are done)"}))
        self.assertTrue(judge.rule_correct(zero, {"answer": "None; A048 and A049 are both done"}))
        self.assertTrue(judge.rule_correct(zero, {"answer": "No open action items; all 7 are done"}))
        three = self.q(type="aggregation", gold="3", aliases=["three"])
        self.assertTrue(judge.rule_correct(three, {"answer": "On 5 June 2026: 3 open"}))
        self.assertTrue(judge.rule_correct(three, {"answer": "There is no doubt: 3"}))
        # a week, checkpoint or abbreviated date before the count is context, not the count
        self.assertTrue(judge.rule_correct(three, {"answer": "As of week 26, there are 3 open action items."}))
        self.assertTrue(judge.rule_correct(three, {"answer": "As of 5 Jun 2026, there are 3 open action items."}))
        self.assertTrue(judge.rule_correct(three, {"answer": "At checkpoint 12: three open"}))
        self.assertFalse(judge.rule_correct(three, {"answer": "In week 3 there were 5 open items"}))
        self.assertFalse(judge.rule_correct(three, {"answer": "3 or 4"}))
        self.assertFalse(judge.rule_correct(three, {"answer": "3 to 5, depending on A029"}))

    def test_gold_must_lead_other_values_of_the_attribute(self):
        q = self.q(gold="Azure", distractors=["AWS", "GCP", "IONOS"])
        self.assertFalse(judge.rule_correct(q, {"answer": "AWS, or possibly Azure"}))
        self.assertTrue(judge.rule_correct(q, {"answer": "Azure (moved from GCP on 2026-03-18)"}))
        self.assertTrue(judge.rule_correct(q, {"answer": "It runs on Azure."}))
        self.assertTrue(judge.multi_value(q, {"answer": "Azure (moved from GCP on 2026-03-18)"}))
        self.assertFalse(judge.multi_value(q, {"answer": "It runs on Azure."}))
        # known limit: a hedge that names the gold first still passes the rule judge. It is flagged, and the LLM
        # judge and the audit decide.
        hedge = {"answer": "Azure, or possibly AWS"}
        self.assertTrue(judge.rule_correct(q, hedge) and judge.multi_value(q, hedge))

    def test_generated_questions_carry_distractors(self):
        w = world.generate(seed=1, weeks=26)
        clouds = {f.value for f in w.facts if f.attribute == "cloud"}
        qs = [q for q in questions.generate(w, 300) if q.type == "single" and "cloud or hosting" in q.text]
        self.assertTrue(qs)
        for q in qs:
            self.assertEqual(set(q.distractors), clouds - {q.gold})

    def test_external_judge_gets_undecided_context_only_for_that_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / "prompt"
            capture = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text(sys.stdin.read())"
            cmd = shlex.join([sys.executable, "-c", capture, str(prompt)])
            q = self.q(type="abstention", gold="not in the knowledge base", abstain=True,
                       abstention_kind="undecided", proposed_values=["Friday"])
            judge.llm_correct(q, {"answer": "not in the knowledge base", "abstain": True}, cmd)
            gold = prompt.read_text().split("Gold answer: ")[1].splitlines()[0]
            self.assertIn("Friday", gold)
            self.assertIn("abstention", gold)
            self.assertIn("not decided", gold)
            self.assertNotIn("not in the knowledge base", gold)
            judge.llm_correct(self.q(), {"answer": "Helix Pharma"}, cmd)
            self.assertIn("Gold answer: Helix Pharma\n", prompt.read_text())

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
                run("audit", "--run-dir", str(rd), "--questions", str(t / "c" / "questions.jsonl"), "--harness", "fake")
                self.assertTrue((rd / "audit-fake.jsonl").read_text().strip())
            q = str(t / "c" / "questions.jsonl")
            for arm, cond in (("R0", "full-context"), ("W2", "curated-only")):  # issue #4 baselines
                for cmd in ("ask", "judge", "audit"):
                    run(cmd, "--run-dir", str(t / arm), "--questions", q, "--harness", "fake", "--condition", cond)
            run("report", *[str(t / a) for a in ("R0", "W2", "I1", "O1")], "--out", str(t / "r.md"))
            self.assertIn("Accuracy by arm", (t / "r.md").read_text())
            self.assertIn("| R0 full-context |", (t / "r.md").read_text())
            self.assertIn("| W2 curated-only |", (t / "r.md").read_text())
            self.assertIn("## Full-context baseline", (t / "r.md").read_text())
            self.assertIn("## Judge and audit", (t / "r.md").read_text())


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
            failed = {f.name: f.read_bytes() for f in (rd / "logs").glob("ingest-w03*.json")}
            self.assertEqual(set(failed), {"ingest-w03.json", "ingest-w03-try1.json"})
            runner.build(t / "c", "W2", "fake", rd, checkpoints=(2, 4), resume=True)
            self.assertEqual({f: (rd / "logs" / f).read_bytes() for f in failed}, failed)  # their cost was paid
            self.assertTrue((rd / "logs" / "ingest-w03-try2.json").exists())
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



    def test_hard_first_names_count_as_distractors(self):
        w = world.generate(seed=1, weeks=12, difficulty="hard")
        q = next(q for q in questions.generate(w, 100, (4, 12)) if q.gold in w.people and q.type in questions.VALUE_TYPES)
        first = q.gold.split()[0]
        other = next(d for d in q.distractors if " " in d).split()[0]
        self.assertIn(other, q.distractors)
        self.assertNotIn(first, q.distractors)
        self.assertFalse(judge.rule_correct(q, {"answer": f"{other}, or possibly {first}"}))
        self.assertTrue(judge.multi_value(q, {"answer": f"{other}, or possibly {first}"}))
        self.assertTrue(judge.rule_correct(q, {"answer": f"{first} (took over from {other})"}))
        # basic corpora accept full names only, so a bare first name stays out of the distractors
        wb = world.generate(seed=1, weeks=12)
        qb = next(q for q in questions.generate(wb, 100, (4, 12)) if q.gold in wb.people and q.type in questions.VALUE_TYPES)
        self.assertTrue(all(" " in d for d in qb.distractors))

    def test_distractors_include_ledger_aliases(self):
        facts = [{"attribute": "status", "value": "active"}, {"attribute": "status", "value": "done", "aliases": ["closed"]}]
        q = questions.Question(id="Q1", type="single", checkpoint=4, text="t", gold="active")
        questions.add_distractors([q], facts)
        self.assertEqual(q.distractors, ["closed", "done"])
        self.assertFalse(judge.rule_correct(q, {"answer": "Closed, or maybe active"}))


class JudgeAuditTest(unittest.TestCase):
    """Issue #10: rule and LLM verdicts side by side, disagreements, and the human audit round trip."""

    STUB = "import sys; p = sys.stdin.read(); print('{\"correct\": %s}' % ('false' if '3 open' in p else 'true'))"
    ANSWERS = {"Q0001": "AWS, or possibly Azure", "Q0002": "Kotlin", "Q0003": "3 open; 1 is ambiguous",
               "Q0004": "Azure (moved from AWS in March)"}

    def make_run(self, t: Path, name: str = "W2-x", arm: str = "W2", llm: bool = True) -> Path:
        corpus = t / "c"
        if not corpus.exists():
            corpus.mkdir()
            facts = [("cloud", "Azure"), ("cloud", "AWS"), ("tech_stack", "Kotlin"), ("tech_stack", "Scala")]
            (corpus / "ledger.jsonl").write_text("".join(
                json.dumps({"id": f"F{i}", "subject": "project:p", "attribute": a, "value": v}) + "\n"
                for i, (a, v) in enumerate(facts)))
            qs = [dict(id="Q0001", type="single", gold="Azure"), dict(id="Q0002", type="single", gold="Kotlin"),
                  dict(id="Q0003", type="aggregation", gold="1", aliases=["one"]),
                  dict(id="Q0004", type="update", gold="Azure")]
            # an older question file: no distractors field
            (corpus / "questions.jsonl").write_text("".join(
                json.dumps({"checkpoint": 4, "text": f"question {q['id']}?", **q}) + "\n" for q in qs))
        rd = t / name
        rd.mkdir()
        (rd / "run.json").write_text(json.dumps({"arm": arm, "harness": "fake", "corpus": str(corpus)}))
        types = {"Q0003": "aggregation", "Q0004": "update"}
        (rd / "answers-fake.jsonl").write_text("".join(
            json.dumps({"qid": qid, "arm": arm, "harness": "fake", "run": name, "checkpoint": 4,
                        "type": types.get(qid, "single"), "answer": ans, "citations": [], "abstain": False}) + "\n"
            for qid, ans in self.ANSWERS.items()))
        env = dict(os.environ)
        env.pop("KBT_JUDGE_CMD", None)
        if llm:
            env["KBT_JUDGE_CMD"] = f"{sys.executable} -c {shlex.quote(self.STUB)}"
        with mock.patch.dict(os.environ, env, clear=True):
            judge.judge(rd, corpus / "questions.jsonl", "fake")
        return rd

    def rows(self, rd: Path, name: str = "judged-fake.jsonl"):
        return {r["qid"]: r for r in map(json.loads, (rd / name).read_text().splitlines())}

    def test_judged_rows_keep_both_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = self.rows(self.make_run(Path(tmp)))
        self.assertEqual([rows[q]["correct_rule"] for q in sorted(rows)], [False, True, False, True])
        self.assertEqual([rows[q]["correct_llm"] for q in sorted(rows)], [True, True, False, True])
        self.assertEqual([rows[q]["disagree"] for q in sorted(rows)], [True, False, False, False])
        self.assertEqual([rows[q]["multi_value"] for q in sorted(rows)], [True, False, False, True])

    def test_audit_sheet_has_disagreements_and_a_fixed_random_tenth(self):
        with tempfile.TemporaryDirectory() as tmp:
            rd = self.make_run(Path(tmp))
            qfile = Path(tmp) / "c" / "questions.jsonl"
            sheet = audit.write_sheet(rd, qfile, "fake")
            rows = self.rows(rd, sheet.name)
            self.assertIn("disagreement", rows["Q0001"]["reasons"])
            self.assertEqual(rows["Q0001"]["answer"], "AWS, or possibly Azure")
            self.assertEqual(rows["Q0001"]["gold"], "Azure")
            self.assertIsNone(rows["Q0001"]["human"])
            self.assertEqual(sum("random" in r["reasons"] for r in rows.values()), 1)  # ceil(10% of 4)
            self.assertTrue(all(r["reasons"] for r in rows.values()))
            # the reviewer's verdicts survive a re-run, and the sample does not move
            lines = [json.loads(x) for x in sheet.read_text().splitlines()]
            for r in lines:
                r["human"] = r["qid"] != "Q0001"
            sheet.write_text("".join(json.dumps(r) + "\n" for r in lines))
            again = self.rows(rd, audit.write_sheet(rd, qfile, "fake").name)
            self.assertEqual(sorted(again), sorted(rows))
            self.assertIs(again["Q0001"]["human"], False)
            # a checked answer stays on the sheet when the judges later agree on it
            judged = [dict(r, disagree=False) for r in self.rows(rd).values()]
            (rd / "judged-fake.jsonl").write_text("".join(json.dumps(r) + "\n" for r in judged))
            self.assertIs(self.rows(rd, audit.write_sheet(rd, qfile, "fake").name)["Q0001"]["human"], False)
            # a verdict is for one answer: a changed answer needs a new check
            ans = [json.loads(x) for x in (rd / "answers-fake.jsonl").read_text().splitlines()]
            ans[0]["answer"] = "Azure"
            (rd / "answers-fake.jsonl").write_text("".join(json.dumps(a) + "\n" for a in ans))
            judged = [dict(r, disagree=True) for r in self.rows(rd).values()]
            (rd / "judged-fake.jsonl").write_text("".join(json.dumps(r) + "\n" for r in judged))
            self.assertIsNone(self.rows(rd, audit.write_sheet(rd, qfile, "fake").name)["Q0001"]["human"])
            # a typo is not a verdict, on reading or on refreshing the sheet
            sheet.write_text(sheet.read_text().replace('"human": null', '"human": "no"', 1))
            with self.assertRaises(SystemExit):
                audit.load([rd])
            with self.assertRaises(SystemExit):
                audit.write_sheet(rd, qfile, "fake")

    def table_row(self, text: str, section: str, arm: str):
        body = text.split(f"## {section}", 1)[1].split("\n## ", 1)[0]
        return next([c.strip() for c in l.strip("|").split("|")] for l in body.splitlines() if l.startswith(f"| {arm} |"))

    def test_mixed_report_recovers_historical_wording_from_the_original_file(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            old = self.make_run(t, llm=False)
            new = self.make_run(t, name="R0-x", arm="R0", llm=False)
            historical = list(self.rows(old).values())
            for row in historical:
                del row["question"]
            grades = old / "judged-fake.jsonl"
            grades.write_text("".join(json.dumps(r) + "\n" for r in historical))
            text = report([old, new], t / "report.md").read_text()
            self.assertIn("| R0 | W2 | 4 | 0 | 0 |", text)

            qfile = t / "c" / "questions.jsonl"
            original = questions.load(qfile)
            for field, value in (("id", "Q9999"), ("checkpoint", 12), ("type", "update")):
                changed = questions.Question(**{**original[0].to_json(), field: value})
                questions.save([changed, *original[1:]], qfile)
                with self.subTest(field=field), self.assertRaises(SystemExit):
                    report([old, new], t / "invalid.md")
            qfile.unlink()
            with self.assertRaisesRegex(SystemExit, "restore the original question file .*questions.jsonl"):
                report([old, new], t / "missing.md")
            self.assertIn("judged answers: 4", report([old], t / "historical.md").read_text())

    def test_report_shows_both_judges_and_the_audit(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            w2 = self.make_run(t)
            r0 = self.make_run(t, name="R0-x", arm="R0", llm=False)
            unaudited = report([w2, r0], t / "before.md").read_text()
            sheet = audit.write_sheet(w2, t / "c" / "questions.jsonl", "fake")
            lines = [json.loads(x) for x in sheet.read_text().splitlines()]
            for r in lines:  # the reviewer overturns the LLM judge on Q0001 and confirms the rest
                r["human"] = False if r["qid"] == "Q0001" else r["correct_llm"]
            sheet.write_text("".join(json.dumps(r) + "\n" for r in lines))
            text = report([w2, r0], t / "after.md").read_text()
        head = ["Arm", "n", "Rule accuracy", "LLM accuracy", "LLM-judged", "Disagreements", "Multi-value answers",
                "Audit sampled", "Audit checked", "Verdicts overturned"]
        self.assertEqual(self.table_row(text, "Judge and audit", "Arm"), head)
        n = str(len(lines))
        self.assertEqual(self.table_row(text, "Judge and audit", "W2"), ["W2", "4", "0.500", "0.750", "4", "1", "2", n, n, "1"])
        self.assertEqual(self.table_row(text, "Judge and audit", "R0"), ["R0", "4", "0.500", "n/a", "0", "n/a", "2", "0", "0", "n/a"])
        # a checked verdict replaces the judge's: W2 was 3/4 by the LLM judge, 2/4 after the audit
        self.assertEqual(self.table_row(unaudited, "Accuracy by arm", "W2")[2], "0.750")
        self.assertEqual(self.table_row(text, "Accuracy by arm", "W2")[2], "0.500")
        self.assertIn("Human audit: not done", unaudited)
        self.assertIn(f"Human audit: {n} of {n} sampled answers checked, 1 judge verdict overturned", text)
        self.assertIn("LLM judge: 4 of 8 answers", text)

    def test_report_ignores_a_verdict_on_an_answer_that_changed(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            rd = self.make_run(t)
            sheet = audit.write_sheet(rd, t / "c" / "questions.jsonl", "fake")
            lines = [json.loads(x) for x in sheet.read_text().splitlines()]
            for r in lines:
                r["human"] = False if r["qid"] == "Q0001" else r["correct_llm"]
            sheet.write_text("".join(json.dumps(r) + "\n" for r in lines))
            self.assertEqual(self.table_row(report([rd], t / "a.md").read_text(), "Accuracy by arm", "W2")[2], "0.500")
            # the answer is regenerated and re-judged, but the sheet is not refreshed
            ans = [json.loads(x) for x in (rd / "answers-fake.jsonl").read_text().splitlines()]
            ans[0]["answer"] = "Azure"
            (rd / "answers-fake.jsonl").write_text("".join(json.dumps(a) + "\n" for a in ans))
            judged = [dict(r, correct_rule=True, correct=True) if r["qid"] == "Q0001" else r for r in self.rows(rd).values()]
            (rd / "judged-fake.jsonl").write_text("".join(json.dumps(r) + "\n" for r in judged))
            stale = {r["qid"]: r for r in audit.load([rd])}["Q0001"]
            self.assertIsNone(stale["human"])
            self.assertTrue(stale["stale"])
            text = report([rd], t / "b.md").read_text()
        self.assertEqual(self.table_row(text, "Accuracy by arm", "W2")[2], "0.750")
        self.assertEqual(self.table_row(text, "Judge and audit", "W2")[8], str(len(lines) - 1))
        self.assertIn("1 audit verdict ignored", text)

    def test_verdict_is_for_the_graded_payload_and_its_own_run_directory(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "s1").mkdir()
            (t / "s2").mkdir()
            a, b = self.make_run(t / "s1"), self.make_run(t / "s2")  # same run name, different parents
            qfile = t / "s1" / "c" / "questions.jsonl"
            sheet = audit.write_sheet(a, qfile, "fake")
            lines = [json.loads(x) for x in sheet.read_text().splitlines()]
            for r in lines:
                r["human"] = False if r["qid"] == "Q0001" else r["correct_llm"]
            sheet.write_text("".join(json.dumps(r) + "\n" for r in lines))
            self.assertEqual(self.table_row(report([a], t / "a.md").read_text(), "Accuracy by arm", "W2")[2], "0.500")
            self.assertEqual(self.table_row(report([b], t / "b.md").read_text(), "Accuracy by arm", "W2")[2], "0.750")
            # 2 + 3 of 8, not 2 + 2: the verdict on s1's Q0001 does not reach s2's
            self.assertEqual(self.table_row(report([a, b], t / "ab.md").read_text(), "Accuracy by arm", "W2")[2], "0.625")
            # same text, other citations: the verdict no longer holds, on reading or on refreshing the sheet
            ans = [json.loads(x) for x in (a / "answers-fake.jsonl").read_text().splitlines()]
            ans[0]["citations"] = ["notes/other.md"]
            (a / "answers-fake.jsonl").write_text("".join(json.dumps(x) + "\n" for x in ans))
            self.assertTrue({r["qid"]: r for r in audit.load([a])}["Q0001"].get("stale"))
            self.assertIsNone(self.rows(a, audit.write_sheet(a, qfile, "fake").name)["Q0001"]["human"])


class BaselinesTest(unittest.TestCase):
    """Issue #4: curated-only and full-context query conditions, reported as their own rows."""

    def _gen(self, out):
        subprocess.run([sys.executable, "-m", "kbtrial", "gen", "--out", str(out), "--weeks", "4", "--seed", "1",
                        "--questions", "30", "--checkpoints", "2,4"], cwd=ROOT, check=True, capture_output=True)

    def answers(self, path: Path):
        return [json.loads(l) for l in path.read_text().splitlines()]

    def make_store(self, t: Path, arm: str, files: dict) -> Path:
        """A run whose week-4 checkpoint holds exactly `files`, and one question about Project Falcon."""
        from kbtrial import runner
        (t / "c").mkdir(exist_ok=True)
        (t / "c" / "questions.jsonl").write_text(json.dumps(
            {"id": "Q0001", "type": "single", "checkpoint": 4, "text": "Which cloud does Falcon use?", "gold": "Azure"}) + "\n")
        rd = t / arm
        store = rd / "store"
        for name, body in files.items():
            (store / name).parent.mkdir(parents=True, exist_ok=True)
            (store / name).write_text(body)
        (rd / "run.json").write_text(json.dumps({"arm": arm, "harness": "fake", "corpus": str(t / "c")}))
        runner._git(store, "init", "-q", "-b", "main")
        runner._git(store, "add", "-A")
        runner._git(store, "commit", "-q", "-m", "week 04")
        runner._git(store, "tag", "cp-04")
        return rd

    def test_curated_only_hides_the_raw_archive(self):
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            rd = self.make_store(t, "W2", {"_raw/_archived/S0001-email.md": "Falcon cloud: Azure\n",
                                           "projects/other.md": "Nothing here.\n"})
            runner.ask(rd, t / "c" / "questions.jsonl", "fake")
            runner.ask(rd, t / "c" / "questions.jsonl", "fake", condition="curated-only")
            [normal] = self.answers(rd / "answers-fake.jsonl")
            [curated] = self.answers(rd / "answers-fake-curated-only.jsonl")
        self.assertEqual((normal["condition"], normal["citations"], normal["abstain"]),
                         ("tools", ["_raw/_archived/S0001-email.md"], False))
        self.assertEqual((curated["condition"], curated["citations"], curated["abstain"]), ("curated-only", [], True))

    def test_full_context_puts_every_source_in_the_prompt(self):
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            filler = "".join(f"Weekly status note {i}: nothing changed.\n" for i in range(4000))  # > 128 KiB: argv cannot carry it
            self.assertGreater(len(filler), 131072)
            rd = self.make_store(t, "R0", {"AGENTS.md": "Search with rg.\n", "sources/week-01/S0001-email.md": "Falcon cloud: Azure\n",
                                           "sources/week-02/S0002-notes.md": filler})
            runner.ask(rd, t / "c" / "questions.jsonl", "fake", condition="full-context")
            [row] = self.answers(rd / "answers-fake-full-context.jsonl")
        self.assertEqual((row["condition"], row["error"], row["abstain"]), ("full-context", False, False))
        self.assertEqual(row["citations"], ["sources/week-01/S0001-email.md"])

    def test_full_context_agent_sees_the_prompt_not_the_store(self):
        from kbtrial import runner
        seen = {}

        def fake_run(cmd, cwd, timeout, path_prepend=None, stdin=None):
            seen.update(cmd=cmd, files=[p.name for p in Path(cwd).rglob("*")], stdin=stdin)
            return {"rc": 0, "seconds": 1.0, "stdout": '{"answer": "Azure", "citations": []}', "stderr": "", "usage": {}}

        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            rd = self.make_store(t, "R0", {"AGENTS.md": "Search with rg.\n", "sources/week-01/S0001-email.md": "Falcon cloud: Azure\n"})
            with mock.patch.object(runner, "run_agent", side_effect=fake_run):
                runner.ask(rd, t / "c" / "questions.jsonl", "fake", condition="full-context")
        self.assertEqual(seen["files"], [])  # nothing to search: the sources are in the prompt
        self.assertIn("sources/week-01/S0001-email.md", seen["stdin"])
        self.assertIn("Falcon cloud: Azure", seen["stdin"])
        self.assertIn("Which cloud does Falcon use?", seen["stdin"])
        self.assertNotIn("Search with rg", seen["stdin"])  # AGENTS.md is about tools, which this condition lacks
        self.assertFalse(any("Falcon" in a for a in seen["cmd"]))

    def test_conditions_keep_their_own_verdicts_and_audit(self):
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            q = t / "c" / "questions.jsonl"
            rd = self.make_store(t, "W2", {"_raw/_archived/S0001-email.md": "Falcon cloud: Azure\n"})
            with mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "KBT_JUDGE_CMD"}, clear=True):
                for cond in ("tools", "curated-only"):
                    runner.ask(rd, q, "fake", condition=cond)
                    judge.judge(rd, q, "fake", condition=cond)
                    audit.write_sheet(rd, q, "fake", condition=cond)
            [tools] = self.answers(rd / "judged-fake.jsonl")
            [curated] = self.answers(rd / "judged-fake-curated-only.jsonl")
            self.assertEqual((tools["condition"], tools["correct"]), ("tools", True))
            self.assertEqual((curated["condition"], curated["correct"]), ("curated-only", False))
            for name, verdict in (("audit-fake.jsonl", False), ("audit-fake-curated-only.jsonl", True)):
                [row] = self.answers(rd / name)  # the reviewer overturns both verdicts
                (rd / name).write_text(json.dumps({**row, "human": verdict}) + "\n")
            rows = [dict(r, _dir=str(rd.resolve())) for r in (tools, curated)]  # as the report loads them
            audit.apply(rows, audit.load([rd]))
        self.assertEqual([r["correct"] for r in rows], [False, True])

    def judged_run(self, t: Path, name: str, arm: str, condition: str, corpus: str, correct: int, n: int = 20):
        rd = t / name
        rd.mkdir(exist_ok=True)
        (rd / "run.json").write_text(json.dumps({"arm": arm, "harness": "fake", "corpus": corpus}))
        sfx = "" if condition == "tools" else f"-{condition}"
        (rd / f"judged-fake{sfx}.jsonl").write_text("".join(json.dumps(
            {"qid": f"Q{i:04d}", "arm": arm, "harness": "fake", "run": name, "checkpoint": 26, "type": "single",
             "condition": condition, "corpus": corpus, "correct": i < correct, "correct_rule": i < correct,
             "false_abstain": False}) + "\n" for i in range(n)))
        return rd

    def test_report_gives_each_condition_a_row_and_judges_the_ceiling(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            runs = [self.judged_run(t, "W2-h1", "W2", "tools", "h1", 18),
                    self.judged_run(t, "W2-h1", "W2", "curated-only", "h1", 12),
                    self.judged_run(t, "R0-h1", "R0", "full-context", "h1", 19),
                    self.judged_run(t, "R0-h2", "R0", "full-context", "h2", 18)]
            text = report(sorted(set(runs)), t / "r.md").read_text()
        row = lambda label: JudgeAuditTest.table_row(None, text, "Accuracy by arm", label)  # noqa: E731
        self.assertEqual(row("W2")[1:3], ["20", "0.900"])
        self.assertEqual(row("W2 curated-only")[1:3], ["20", "0.600"])
        self.assertEqual(row("R0 full-context")[1:3], ["40", "0.925"])
        fc = lambda corpus: JudgeAuditTest.table_row(None, text, "Full-context baseline", corpus)  # noqa: E731
        self.assertEqual(fc("h1"), ["h1", "20", "0.950", "yes", "no: the full-context baseline is at ceiling"])
        self.assertEqual(fc("h2"), ["h2", "20", "0.900", "no", "yes"])
        self.assertIn("| W2 | W2 curated-only | 20 | 6 | 0 |", text)

    def test_report_does_not_pair_different_questions_with_the_same_id(self):
        from kbtrial.report import report
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            a = self.judged_run(t, "a", "R0", "tools", "s1", 1, n=2)
            b = self.judged_run(t, "b", "W2", "tools", "s1", 1, n=2)
            for run, project in ((a, "billing migration"), (b, "Falcon")):
                path = run / "judged-fake.jsonl"
                rows = self.answers(path)
                rows[0]["question"] = f"Who owns the {project} project?"
                rows[1]["question"] = "Who owns the customer portal project?"
                path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            text = report([a, b], t / "report.md").read_text()
            self.assertIn("| R0 | W2 | 1 | 0 | 0 |", text)

    def test_curated_only_needs_a_curated_layer(self):
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            self._gen(t / "c")
            runner.build(t / "c", "R0", "fake", t / "R0", checkpoints=(2, 4))
            with self.assertRaises(SystemExit) as e:
                runner.ask(t / "R0", t / "c" / "questions.jsonl", "fake", condition="curated-only")
            self.assertIn("curated", str(e.exception))

    def test_full_context_is_the_raw_sources_only(self):
        from kbtrial import runner
        with tempfile.TemporaryDirectory() as d:  # a curated store would mix its pages into the ceiling verdict
            t = Path(d)
            rd = self.make_store(t, "W2", {"_raw/_archived/S0001-email.md": "Falcon cloud: Azure\n"})
            with self.assertRaises(SystemExit) as e:
                runner.ask(rd, t / "c" / "questions.jsonl", "fake", condition="full-context")
            self.assertIn("raw", str(e.exception))


if __name__ == "__main__":
    unittest.main()
