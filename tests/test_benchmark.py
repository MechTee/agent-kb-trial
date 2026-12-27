"""Benchmark corpora, their proof, set and cause grading, controls, the scheduler and the arms' own tools. Offline."""

import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kbtrial import agents, contextual, coverage, grade, judge, knockout, layouts, matrix, panel, questions, runner, sandbox  # noqa: E402

RATES = ROOT / "benchmark" / "rates.json"


def cli(*args, check=True):
    return subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=check, capture_output=True, text=True)


def gen(out, size, *extra):
    cli("-m", "kbtrial", "gen", "--out", out, "--seed", 7, "--difficulty", "structural", "--size", size, "--rates", RATES, *extra)
    return out


def words(corpus):
    return sum(len(p.read_text(encoding="utf-8").split()) for p in (corpus / "sources").rglob("*.md"))


class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.small, cls.medium = (gen(Path(cls.tmp.name) / s, s) for s in "SM")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_sizes_share_facts_and_questions_and_differ_in_volume(self):
        for name in ("ledger.jsonl", "questions.jsonl"):
            self.assertEqual((self.small / name).read_bytes(), (self.medium / name).read_bytes())
        self.assertGreater(words(self.medium), 10 * words(self.small))

    def test_every_gold_follows_from_the_documents_alone(self):
        # On M the prover also reads all the talk around the facts: talk that stated a value would change an answer.
        for corpus in (self.small, self.medium):
            out = cli("proof/solve.py", corpus).stdout
            self.assertRegex(out, r"^300 of 300 golds proved .*; 240 of 240 also from their listed evidence alone\n$")

    def test_the_prover_rejects_a_wrong_gold(self):
        rows = [json.loads(line) for line in (self.small / "questions.jsonl").read_text().splitlines()]
        spoiled = next(r for r in rows if r["type"] == "set")
        spoiled["gold_set"] = spoiled["gold_set"][1:] or ["A999"]
        path = Path(self.tmp.name) / "spoiled.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        out = cli("proof/solve.py", self.small, "--questions", path, check=False)
        self.assertEqual(out.returncode, 1)
        self.assertIn(f"UNPROVEN {spoiled['id']} ", out.stdout)
        self.assertIn("299 of 300", out.stdout)

    def test_question_mix_and_template_variety(self):
        qs = questions.load(self.small / "questions.jsonl")
        count = {t: sum(q.type == t for q in qs) for t in questions.STRUCTURAL_TYPES}
        self.assertEqual(count, {t: round(300 * share) for t, share in questions.STRUCTURAL_TYPES.items()})
        sets = " ".join(q.text for q in qs if q.type == "set")
        for start in ("Which open action items", "Which commitments", "Which projects does", "as their latest agreed hosting",
                      "For which projects", "Compare the"):
            self.assertIn(start, sets)

    def test_source_ids_do_not_give_the_added_talk_away(self):
        ids = lambda corpus: {p.name.split("-")[3] for p in (corpus / "sources").rglob("*.md")}
        small, added = ids(self.small), ids(self.medium) - ids(self.small)
        self.assertTrue(small < ids(self.medium))
        self.assertLess(sum(max(small) < i for i in added), len(added) / 10)

    def test_questions_with_several_good_wordings_name_their_choices(self):
        for q in questions.load(self.small / "questions.jsonl"):
            offered = q.text.partition(" Answer with one of: ")[2].rstrip(".").split("; ")
            values = [v for vs in questions.CHOICES.values() for v in vs]
            if not q.abstain and q.type in ("single", "temporal", "update", "multi_hop") and q.gold in values:
                self.assertIn(q.gold, offered, q.text)

    def test_the_wording_does_not_give_an_abstention_away(self):
        days = [q.abstain for q in questions.load(self.small / "questions.jsonl") if q.text.startswith("What day was agreed for the ")]
        self.assertGreaterEqual(days.count(False), 4)
        self.assertGreaterEqual(days.count(True), 4)

    def test_counts_are_about_projects_that_have_numbered_items(self):
        for q in questions.load(self.small / "questions.jsonl"):
            if "numbered action items" in q.text:
                self.assertTrue(q.gold_sources, q.text)

    def test_every_layout_holds_every_statement(self):
        known = layouts.Known(self.small, 26)
        self.assertGreater(len(known.rows), 400)
        for arm_id in ("L1", "L2", "L3", "L4", "L5"):
            with tempfile.TemporaryDirectory() as tmp:
                store = Path(tmp) / "store"
                shutil.copytree(ROOT / "arms" / arm_id / "template", store)
                arm = runner.load_arm(arm_id)
                layouts.write(arm["layout"], store, self.small, 26)
                everything = "\n".join(p.read_text(encoding="utf-8") for p in coverage.curated_files(store, arm) if p.suffix != ".db")
                if arm["layout"] == "facts":
                    everything = cli(store / "_tools" / "facts.py", "export").stdout
                for _, what, value, date, source, _ in known.rows:
                    for part in (value, date, source):
                        self.assertIn(part, everything, (arm_id, what))
                self.assertEqual(coverage.coverage(store, arm, self.small, 26)["all"]["stated"], 1.0, arm_id)

    def test_a_fact_that_is_cut_is_gone_and_the_others_stay(self):
        known = layouts.Known(self.small, 26)
        page, what, value = [(p, w, coverage._value(v)) for p, w, v, *_ in known.rows if w == "Hosting"][-1]
        for arm_id in ("L1", "L4", "L5"):  # pages, a table, a database
            with tempfile.TemporaryDirectory() as tmp:
                store, arm = Path(tmp) / "store", runner.load_arm(arm_id)
                shutil.copytree(ROOT / "arms" / arm_id / "template", store)
                layouts.write(arm["layout"], store, self.small, 26)
                self.assertGreater(coverage.cut(store, arm, [(page, what, value)], known), 0)
                after = coverage.coverage(store, arm, self.small, 26)["statements"]
                self.assertEqual([k for k, v in after.items() if v != "stated"], [coverage._label(page, what)], arm_id)

    def test_a_question_about_one_current_value_finds_its_statement(self):
        known, seen = {week: layouts.Known(self.small, week) for week in (4, 12, 26)}, 0
        for q in questions.load(self.small / "questions.jsonl"):
            found = coverage.asked(q, known[q.checkpoint])
            self.assertEqual(found is None, q.type not in ("single", "update"), q.text)
            if found:
                seen += 1
                now = {f"{page[0]} {page[1]}: {what}": (page, value.partition(" (moved")[0]) for page, what, value, _, _, until in known[q.checkpoint].rows if not until}
                page, value = now[found]
                self.assertTrue(any(name.lower() in q.text.lower() for name in (page[1], known[q.checkpoint].codes.get(page[1], page[1]))), (found, q.text))
                self.assertIn(value.lower(), {q.gold.lower(), *map(str.lower, q.aliases)}, q.text)
        self.assertGreater(seen, 20)

    def test_a_store_nobody_maintains_goes_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            layouts.write("pages", store, self.small, 4)
            old = coverage.coverage(store, runner.load_arm("X0"), self.small, 26)["all"]
        self.assertLess(old["stated"], 0.6)
        self.assertGreater(old["stale"], 0.05)

    def test_a_second_page_under_the_codename_counts_unless_it_names_the_project(self):
        arm, known = runner.load_arm("I1"), layouts.Known(self.small, 26)
        (name, code), slug = sorted(known.codes.items())[0], lambda s: s.lower().replace(" ", "-")
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            (store / "projects").mkdir()
            (store / "projects" / f"{slug(name)}.md").write_text(f"# {name}\n- Owner: Ada Berg\n")
            self.assertEqual(coverage.split(store, arm, known), [])
            second = store / "projects" / f"{slug(code)}.md"
            second.write_text(f"# {code}\n- Go-live: 2026-05-01\n")
            self.assertEqual(coverage.split(store, arm, known), [name])
            second.write_text(f"# {code}\n- See [{name}]({slug(name)}.md)\n")
            self.assertEqual(coverage.split(store, arm, known), [])

    def test_a_reader_opened_an_original_only_if_a_call_names_it(self):
        path = "_raw/_archived/week-01/2026-01-05-S0001-doc.md"
        events = [({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": f"/kb/{path}"}}]}}, True),
                  ({"type": "tool_execution_start", "args": {"path": path}}, True),
                  ({"type": "item.completed", "item": {"type": "command_execution", "command": f"cat {path}", "aggregated_output": ""}}, True),
                  ({"type": "item.completed", "item": {"type": "command_execution", "command": "rg Quast", "aggregated_output": path}}, False),
                  ({"type": "tool_execution_end", "result": {"content": [{"type": "text", "text": path}]}}, False),
                  ({"type": "tool_execution_start", "args": {"path": "references/2026-01-05-s0001-doc.md"}}, False),
                  ({"type": "tool_execution_start", "args": {"command": "rg Quast --glob '!_raw/**'"}}, False)]
        with tempfile.TemporaryDirectory() as tmp:
            for event, expected in events:
                trace = Path(tmp) / "t.jsonl.gz"
                with gzip.open(trace, "wt", encoding="utf-8") as f:
                    f.write(json.dumps(event) + "\n")
                self.assertEqual(coverage.opened(trace, runner.load_arm("W1")), expected, event)

    def test_oracle_context_holds_the_evidence_and_nothing_else(self):
        run = Path(self.tmp.name) / "run"
        runner.build(self.small, "R0", "fake", run, checkpoints=(4, 12, 26))
        asker = runner.Asker(run, self.small / "questions.jsonl", "fake", "oracle")
        self.addCleanup(asker.close)
        self.assertFalse({q.type for q in asker.questions} & {"provenance", "abstention"})
        q = asker.questions[0]
        context = runner.full_context(asker.snapshot(q.checkpoint), q.gold_sources)
        self.assertEqual(context.count("=== sources/"), len(set(q.gold_sources)))


class JudgeTest(unittest.TestCase):
    def test_a_citation_may_name_a_database(self):
        q = questions.Question("Q1", "single", 4, "Who owns X?", "Mara Albers", gold_sources=["S0001"])
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store"
            store.mkdir()
            (store / "facts.db").write_bytes(b"SQLite format 3\x00\x99Mara Albers\xff")
            (store / "empty.db").write_bytes(b"\x99")
            for cmd in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "w"], ["tag", "cp-04"]):
                subprocess.run(["git", *cmd], cwd=store, check=True)
            support = lambda *cites: judge.citation_support(Path(tmp), q, {"citations": list(cites)})  # noqa: E731
            self.assertEqual((support("facts.db"), support("empty.db"), support("facts.db", "missing.md")), (1, 0, 0.5))

    def ids(self, answer, gold=("A046", "A047", "A060")):
        q = questions.Question("Q1", "set", 12, "Which open action items are assigned to X? Give all ids.", "; ".join(gold),
                               gold_set=list(gold))
        return judge.rule_correct(q, {"answer": answer})

    def test_id_sets(self):
        for answer in ("A060, A046 and A047", "A046; A047; A060", "A046 (send the estimate), A047 (open; Bison), A060",
                       "A046, A047, A060. A049 is closed, so it is not included.", "- A046\n- A047\n- A060\n\nA049 was completed in week 3.",
                       "**A046**, `A047`, A060 (A049 is done)", "A046, A047, A060, excluding A049",
                       "A046 (estimate), A047 and A060 are still open", "A046, A047, A060; A049 appears closed by inference"):
            self.assertTrue(self.ids(answer), answer)
        for answer in ("A046, A047", "A046, A047, A060, A049", "A046, A047, A060 (done)", "none", ""):
            self.assertFalse(self.ids(answer), answer)

    def test_links_and_parentheses_do_not_hide_members(self):
        for answer in ("[A046](sources/one.md); [A047](sources/two.md); [a060](sources/three.md)", "[A046 (estimate)](x.md), [A047](x.md) and [A060](x.md) are open.",
                       "- Send the estimate (A046)\n- Prepare the slides (A047)\n- Check the contract (A060)", "His open items (A046, A047 and A060)", "A046 (see A049), A047 (A049), A060",
                       "[The estimate](actions/A046.md), [the slides](actions/A047.md), [the contract](actions/A060.md)"):
            self.assertTrue(self.ids(answer), answer)
        for answer in ("A046; A047; A060; [A049](x.md)", "A046, A047, A060, estimate (A049)", "[A046](x.md), [A047](x.md), [A060](x.md) (done)", "[A046](x.md); [A047](A060.md)"):
            self.assertFalse(self.ids(answer), answer)
        q = questions.Question("Q1", "set", 12, "Which?", "ERP; claims portal", gold_set=["ERP", "claims portal"],
                               set_options={"ERP": ["ERP", "Wren"], "claims portal": ["claims portal", "Bison"], "data platform": ["data platform", "Heron"]})
        self.assertEqual([judge.set_f1(q, {"answer": a}) for a in ("[Wren](projects/data-platform.md); [claims portal](x.md)", "[one](projects/erp.md), [two](projects/claims-portal.md)",
                                                                                "ERP; claims portal; [Heron](x.md)")], [1, 1, 0.8])

    def test_ids_in_small_letters_are_the_same_ids(self):
        for answer in ("a046; a047; a060", "The open items are a046, a047 and a060.", "a046, a047 and A060 are open. a049 is closed.", "a046 (estimate), a047, a060 (a049 is done)"):
            self.assertTrue(self.ids(answer), answer)
        for answer in ("The open items are a046 and a047.", "Open are a046, a047, a060 and a049.", "Still a046, a047, a060 (done)."):
            self.assertFalse(self.ids(answer), answer)
        q = questions.Question("Q1", "set", 12, "Which?", "A001; A002", gold_set=["A001", "A002"])
        self.assertEqual([judge.set_f1(q, {"answer": a}) for a in ("a001; a002", "Only a001.")], [1, 2 / 3])

    def test_named_sets(self):
        options = {"data platform": ["data platform", "Heron"], "claims portal": ["claims portal", "Bison"], "ERP": ["ERP", "Wren"]}
        q = questions.Question("Q1", "set", 12, "Which projects does X own now?", "claims portal; data platform",
                               gold_set=["claims portal", "data platform"], set_options=options)
        for answer in ("data platform; claims portal", "Heron and Bison", "The data platform (since March) and the claims portal. ERP is no longer his.",
                       "claims-portal; data-platform", "projects/claims-portal.md, projects/data-platform.md", "Data-Platform and claims_portal",
                       "Heron and Bison. No other project is his: ERP was handed over in March."):
            self.assertTrue(judge.rule_correct(q, {"answer": answer}), answer)
        for answer in ("data platform", "data platform, claims portal, ERP", "data-platform; claims-portal; erp", "data-platform"):
            self.assertFalse(judge.rule_correct(q, {"answer": answer}), answer)

    def test_a_value_in_the_spelling_of_its_file_name(self):
        q = questions.Question("Q1", "single", 12, "Which project is meant?", "data platform", distractors=["claims portal"])
        self.assertTrue(judge.rule_correct(q, {"answer": "data-platform"}))
        self.assertFalse(judge.rule_correct(q, {"answer": "claims-portal"}))
        q = questions.Question("Q2", "single", 12, "When is the go-live?", "2026-05-01", distractors=["2026-05-02"])
        self.assertTrue(judge.rule_correct(q, {"answer": "go-live on 2026-05-01"}))
        self.assertFalse(judge.rule_correct(q, {"answer": "go-live on 2026-05-02"}))

    def test_changed_attributes(self):
        options = {"go-live date": ["go-live date", "go-live"], "owner": ["owner"], "status": ["status"]}
        q = questions.Question("Q1", "set", 12, "Compare the Otter project on 2026-01-09 with today. Which of these are different now: go-live date, owner, status? Name only those that are different.",
                               "go-live date", gold_set=["go-live date"], set_options=options)
        for answer in ("go-live date", "Only the go-live date (2026-05-01 before, 2026-06-01 now). Owner and status are unchanged.",
                       "The go-live date changed; owner and status remain the same"):
            self.assertTrue(judge.rule_correct(q, {"answer": answer}), answer)
        self.assertFalse(judge.rule_correct(q, {"answer": "go-live date and owner"}))
        self.assertAlmostEqual(judge.set_f1(q, {"answer": "go-live date and owner"}), 2 / 3)

    def test_what_takes_a_member_out_depends_on_the_question(self):
        """"Still" speaks for a project that somebody owns and against one whose date has moved."""
        projects = {"customer portal": ["customer portal", "Otter"], "ERP": ["ERP", "Wren"], "data platform": ["data platform", "Heron"]}
        fields = {f: [f] for f in ("go-live date", "hosting", "owner", "status")}
        owned, hosted = "Which projects does Anna Weber own now? Name all of them.", "Which projects have IONOS as their latest agreed hosting? Name all of them."
        moved = "For which projects was an existing go-live date moved to another day in January 2026? Name all of them."
        differ = "Compare the Otter project on 2026-01-09 with today. Which of these are different now: go-live date, hosting, owner, status? Name only those that are different."

        def right(text, answer, gold=("customer portal",), options=projects):
            return judge.rule_correct(questions.Question("Q1", "set", 12, text, "; ".join(gold), gold_set=list(gold), set_options=options), {"answer": answer})

        for text, answer in ((owned, "Anna still owns customer portal."), (owned, "The customer portal remains hers. ERP was handed over to Mara Albers."),
                             (owned, "The customer portal was handed over from Mara Albers to Anna Weber in March."), (owned, "customer portal; ERP was handed over to Mara Albers"),
                             (owned, "The customer portal is hers, no others."), (owned, "The customer portal is completed and hers."),
                             (hosted, "The customer portal has moved from Azure to IONOS."), (hosted, "Otter is still on IONOS. ERP has moved to AWS, and Heron moved away from IONOS."),
                             (moved, "customer portal moved from January 3 to February 2."), (moved, "Otter was moved to 2 February. The date of ERP is unchanged, and Heron still has its first one.")):
            self.assertTrue(right(text, answer), answer)
        for text, answer in ((owned, "Anna still owns customer portal and ERP."), (owned, "The customer portal was handed over to Mara Albers."), (owned, "The customer portal is no longer hers."),
                             (hosted, "The customer portal has moved from IONOS to Azure."), (moved, "The customer portal still has its first date.")):
            self.assertFalse(right(text, answer), answer)
        for answer in ("The hosting moved from Azure to GCP, and the status is now done. Owner and go-live date are unchanged.", "hosting; status; the owner is still Mara"):
            self.assertTrue(right(differ, answer, ("hosting", "status"), fields), answer)
        for answer in ("A046, A047 and A060 are still assigned to her.", "A046, A047 and A060 remain with her; A049 remains closed", "Open: A046, A047, A060, closed: A049"):
            self.assertTrue(self.ids(answer), answer)

    def test_a_plain_answer_is_compared_as_a_value(self):
        row = runner.parse_answer('{"answer": ["Heron", "claims portal"], "note": "ERP left in May.", "citations": [], "abstain": false}')
        self.assertEqual((row["answer"], row["note"]), ("Heron; claims portal", "ERP left in May."))
        q = questions.Question("Q1", "set", 4, "?", "claims portal; data platform", gold_set=["claims portal", "data platform"],
                               set_options={"data platform": ["data platform", "Heron"], "claims portal": ["claims portal", "Bison"], "ERP": ["ERP", "Wren"]})
        self.assertTrue(judge.rule_correct(q, row))
        for answer in ("Heron; claims portal; ERP", "Heron", "Heron; claims portal; warehouse rollout"):
            self.assertFalse(judge.rule_correct(q, {"answer": answer}), answer)
        q = questions.Question("Q2", "update", 4, "?", "vendor delay", aliases=["Lieferantenverzug"], distractors=["legal review"])
        self.assertTrue(judge.rule_correct(q, {"answer": "Vendor delay"}))
        self.assertFalse(judge.rule_correct(q, {"answer": "legal review"}))
        for answer, right in (("Vendor delay; legal review", False), ("vendor delay or legal review", False), ("vendor delay; Lieferantenverzug", True), ("vendor delay (was: legal review)", True)):
            self.assertEqual(judge.rule_correct(q, {"answer": answer}), right, answer)

    def test_a_day_named_only_as_a_proposal_is_no_decision(self):
        q = questions.Question("Q1", "abstention", 12, "What day was agreed for the security review for Otter?", "not in the knowledge base",
                               abstain=True, abstention_kind="undecided", proposed_values=["Friday"])
        for answer in ("Friday (tentative: a stated preference, not a confirmed date)", "not in the knowledge base",
                       "Friday (2026-01-09), as proposed in the kickoff; not confirmed in the knowledge base", "No day was agreed; Friday was only a preference."):
            self.assertTrue(judge.rule_correct(q, {"answer": answer}), answer)
        for answer in ("Friday", "Friday, confirmed in the charter", "It is on Friday"):
            self.assertFalse(judge.rule_correct(q, {"answer": answer}), answer)

    def test_a_judge_does_not_grade_its_own_family(self):
        with self.assertRaises(SystemExit):
            panel.judge(Path("."), Path("q"), "haiku", "haiku")

    def test_a_verdict_lasts_as_long_as_the_judge_sees_the_same(self):
        source = questions.Question(id="Q1", text="Which document says so?", gold="S0001", type="provenance", checkpoint=4, gold_sources=["S0001"])
        cited = lambda answer, files: panel._seen(source, {"answer": answer, "abstain": False, "citations": files})
        self.assertNotEqual(cited("the charter", ["S0002.md"]), cited("the charter", ["S0001.md"]))
        self.assertEqual(cited("S0001", ["a.md"]), cited("S0001", ["b.md"]))  # the answer names its source, so the judge sees no files
        other = questions.Question(id="Q1", text=source.text, gold="S0002", type="provenance", checkpoint=4, gold_sources=["S0002"])
        self.assertNotEqual(panel._seen(other, {"answer": "S0001"}), panel._seen(source, {"answer": "S0001"}))  # a corpus made anew has other facts

    def test_the_accepted_session_is_measured_not_the_failed_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "traces" / "luna-api").mkdir(parents=True)
            for name in ("Q0001.jsonl.gz", "Q0001-try1.jsonl.gz", "Q0001-try2.jsonl.gz", "Q0002.jsonl.gz"):
                (run / "traces" / "luna-api" / name).touch()
            rows = [{"qid": "Q0001", "checkpoint": 4, "attempts": 1, "waits": 2}, {"qid": "Q0002", "checkpoint": 4, "attempts": 1, "waits": 0}, {"qid": "Q0003", "checkpoint": 12, "attempts": 1}]
            (run / "answers-luna-api.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertEqual({q: t.name for q, t in grade.sessions(run, 4)["luna-api"].items()}, {"Q0001": "Q0001-try2.jsonl.gz", "Q0002": "Q0002.jsonl.gz"})
            self.assertEqual(grade.sessions(run, 12), {})


class AgentOutputTest(unittest.TestCase):
    def parse(self, name, *events):
        h = runner.load_harness(name)
        return agents._PARSE[h["format"]](h, list(events))

    def test_claude(self):
        text, usage, error = self.parse("haiku", {"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}, {
            "type": "result", "subtype": "success", "result": "A", "num_turns": 2,
            "usage": {"input_tokens": 1_000_000, "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 0, "output_tokens": 1_000_000}})
        self.assertEqual((text, error, usage["tool_calls"], usage["input_tokens"]), ("A", None, 1, 2_000_000))
        self.assertAlmostEqual(usage["cost_usd"], 0.10 + 0.01 + 0.50)

    def test_what_a_failed_call_has_used_is_counted(self):
        h = runner.load_harness("haiku")
        first = self.parse("haiku", {"type": "result", "subtype": "success", "result": "A", "num_turns": 2, "total_cost_usd": 0.30, "usage": {"input_tokens": 1, "output_tokens": 100}})[1]
        broken = self.parse("haiku")[1]  # the next turn of this session ends without a report
        self.assertEqual(agents.used_since(h, broken, first)["cost_usd"], 0)  # and takes back nothing of the first one
        tokens = {"input_tokens": 1_000, "output_tokens": 100}
        replies = [{"status": "incomplete", "incomplete_details": {"reason": "content_filter"}, "usage": tokens, "output": []},
                   {"status": "completed", "usage": tokens, "output": [{"type": "message", "content": [{"text": "A"}]}]}]
        with mock.patch.object(agents, "_post", side_effect=replies), mock.patch.object(Path, "read_text", return_value="key"), mock.patch("time.sleep"):
            r = agents.chat({**h, "chat": {"api": "openai", "key": "none", "tokens_per_minute": 1_000_000}}, "?")
        self.assertEqual((r["text"], r["error"], r["usage"]["input_tokens"], r["usage"]["output_tokens"]), ("A", None, 2_000, 200))

    def test_claude_code_knows_the_price_of_long_requests(self):
        def turn(cost, output):
            return self.parse("haiku", {"type": "result", "subtype": "success", "result": "A", "num_turns": 2, "total_cost_usd": cost,
                                        "usage": {"input_tokens": 1, "output_tokens": output}})[1]
        h = runner.load_harness("haiku")
        first, second = turn(0.30, 100), turn(0.35, 40)  # a resumed session: the cost adds up, the tokens start again
        self.assertAlmostEqual(agents.used_since(h, second, first)["cost_usd"], 0.05)
        self.assertEqual(agents.used_since(h, second, first)["output_tokens"], 40)
        self.assertAlmostEqual(agents.cost(h, 200_000, 0, 0, 1_000, one_request=True), 0.1025)

    def test_running_out_of_turns_is_an_answer_and_an_api_error_is_not(self):
        usage = {"input_tokens": 1, "output_tokens": 1}
        self.assertIsNone(self.parse("haiku", {"type": "result", "subtype": "error_max_turns", "is_error": True, "usage": usage})[2])
        self.assertTrue(self.parse("haiku", {"type": "result", "subtype": "success", "is_error": True, "result": "limit", "usage": usage})[2])
        self.assertTrue(self.parse("luna", {"type": "turn.failed", "error": {"message": "limit"}})[2])
        self.assertTrue(self.parse("hydrogen")[2])

    def test_codex_counts_cached_input_once(self):
        text, usage, error = self.parse("luna", {"type": "item.completed", "item": {"type": "agent_message", "text": "A"}}, {
            "type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 5}})
        self.assertEqual((text, error, usage["input_tokens"], usage["cached_tokens"]), ("A", None, 100, 80))

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_the_sandbox_shows_the_store_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store"
            store.mkdir()
            (Path(tmp) / "ledger.jsonl").write_text("gold")
            (store / "a.md").write_text("fact")
            script = f"cat a.md; ls -A /home/agent; ls -d {ROOT} {tmp} /home/*/; echo x > b.md; env | grep -c SECRET"
            argv, env = sandbox.wrap(["sh", "-c", script], store, False, {"SECRET": "s"})
            self.assertNotIn("s", argv)
            out = subprocess.run(argv, env=env, capture_output=True, text=True)
            if "No permissions" in out.stderr or "Operation not permitted" in out.stderr:
                self.skipTest("unprivileged user namespaces are not available")
            self.assertEqual(out.stdout.split(), ["fact/home/agent/", "1"])
            self.assertFalse((store / "b.md").exists())


class ArmToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def store(self, arm):
        d = Path(self.tmp.name) / arm
        shutil.copytree(ROOT / "arms" / arm / "template", d)
        return d

    def run_tool(self, store, *args, stdin=None, check=True):
        p = subprocess.run([sys.executable, *args], cwd=store, input=stdin, capture_output=True, text=True)
        if check:
            self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout + p.stderr

    def test_contextual_search_finds_a_passage_by_its_context_only(self):
        contexts = '["The Bison steering meeting discusses the budget."]'
        for arm, found in (("R2", False), ("C1", True)):
            store = self.store(arm)
            week = store / "sources" / "week-01"
            week.mkdir(parents=True)
            (week / "2026-01-05-S0001-chat.md").write_text("# Chat\n\nDate: 2026-01-05\n\nWe will cut it by ten percent.\n")
            if arm == "C1":
                with mock.patch.object(agents, "chat", return_value={"text": contexts, "usage": {}, "seconds": 1, "error": None}):
                    self.assertIsNone(contextual.situate(store, 1, {})["error"])
            self.run_tool(store, "_tools/search.py", "index")
            self.assertEqual("S0001" in self.run_tool(store, "_tools/search.py", "steering budget"), found)
            self.assertIn("S0001", self.run_tool(store, "_tools/search.py", "ten percent"))

    def test_every_try_to_write_contexts_takes_time(self):
        store = self.store("C1")
        week = store / "sources" / "week-01"
        week.mkdir(parents=True)
        (week / "2026-01-05-S0001-chat.md").write_text("# Chat\n\nWe will cut it by ten percent.\n")
        said = lambda text, seconds: {"text": text, "usage": {"cost_usd": 0.5}, "seconds": seconds, "error": None}  # noqa: E731
        for replies, spent, fails in (([said("no list", 10), said('["The Bison meeting."]', 1)], (11, 1.0), False), ([said("no list", 10)] * 4, (40, 2.0), True)):
            with mock.patch.object(agents, "chat", side_effect=replies):
                r = contextual.situate(store, 1, {})
            self.assertEqual(((r["seconds"], r["usage"]["cost_usd"]), bool(r["error"])), (spent, fails))

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_the_command_of_the_wiki_works_without_the_documents(self):
        """Its wrapper has to find the vault in a snapshot that has lost `_raw`, and must not take the root of the disk for one."""
        tools, vault, elsewhere = (Path(self.tmp.name).resolve() / name for name in ("tools", "vault", "elsewhere"))
        for d in (tools / "bin", tools / "lib" / "obsidian_wiki", vault / "projects", elsewhere):
            d.mkdir(parents=True)
        command = tools / "bin" / "obsidian-wiki"
        command.write_text((ROOT / "arms" / "W1" / "template" / "setup.sh").read_text().split("<<'EOF'\n")[1].split("\nEOF\n")[0] + "\n")
        command.chmod(0o755)
        (tools / "lib" / "obsidian_wiki" / "__main__.py").write_text("import os, sys\nprint(os.getcwd(), sorted(os.listdir('..')), *sys.argv[1:])\n")
        (vault / ".env").write_text("OBSIDIAN_VAULT_PATH=.\n")
        run = lambda cwd: subprocess.run([command, "lint"], cwd=cwd, capture_output=True, text=True)  # noqa: E731
        inside, outside = run(vault / "projects"), run(elsewhere)
        if "No permissions" in inside.stderr or "Operation not permitted" in inside.stderr:
            self.skipTest("unprivileged user namespaces are not available")
        self.assertEqual((inside.returncode, inside.stdout.strip()), (0, f"{vault}/projects ['.env', 'projects'] lint"), inside.stderr)
        self.assertNotEqual(outside.returncode, 0)
        self.assertEqual(outside.stdout, "")
        self.assertIn("no vault", outside.stderr)

    def test_a_changed_store_differs_from_the_first_one_only_in_the_facts(self):
        tmp = Path(self.tmp.name)
        corpus, run, out = gen(tmp / "c-S", "S", "--questions", 60), tmp / "runs" / "c-S-L2-fake", tmp / "changed" / "c-S-L2-fake"
        runner.build(corpus, "L2", "fake", run, weeks=4)
        (run / "tools" / "bin").mkdir(parents=True)  # what the setup of an arm has installed beside the store
        (run / "tools" / "bin" / "wiki").write_text("#!/bin/sh\n")
        asked = [q for q in questions.load(corpus / "questions.jsonl") if q.checkpoint == 4]
        (run / "answers-fake.jsonl").write_text("".join(json.dumps({"qid": q.id, "checkpoint": 4}) + "\n" for q in asked))
        grade.measure(run)
        meta = json.loads((run / "run.json").read_text())
        (run / "run.json").write_text(json.dumps({**meta, "checkpoints": [4]}))
        knockout.prepare(run, out, corpus, "fake")
        gone = json.loads((out / "knockout.json").read_text())["cp-04"]
        self.assertTrue(gone["lines"] and gone["questions"])
        self.assertEqual(runner._tools_bin(out), runner._tools_bin(run))
        documents = lambda store: sorted((p.name, p.read_text()) for p in (store / "sources").rglob("*.md"))  # noqa: E731
        self.assertEqual(documents(out / "store"), documents(run / "store"))
        grade.measure(out)
        before, after = (json.loads((d / "stores.json").read_text())["cp-04"]["statements"] for d in (run, out))
        known = layouts.Known(corpus, 4)
        for q in asked:
            if q.id in gone["questions"]:
                self.assertEqual((before[coverage.asked(q, known)], after[coverage.asked(q, known)] == "stated"), ("stated", False), q.text)
        with mock.patch.object(sys, "argv", ["knockout", str(run.parent), str(out.parent), run.name, "--corpora", str(tmp), "--reader", "fake"]):
            knockout.main()
        self.assertEqual({json.loads(line)["qid"] for line in (out / "answers-fake.jsonl").read_text().splitlines()}, set(gone["questions"]))
        self.assertEqual(list(out.glob("snapshots-*")), [])  # the copies that the agents read are gone

    def test_temporal_facts_keep_history(self):
        store = self.store("T1")
        tool = "_tools/facts.py"
        self.run_tool(store, tool, "init")
        fact = {"source": "Heron", "relation": "OWNED_BY", "target": "Ada Berg", "fact": "Ada Berg owns Heron", "valid_at": "2026-01-05", "episode": "S0001"}
        self.run_tool(store, tool, "add", "-", stdin=json.dumps(fact))
        new = {**fact, "target": "Ben Fuchs", "fact": "Ben Fuchs owns Heron", "valid_at": "2026-03-02", "episode": "S0090"}
        out = self.run_tool(store, tool, "add", "-", stdin=json.dumps(new))
        self.assertIn("#1 [2026-01-05] Ada Berg owns Heron", out)
        self.run_tool(store, tool, "invalidate", "#1", "--at", "2026-03-02")
        self.assertNotIn("Ada Berg", self.run_tool(store, tool, "search", "who owns heron"))
        self.assertIn("Ada Berg owns", self.run_tool(store, tool, "about", "heron", "--on", "2026-02-01"))
        self.assertNotIn("Ben Fuchs", self.run_tool(store, tool, "about", "heron", "--on", "2026-02-01"))
        self.assertIn("nothing was added", self.run_tool(store, tool, "add", "-", stdin='{"source": "x"}', check=False))
        self.assertEqual(len(self.run_tool(store, tool, "export").splitlines()), 2)


class MatrixTest(unittest.TestCase):
    def test_a_budget_cuts_the_same_questions_from_every_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gen(tmp / "corpora" / "c", "S", "--questions", 60)
            block = {"agent": "fake", "corpora": ["c"], "arms": ["R0", "R2"], "checkpoints": [4, 12], "questions_per_checkpoint": 9}
            plan = {"agents": {"fake": {"builds": 1, "asks": 2}}, "blocks": [block], "min_free_mb": 0}
            with mock.patch.object(runner, "_in_sandbox", return_value={"rc": 0, "stderr": ""}), mock.patch("time.sleep"):
                matrix.Matrix(plan, tmp / "corpora", tmp / "runs").run()
            asked = [{json.loads(line)["qid"] for line in (tmp / "runs" / f"c-{arm}-fake" / "answers-fake.jsonl").read_text().splitlines()}
                     for arm in ("R0", "R2")]
            self.assertEqual(asked[0], asked[1])
            self.assertGreaterEqual(len(asked[0]), 14)

    def test_a_restart_remembers_all_that_was_paid(self):
        """Rate limits and failed answers cost money too, also after the second restart, when the failed rows have left the answer file."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            corpus = gen(tmp / "corpora" / "c", "S", "--questions", 60)
            runner.build(corpus, "R0", "fake", tmp / "runs" / "c-R0-fake", weeks=4)
            good, bad = questions.load(corpus / "questions.jsonl")[:2]
            row = lambda q, usd, lost, error: json.dumps({"qid": q.id, "question": q.text, "checkpoint": q.checkpoint, "rc": 0, "error": error, "usage": {"cost_usd": usd}, "lost_usd": lost}) + "\n"  # noqa: E731
            answers = tmp / "runs" / "c-R0-fake" / "answers-fake.jsonl"
            answers.write_text(row(good, 1.0, 9.0, False) + row(bad, 2.0, 0.5, True))
            (answers.parent / "answers-fake-api.jsonl").write_text(row(good, 70.0, 0.0, False))  # another agent with a similar name
            for restart in range(3):
                self.assertAlmostEqual(matrix.spent(tmp / "runs", "fake"), 12.5, msg=f"restart {restart}")
                asker = runner.Asker(answers.parent, corpus / "questions.jsonl", "fake")
                asker.close()
                self.assertEqual(asker.done, {good.id})

    def test_a_budget_counts_what_every_process_spends(self):
        """One process builds and another one asks. Both have to stop when the sum of what they paid reaches the limit."""
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            logs = runs / "c-R0-fake" / "logs"
            logs.mkdir(parents=True)
            plan = {"agents": {"fake": {"builds": 1, "asks": 1, "max_usd": 5}}, "blocks": [], "min_free_mb": 0}
            with mock.patch.object(matrix, "FRESH", 0, create=True):
                asking = matrix.Matrix(plan, Path(tmp), runs)
                (logs / "ingest-w01.json").write_text(json.dumps({"usage": {"cost_usd": 4.5}}))
                (logs / "ingest-w02.json").write_text('{"usage": {"cost_')  # the other process is writing this one
                self.assertTrue(asking.allowed("fake", "asks"))
                (logs / "ingest-w02.json").write_text(json.dumps({"usage": {"cost_usd": 0.5}}))
                self.assertFalse(asking.allowed("fake", "asks"))
                self.assertEqual((asking.agents["fake"]["why"], asking.agents["fake"]["usd"]), ("budget", 5))

    def test_a_store_of_another_corpus_is_not_asked(self):
        """A corpus that was generated again in place has other facts. Its questions do not fit a store built before."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            corpus, run = gen(tmp / "corpora" / "c", "S", "--questions", 60), tmp / "runs" / "c-R0-fake"
            runner.build(corpus, "R0", "fake", run, weeks=4)
            shutil.rmtree(corpus)
            gen(corpus, "S", "--questions", 60, "--seed", 8)
            block = {"agent": "fake", "corpora": ["c"], "arms": ["R0"], "checkpoints": [4], "weeks": 4, "questions_per_checkpoint": 9}
            for builds in (1, 0):  # 0: another process builds, this one only asks
                plan = {"agents": {"fake": {"builds": builds, "asks": 1}}, "min_free_mb": 0, "blocks": [block]}
                with mock.patch("time.sleep"):
                    m = matrix.Matrix(plan, tmp / "corpora", tmp / "runs")
                    m.run()
                self.assertNotIn("built", [b["state"] for b in m.builds])
                self.assertFalse((run / "answers-fake.jsonl").exists())
            self.assertIn("different corpus", (tmp / "runs" / "matrix.log").read_text())

    def test_a_question_that_cannot_be_put_stops_no_worker(self):
        """A store that cannot be prepared raises SystemExit, which ends a thread without a word."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gen(tmp / "corpora" / "c", "S", "--questions", 60)
            answer, failed = runner.Asker.answer, []

            def once(asker, q):
                if not failed:
                    failed.append(q.id)
                    raise SystemExit("prepare failed")
                return answer(asker, q)

            block = {"agent": "fake", "corpora": ["c"], "arms": ["R0"], "checkpoints": [4], "weeks": 4, "questions_per_checkpoint": 9}
            with mock.patch.object(runner.Asker, "answer", once), mock.patch("time.sleep"):
                matrix.Matrix({"agents": {"fake": {"builds": 1, "asks": 1}}, "min_free_mb": 0, "blocks": [block]}, tmp / "corpora", tmp / "runs").run()
            asked = [json.loads(line)["qid"] for line in (tmp / "runs" / "c-R0-fake" / "answers-fake.jsonl").read_text().splitlines()]
            self.assertGreaterEqual(len(asked), 6)
            self.assertNotIn(failed[0], asked)
            self.assertIn("prepare failed", (tmp / "runs" / "matrix.log").read_text())

    def test_a_packed_checkpoint_is_a_checkpoint(self):
        """`git pack-refs` leaves no file for a tag. The questions must be asked all the same."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            corpus, run = gen(tmp / "corpora" / "c", "S", "--questions", 60), tmp / "runs" / "c-R0-fake"
            runner.build(corpus, "R0", "fake", run, weeks=4)
            subprocess.run(["git", "pack-refs", "--all"], cwd=run / "store", check=True)
            self.assertFalse((run / "store" / ".git" / "refs" / "tags" / "cp-04").exists())
            plan = {"agents": {"fake": {"builds": 1, "asks": 1}}, "min_free_mb": 0,
                    "blocks": [{"agent": "fake", "corpora": ["c"], "arms": ["R0"], "checkpoints": [4], "weeks": 4, "questions_per_checkpoint": 9}]}
            with mock.patch("time.sleep"):
                matrix.Matrix(plan, tmp / "corpora", tmp / "runs").run()
            self.assertGreaterEqual(len((run / "answers-fake.jsonl").read_text().splitlines()), 7)

    def ingest(self, harness, *texts):
        """Build two weeks with an agent that says `texts`, turn by turn; the calls and the logged turns of week 1."""
        calls, said = [], iter(texts)

        def session(h, prompt, store, writable, tools, timeout, trace, home, resume):
            calls.append((prompt, home, resume))
            return {"rc": 0, "text": next(said), "stderr": "", "error": None,
                    "usage": {"input_tokens": 100 * len(calls), "cost_usd": 0.01 * len(calls), "tool_calls": 3}}

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gen(tmp / "c", "S", "--questions", 60)
            with mock.patch.object(runner.agents, "work", side_effect=session), mock.patch.object(runner, "_version", return_value="0"):
                runner.build(tmp / "c", "M1", harness, tmp / "run", weeks=2)
            logs = [json.loads((tmp / "run" / "logs" / f"ingest-w01{part}.json").read_text()) for part in ("", "-part2", "-part3")
                    if (tmp / "run" / "logs" / f"ingest-w01{part}.json").exists()]
        return calls, logs

    def test_an_ingest_that_stops_early_goes_on_in_the_same_session(self):
        done = "All filed.\nSTATUS: complete"
        calls, logs = self.ingest("haiku", "Half is filed.\nSTATUS: incomplete", done, done)
        self.assertEqual([r["complete"] for r in logs], [False, True])
        self.assertEqual([(prompt == runner.CONTINUE, resume) for prompt, _, resume in calls], [(False, False), (True, True), (False, False)])
        self.assertEqual(calls[0][1], calls[1][1])
        self.assertNotEqual(calls[1][1], calls[2][1])  # every week starts with an empty home
        self.assertFalse(calls[2][1].exists())

    def test_a_resumed_codex_session_is_not_paid_twice(self):
        done = "All filed.\nSTATUS: complete"
        _, logs = self.ingest("luna", "STATUS: incomplete", "STATUS: incomplete", done, done)
        self.assertEqual([r["usage"]["input_tokens"] for r in logs], [100, 100, 100])  # Codex reports 100, 200, 300
        self.assertEqual([r["usage"]["tool_calls"] for r in logs], [3, 3, 3])


if __name__ == "__main__":
    unittest.main()
