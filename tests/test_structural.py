"""Offline corpus and CLI contracts for structural generation."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kbtrial import judge, questions, render, world  # noqa: E402

# Captured by running gen at the unmodified base 44be00b, not from structural code.
LEGACY_HASHES = {
    "basic": (
        "a92ac728cfabd2ca517fec69271b748f1f172a6662850224aeaef42e0ed39598",
        "7a13543f69d01587a57a819e59d5a73cc57f3678ac3c314f5119ed8f57476731",
        "a8d18ec2ea61e81182094e9bbd5d3d0b3529678e257ed94d3a09eccf6031dfd9",
        "e648e703342a978968c9d7f15b3c8d487c0fd21a2339d2c30c410bdbd514c8d6",
    ),
    "hard": (
        "809f25f1cf924e3be8ac0dbf73d3370fb4f032d714a4ee646c5f938d1cbdcf8c",
        "fd8adedb71cd408f5124a138e5983956c7cf5a0888d7de0473f22704ea1cd086",
        "fdd16c48cb3034faa36a736c288fc0fe652af61e52145a431ce3cc8bf2f34f9b",
        "c0e50a239847f6f0a941d8788ff77f6367795918d47c9a58aec36ecf4c5d6a09",
    ),
}


def cli(*args, check=True):
    env = dict(os.environ, LC_ALL="C")
    env.pop("KBT_JUDGE_CMD", None)
    return subprocess.run([sys.executable, "-m", "kbtrial", *map(str, args)], cwd=ROOT, env=env,
                          check=check, capture_output=True, text=True)


def gen(out, mode="structural", *extra, check=True):
    return cli("gen", "--out", out, "--difficulty", mode, "--seed", 2, "--weeks", 12, "--people", 12,
               "--clients", 4, "--projects", 5, "--questions", 50, *extra, check=check)


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def source_text(corpus, source):
    path = (corpus / "sources" / f"week-{source['week']:02d}" /
            f"{source['date']}-{source['id']}-{source['kind']}.md")
    return path.read_text(encoding="utf-8")


def corpus_files(path):
    return {f.relative_to(path): f.read_bytes() for f in path.rglob("*") if f.is_file()}


def load_meta(path):
    return json.loads((path / "world.json").read_text(encoding="utf-8"))


class LegacyCorpusTest(unittest.TestCase):
    def test_existing_modes_keep_their_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for mode, expected in LEGACY_HASHES.items():
                with self.subTest(mode=mode):
                    out = Path(tmp) / mode
                    gen(out, mode)
                    hashes = [hashlib.sha256((out / name).read_bytes()).hexdigest()
                              for name in ("ledger.jsonl", "questions.jsonl", "world.json")]
                    digest = hashlib.sha256()
                    for path in sorted((out / "sources").rglob("*.md")):
                        digest.update(path.relative_to(out).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
                    self.assertEqual((*hashes, digest.hexdigest()), expected)
                    self.assertFalse((out / "rates.json").exists())


class StructuralCorpusTest(unittest.TestCase):
    def test_scenes_record_and_render_split_fact_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus)
            meta = load_meta(corpus)
            ledger = {f["id"]: f for f in rows(corpus / "ledger.jsonl")}
            self.assertEqual(set(meta["scenes"]), {s["id"] for s in meta["sources"]})
            charter_dates = {s["project"]: s["date"] for s in meta["sources"] if s["kind"] == "doc"}
            owners = [f for f in ledger.values() if f["attribute"] == "owner"]
            split = {}
            for source in meta["sources"]:
                if source["kind"] == "meeting":
                    self.assertLess(charter_dates[source["project"]], source["date"])
                elif source["kind"] in ("email", "chat"):
                    self.assertNotIn(source["people"][0], source["people"][1:])
                sid = source["id"]
                turns = meta["scenes"][sid]
                text = source_text(corpus, source)
                spoken = [(speaker, utterance) for speaker, utterance in
                          re.findall(r"^(?:\[\d+:\d+\] )?([^:\n]+): (.+)$", text, re.M)
                          if speaker in source["people"]]
                self.assertEqual([speaker for speaker, _ in spoken], [t["speaker"] for t in turns], sid)
                self.assertTrue(spoken, sid)
                self.assertEqual({fid for t in turns for fid in t["fact_ids"]}, set(source["facts"]))
                for i, t in enumerate(turns):
                    if t["kind"] != "decision":
                        continue
                    proposal_index = t["referents"]["turn"]
                    self.assertLess(proposal_index, i)
                    proposal = turns[proposal_index]
                    self.assertEqual(proposal["kind"], "proposal")
                    topic_index = proposal["referents"]["turn"]
                    self.assertLess(topic_index, proposal_index)
                    topic = turns[topic_index]
                    self.assertEqual(topic["kind"], "topic")
                    self.assertEqual(t["fact_ids"], proposal["fact_ids"])
                    self.assertEqual(t["fact_ids"], topic["fact_ids"])
                    self.assertEqual(t["speaker"], topic["speaker"])
                    self.assertNotEqual(t["speaker"], proposal["speaker"])
                    (fid,) = t["fact_ids"]
                    fact = ledger[fid]
                    project = fact["subject"].removeprefix("project:")
                    self.assertEqual(fact["source"], sid)
                    self.assertEqual(fact["attribute"], "go_live")
                    self.assertEqual(topic["referents"]["subject"], fact["subject"])
                    owner = max((f for f in owners if f["subject"] == fact["subject"] and f["date"] <= fact["date"]),
                                key=lambda f: (f["date"], f["id"]))
                    self.assertEqual(t["speaker"], owner["value"])
                    self.assertIn(f"when {project} goes live", spoken[topic_index][1])
                    earlier, later = re.findall(r"\d{4}-\d{2}-\d{2}", spoken[proposal_index][1])
                    self.assertLess(earlier, later)
                    choice = re.search(r"\b(earlier|later) one\b", spoken[i][1])[1]
                    chosen, rejected = (earlier, later) if choice == "earlier" else (later, earlier)
                    self.assertEqual(chosen, fact["value"])
                    self.assertFalse(any(project in sentence and chosen in sentence
                                         for sentence in re.split(r"(?<=[.!?])\s+|\n", text)))
                    self.assertNotIn(rejected, [f["value"] for f in ledger.values() if f["source"] == sid])
                    split[(sid, chosen)] = rejected, fact["week"]

            self.assertTrue(split)
            split_questions = [(q, split[(sid, q.gold)]) for q in questions.load(corpus / "questions.jsonl")
                               for sid in q.gold_sources if (sid, q.gold) in split]
            self.assertTrue(split_questions, "the corpus must ask at least one ledger-backed split-fact question")
            for q, (rejected, week) in split_questions:
                self.assertLessEqual(week, q.checkpoint)
                self.assertTrue(judge.rule_correct(q, {"answer": q.gold}))
                self.assertFalse(judge.rule_correct(q, {"answer": rejected}))

    def test_closures_match_earlier_open_items_without_guessing_an_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--weeks", 24, "--people", 6, "--projects", 3)
            meta = load_meta(corpus)
            ledger = {f["id"]: f for f in rows(corpus / "ledger.jsonl")}
            descriptions = {f["subject"]: f["value"] for f in ledger.values() if f["attribute"] == "item"}
            open_items = {}
            implicit = ambiguous = 0
            for src in sorted(meta["sources"], key=lambda s: (s["date"], s["id"])):
                source_facts = [ledger[fid] for fid in src["facts"]]
                states = [f for f in source_facts if f["attribute"] == "state"]
                done = [f for f in states if f["value"] == "done"]
                opened = [f for f in states if f["value"] == "open"]
                text = source_text(corpus, src)
                implicit_text = re.findall(r"^.*?: The action for (.+) is complete\.$", text, re.M)
                explicit_ids = set(re.findall(r"\bAction item (A\d+) is done\.", text))
                self.assertEqual(len(done), len(explicit_ids) + len(implicit_text), src["id"])
                for f in done:
                    subj = f["subject"]
                    self.assertIn(subj, open_items, f"{subj} closed before opening")
                    project, opened_in = open_items[subj]
                    self.assertNotEqual(opened_in, src["id"])
                    self.assertEqual(project, src["project"])
                    self.assertEqual(ledger[f["supersedes"]]["source"], opened_in)
                    matches = [other for other, (pr, _) in open_items.items()
                               if pr == project and descriptions[other] == descriptions[subj]]
                    matches.extend(other["subject"] for other in opened
                                   if descriptions[other["subject"]] == descriptions[subj])
                    action_id = subj.removeprefix("action:")
                    if action_id in explicit_ids:
                        ambiguous += len(matches) > 1
                    else:
                        implicit += 1
                        self.assertEqual(matches, [subj], f"id-less closure was ambiguous in {src['id']}")
                        self.assertIn(descriptions[subj], implicit_text)
                        self.assertNotRegex(text, rf"\b{action_id}\b")
                for f in done:
                    del open_items[f["subject"]]
                for f in opened:
                    open_items[f["subject"]] = src["project"], src["id"]

            self.assertGreater(implicit, 0, "fixture should exercise closures without ids")
            self.assertGreater(ambiguous, 0, "fixture should exercise collisions requiring ids")

    def test_reopening_the_same_task_in_a_meeting_requires_a_closure_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            cli("gen", "--difficulty", "structural", "--seed", 3, "--out", corpus)
            source = next(s for s in load_meta(corpus)["sources"] if s["id"] == "S0068")
            text = source_text(corpus, source)
            self.assertIn("Action item A032: Hanna Quast to review the contract", text)
            self.assertIn("Action item A006 is done.", text)

    def test_saved_rates_regenerate_the_same_corpus_and_change_splits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"split_facts": 1}', encoding="utf-8")
            corpus, regenerated, minimal = (root / name for name in ("all", "again", "minimal"))
            gen(corpus, "structural", "--rates", rates)
            saved = corpus / "rates.json"
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), {"split_facts": 1})
            gen(regenerated, "structural", "--rates", saved)
            self.assertEqual(corpus_files(corpus), corpus_files(regenerated))

            loaded = world.World.load(corpus)
            gen(regenerated, "structural", "--force", "--rates", regenerated / "rates.json")
            loaded.save(root / "loaded")
            render.render_all(loaded, root / "loaded")
            self.assertEqual(corpus_files(root / "loaded"),
                             {p: b for p, b in corpus_files(regenerated).items() if p.name != "questions.jsonl"})
            self.assertEqual(corpus_files(corpus), corpus_files(regenerated))

            rates.write_text('{"split_facts": 1e-12}', encoding="utf-8")
            gen(minimal, "structural", "--rates", rates)
            ledger = rows(corpus / "ledger.jsonl")
            self.assertEqual(ledger, rows(minimal / "ledger.jsonl"))
            split_ids = {fid for turns in load_meta(corpus)["scenes"].values() for t in turns
                         if t["kind"] == "decision" for fid in t["fact_ids"]}
            self.assertEqual(split_ids, {f["id"] for f in ledger if f["attribute"] == "go_live"})
            self.assertEqual(sum(t["kind"] == "decision" for turns in load_meta(minimal)["scenes"].values()
                                 for t in turns), 1)

    def test_future_changes_do_not_disqualify_a_single_at_the_checkpoint(self):
        facts = [
            world.Fact("F1", 1, "2026-01-05", "person:Anna Brandt", "location", "Berlin", "S1"),
            world.Fact("F2", 5, "2026-02-02", "person:Anna Brandt", "location", "Munich", "S2"),
            world.Fact("F3", 5, "2026-02-03", "person:Anna Brandt", "location", "Hamburg", "S3"),
        ]
        w = world.World(seed=1, weeks=5, people={"Anna Brandt": {}}, clients={}, projects={},
                        facts=facts, sources=[], never_stated=[], difficulty="structural")
        singles = [q for q in questions.generate(w, checkpoints=(4, 5)) if q.type == "single"]
        self.assertEqual([(q.checkpoint, q.gold, q.gold_sources) for q in singles], [(4, "Berlin", ["S1"])])

    def test_positive_rate_can_split_the_only_go_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"split_facts": 1e-12}', encoding="utf-8")
            corpus = root / "tiny"
            gen(corpus, "structural", "--weeks", 1, "--projects", 1, "--questions", 12, "--rates", rates)
            (go_live,) = [f for f in rows(corpus / "ledger.jsonl") if f["attribute"] == "go_live"]
            turns = load_meta(corpus)["scenes"][go_live["source"]]
            self.assertEqual([t["kind"] for t in turns if go_live["id"] in t["fact_ids"]],
                             ["topic", "proposal", "decision"])
            self.assertTrue(any(q.gold == go_live["value"] and go_live["source"] in q.gold_sources
                                for q in questions.load(corpus / "questions.jsonl")))

    def test_rejected_date_counts_even_when_it_is_not_a_ledger_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--weeks", 1, "--projects", 1, "--questions", 12)
            q = next(q for q in questions.load(corpus / "questions.jsonl")
                     if q.type == "single" and q.gold == "2026-07-24")
            self.assertNotIn("2026-07-17", {f["value"] for f in rows(corpus / "ledger.jsonl")})
            for other in ("2026-07-17", "17 July 2026"):
                with self.subTest(other=other):
                    hedge = {"answer": f"{other}, or possibly 2026-07-24"}
                    self.assertFalse(judge.rule_correct(q, hedge))
                    self.assertTrue(judge.multi_value(q, hedge))
                    resolved = {"answer": f"2026-07-24 (not {other})"}
                    self.assertTrue(judge.rule_correct(q, resolved))
                    self.assertTrue(judge.multi_value(q, resolved))
            self.assertFalse(judge.multi_value(q, {"answer": "2026-07-24"}))

    def test_split_date_in_the_middle_of_history_is_asked_and_rejected_options_compete(self):
        dates = ["2026-07-24", "2026-08-14", "2026-09-04"]
        facts = [world.Fact(f"F{i}", i, f"2026-01-{i * 7:02}", "project:billing", "go_live",
                            date, f"S{i}", aliases=[alias])
                 for i, (date, alias) in enumerate(zip(dates, ("24 July 2026", "14 August 2026", "4 September 2026")), 1)]
        scenes = {"S2": [world.Turn("Anna", "proposal", ["F2"], options=["2026-08-07", dates[1]])]}
        w = world.World(seed=1, weeks=4, people={}, clients={}, projects={}, facts=facts,
                        sources=[], never_stated=[], difficulty="structural", scenes=scenes)
        qs = questions.generate(w, checkpoints=(4,))
        temporal = next(q for q in qs if q.type == "temporal")
        self.assertEqual((temporal.gold, temporal.gold_sources), (dates[1], ["S2"]))
        scenes["S1"] = [world.Turn("Anna", "proposal", ["F1"], options=["2026-07-17", dates[0]])]
        scenes["S3"] = [world.Turn("Anna", "proposal", ["F3"], options=[dates[1], dates[2]])]
        qs = questions.generate(w, checkpoints=(4,))
        for kind in ("temporal", "update"):
            q = next(q for q in qs if q.type == kind)
            for other in ("2026-07-17", "17 July 2026", "2026-08-07", "7 August 2026"):
                hedge = {"answer": f"{other}, or possibly {q.gold}"}
                self.assertFalse(judge.rule_correct(q, hedge))
                self.assertTrue(judge.multi_value(q, hedge))
            for correct in [q.gold] + q.aliases:
                self.assertFalse(judge.multi_value(q, {"answer": correct}))

    def test_loading_refuses_invalid_saved_rates(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus)
            for invalid in (None, {"unknown": 1}, {"split_facts": 0}, {"split_facts": 2}):
                with self.subTest(rates=invalid):
                    (corpus / "rates.json").write_text(json.dumps(invalid), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        world.World.load(corpus)

    def test_invalid_rates_do_not_replace_existing_corpus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            corpus = root / "corpus"
            gen(corpus)
            original = corpus_files(corpus)
            for content, message in (
                ("null", "JSON object"),
                ('{"unknown": 0.1}', "unknown feature rate"),
                ('{"split_facts": true}', "must be a number"),
                ('{"split_facts": NaN}', "must be a number"),
                ('{"split_facts": 0}', "greater than 0"),
                ('{"split_facts": 1.1}', "at most 1"),
            ):
                with self.subTest(content=content):
                    rates.write_text(content, encoding="utf-8")
                    failed = gen(corpus, "structural", "--force", "--rates", rates, check=False)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertIn(message, failed.stderr)
                    self.assertEqual(corpus_files(corpus), original)
            rates.write_text("{}", encoding="utf-8")
            failed = gen(root / "legacy", "basic", "--rates", rates, check=False)
            self.assertIn("feature rates require structural mode", failed.stderr)
            self.assertFalse((root / "legacy").exists())

    def test_structural_corpus_completes_fake_agent_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus, run_dir, report_file = root / "corpus", root / "run", root / "report.md"
            gen(corpus, "structural", "--weeks", 4, "--questions", 24)
            qfile = corpus / "questions.jsonl"
            cli("build", "--corpus", corpus, "--arm", "R0", "--harness", "fake", "--run-dir", run_dir,
                "--checkpoints", 4)
            for cmd in ("ask", "judge", "audit"):
                cli(cmd, "--run-dir", run_dir, "--questions", qfile, "--harness", "fake")
            cli("health", "--run-dir", run_dir, "--ledger", corpus / "ledger.jsonl")
            cli("report", run_dir, "--out", report_file)

            answered = rows(run_dir / "judged-fake.jsonl")
            self.assertEqual({q["id"] for q in rows(qfile)}, {r["qid"] for r in answered})
            self.assertTrue(all(r["parsed"] and not r["error"] and r["correct_llm"] is None for r in answered))
            checked = rows(run_dir / "audit-fake.jsonl")
            self.assertTrue(checked)
            self.assertLessEqual({r["qid"] for r in checked}, {r["qid"] for r in answered})
            (health,) = rows(run_dir / "health.jsonl")
            self.assertEqual(health["week"], 4)
            self.assertGreater(health["fact_recall_all"], 0)
            report = report_file.read_text(encoding="utf-8")
            self.assertIn("Accuracy by arm", report)
            self.assertIn("| R0 |", report)
