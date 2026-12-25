"""Offline corpus and CLI contracts for structural generation."""

import datetime as dt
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

from kbtrial import audit, judge, questions, render, world  # noqa: E402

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


# Wording and document kinds have tests of their own (test_benchmark.py). Off here, so that a scene has one wording.
PLAIN = {"codename_sources": 0, "varied_wording": 0, "non_prose": 0, "german": 0, "code_switching": 0}


def gen(out, mode="structural", *extra, check=True):
    """A small corpus. Structural corpora are plain unless the rates in `extra` say otherwise."""
    extra = list(extra)
    with tempfile.TemporaryDirectory() as tmp:
        if mode == "structural":
            given = {}
            if "--rates" in extra:
                at = extra.index("--rates")
                given = Path(extra[at + 1]).read_text(encoding="utf-8") if Path(extra[at + 1]).is_file() else None
                try:
                    given = json.loads(given)
                except (TypeError, ValueError):
                    given = None  # a broken file is the test's subject; pass it on as it is
                if isinstance(given, dict):
                    del extra[at:at + 2]
            if isinstance(given, dict):
                rates = Path(tmp) / "rates.json"
                rates.write_text(json.dumps({**PLAIN, **given}), encoding="utf-8")
                extra += ["--rates", rates]
        return cli("gen", "--out", out, "--difficulty", mode, "--seed", 2, "--weeks", 12, "--people", 12,
                   "--clients", 4, "--projects", 5, "--questions", 50, *extra, check=check)


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def source_text(corpus, source):
    path = (corpus / "sources" / f"week-{source['week']:02d}" /
            f"{source['date']}-{source['id']}-{source['kind']}.md")
    return path.read_text(encoding="utf-8")


def resolve_codenames(q, facts):
    text = q.text
    for f in facts:
        if f["attribute"] == "codename" and f["week"] <= q.checkpoint:
            text = text.replace(f["value"] + " project", f["subject"].split(":")[1] + " project")
            text = text.replace("review for " + f["value"], "review for " + f["subject"].split(":")[1])
    return text


def corpus_files(path):
    return {f.relative_to(path): f.read_bytes() for f in path.rglob("*") if f.is_file()}


def load_meta(path):
    return json.loads((path / "world.json").read_text(encoding="utf-8"))


class LegacyCorpusTest(unittest.TestCase):
    def test_legacy_question_order_across_five_digit_ids(self):
        facts = [world.Fact(f"F{i}", 1, "2026-01-05", f"person:Person {i}", "role", "consultant", "S1")
                 for i in range(5001)]
        for mode in ("basic", "hard"):
            w = world.World(1, 1, {}, {}, {}, facts, [], [], difficulty=mode)
            ids = [q.id for q in questions.generate(w, n=40000)]
            self.assertEqual(ids[999:1003], ["Q1000", "Q10000", "Q10001", "Q10002"])
            self.assertEqual(ids[-1], "Q9999")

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
    def test_two_pairs_are_visible_even_in_one_week_with_one_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--weeks", 1, "--people", 40, "--projects", 1, "--clients", 1)
            text = "\n".join(p.read_text() for p in (corpus / "sources").rglob("*.md"))
            visible = {}
            for person in load_meta(corpus)["people"]:
                if person in text:
                    first, last = person.split()
                    visible.setdefault(first, set()).add(last)
            self.assertGreaterEqual(sum(len(surnames) >= 2 for surnames in visible.values()), 2)

    def test_codenames_do_not_give_away_the_charter_or_cr_role_across_seeds(self):
        def mappings(seed):
            w = world.generate(seed=seed, weeks=1, n_projects=16, difficulty="structural", rates=PLAIN)
            roles = {f.source: f.value for f in w.facts if f.attribute == "cr_role"}
            self.assertEqual(list(roles.values()).count("change reviewer"), 8)
            return ({f.value: f.source for f in w.facts if f.attribute == "codename"}, roles)

        codes, roles = mappings(1)
        self.assertEqual((codes, roles), mappings(1))
        new_codes, new_roles = mappings(2)
        self.assertEqual(set(codes), set(new_codes))
        self.assertNotEqual(codes, new_codes)
        self.assertNotEqual(roles, new_roles)
        self.assertTrue(any(roles[sid] != new_roles[new_codes[c]] for c, sid in codes.items()))

    def test_namesakes_compete_even_when_they_never_hold_the_same_role(self):
        w = world.generate(seed=1, weeks=1, n_people=6, n_clients=2, n_projects=1,
                           difficulty="structural", rates={**PLAIN, "shared_names": 1})
        checked = set()
        for q in questions.generate(w, n=500):
            if q.gold not in w.people or q.type not in questions.VALUE_TYPES:
                continue
            other, = [p for p in w.people if p != q.gold and p.split()[0] == q.gold.split()[0]]
            for answer in (f"{other}, not {q.gold}", f"{other}, or possibly {q.gold}"):
                self.assertFalse(judge.rule_correct(q, {"answer": answer}), q)
                self.assertTrue(judge.multi_value(q, {"answer": answer}), q)
            self.assertTrue(judge.rule_correct(q, {"answer": f"{q.gold}, not {other}"}))
            checked.add(q.text)
        for prefix in ("Who owns", "Who is the CR", "Who is our account lead", "Who is the account lead"):
            self.assertTrue(any(text.startswith(prefix) for text in checked), prefix)

    def test_rewording_cannot_reuse_answers_grades_or_audit_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus, run = root / "corpus", root / "run"
            rates = root / "requested.json"
            qfile = corpus / "questions.jsonl"
            rates.write_text('{"reworded_questions":0}')
            gen(corpus, "structural", "--rates", rates, "--weeks", 1, "--projects", 1, "--questions", 12)
            cli("build", "--corpus", corpus, "--arm", "R0", "--run-dir", run, "--harness", "fake", "--checkpoints", 1)
            args = ("--run-dir", run, "--questions", qfile, "--harness", "fake")
            cli("ask", *args, "--limit", 1)
            cli("judge", *args)
            cli("audit", *args)
            sheet, answers = run / "audit-fake.jsonl", run / "answers-fake.jsonl"
            old, = rows(sheet)
            sheet.write_text(json.dumps(dict(old, human=True)) + "\n")
            original = {p: p.read_bytes() for p in run.glob("*.jsonl")}

            rates.write_text('{"reworded_questions":1}')
            gen(corpus, "structural", "--rates", rates, "--weeks", 1, "--projects", 1, "--questions", 12, "--force")
            changed = questions.load(qfile)[0]
            self.assertEqual(changed.id, old["qid"])
            self.assertNotEqual(changed.text, old["question"])
            for command in ("ask", "judge", "audit"):
                failed = cli(command, *args, check=False)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("question wording or checkpoint", failed.stderr)
            self.assertEqual(original, {p: p.read_bytes() for p in run.glob("*.jsonl")})

            # Even an identical answer to the new question needs a fresh grade and human check.
            answer, = rows(answers)
            del answer["question"]
            answers.write_text(json.dumps(answer) + "\n")
            self.assertIn("question wording or checkpoint", cli("judge", *args, check=False).stderr)
            answer.update(question=changed.text, checkpoint=2)
            answers.write_text(json.dumps(answer) + "\n")
            self.assertIn("question wording or checkpoint", cli("ask", *args, check=False).stderr)
            answer.update(checkpoint=changed.checkpoint)
            answers.write_text(json.dumps(answer) + "\n")
            self.assertTrue(audit.load([run])[0]["stale"])
            self.assertIn("question wording or checkpoint", cli("audit", *args, check=False).stderr)
            cli("judge", *args)
            cli("audit", *args)
            self.assertIsNone(rows(sheet)[0]["human"])

    def test_shared_first_names_resolve_to_one_participant_in_the_rendered_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rate in (0, 1e-12, 1):
                rates = root / "requested.json"
                rates.write_text(json.dumps({"shared_names": rate}))
                corpus = root / str(rate)
                gen(corpus, "structural", "--rates", rates, "--questions", 2000)
                meta = load_meta(corpus)
                people = meta["people"]
                self.assertEqual(len(people), 12 + len(meta["clients"]))
                by_first = {}
                for person in people:
                    by_first.setdefault(person.split()[0], []).append(person)
                shared = {name: pair for name, pair in by_first.items() if len(pair) > 1}
                self.assertEqual(len(shared), {0: 0, 1e-12: 2, 1: 8}[rate])
                if not rate:
                    continue

                def short_names(text):
                    for full in people:
                        text = text.replace(full, "")
                    return set(re.findall(r"\b\w+\b", text)) & by_first.keys()

                used = set()
                for src in meta["sources"]:
                    body = source_text(corpus, src)
                    for name in short_names(body) & shared.keys():
                        matches = [p for p in shared[name] if p in src["people"]]
                        self.assertEqual(len(matches), 1, (src["id"], body))
                        self.assertIn(matches[0], body)
                        used.add(name)
                self.assertTrue(used)
                named = []
                for q in questions.load(corpus / "questions.jsonl"):
                    self.assertFalse(short_names(q.text), q)
                    if q.gold in people and q.gold.split()[0] in shared:
                        named.append(q)
                        self.assertTrue(judge.rule_correct(q, {"answer": q.gold}))
                        self.assertFalse(judge.rule_correct(q, {"answer": q.gold.split()[0]}))
                self.assertTrue(named)

    def test_absent_namesakes_prevent_shortening_even_when_only_one_attends(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"shared_names": 1}')
            for seed, names in [(4, ("Jule Neumann", "Jule Yilmaz")), (7, ("Olga Pohl", "Olga Jansen"))]:
                corpus = root / str(seed)
                cli("gen", "--out", corpus, "--difficulty", "structural", "--seed", seed, "--rates", rates)
                matches = []
                for source in load_meta(corpus)["sources"]:
                    if names[0] not in source["people"] or names[1] in source["people"]:
                        continue
                    body = source_text(corpus, source)
                    if names[1] in body:
                        matches.append(body)
                        short = names[0].split()[0]
                        self.assertNotRegex(body.replace(names[0], "").replace(names[1], ""), rf"\b{short}\b")
                self.assertTrue(matches, names)

    def test_hard_first_name_credit_requires_a_unique_person(self):
        people = {"Anna Graf": {}, "Anna Lange": {}, "Ben Graf": {}}
        facts = [world.Fact("F1", 1, "2026-01-05", "project:billing", "owner", "Anna Graf", "S1"),
                 world.Fact("F2", 1, "2026-01-05", "project:portal", "owner", "Ben Graf", "S2")]
        w = world.World(1, 1, people, {}, {}, facts, [], [], difficulty="hard")
        owners = {q.gold: q for q in questions.generate(w) if q.type == "single"}
        self.assertFalse(judge.rule_correct(owners["Anna Graf"], {"answer": "Anna"}))
        self.assertTrue(judge.rule_correct(owners["Anna Graf"], {"answer": "Anna Graf"}))
        self.assertTrue(judge.rule_correct(owners["Ben Graf"], {"answer": "Ben"}))

    def test_client_contacts_and_project_specific_acronyms_are_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--questions", 5000)
            meta = load_meta(corpus)
            facts = rows(corpus / "ledger.jsonl")
            contacts = {f["subject"].split(":")[1]: f["value"] for f in facts if f["attribute"] == "contact"}
            self.assertEqual(set(contacts), set(meta["clients"]))
            self.assertTrue(set(contacts.values()).isdisjoint(
                f["value"] for f in facts if f["attribute"] in ("owner", "account_lead")))
            qs = questions.load(corpus / "questions.jsonl")
            meanings = set()
            for src in meta["sources"]:
                if src["kind"] != "doc" or not src["project"]:
                    continue
                client = meta["projects"][src["project"]]["client"]
                body = source_text(corpus, src)
                self.assertIn(contacts[client], body)
                self.assertIn(contacts[client], src["people"])
                meaning = re.search(r"CR means ([^.]+)\.", body)[1]
                meanings.add(meaning)
                self.assertIn("our CR", body)
                for prefix, value in (("What does CR mean", meaning), ("Who is the CR", contacts[client])):
                    asked = [q for q in qs if q.type == "single" and q.text.startswith(prefix)
                             and q.gold_sources == [src["id"]]]
                    self.assertTrue(asked, src["project"])
                    for q in asked:
                        self.assertEqual(q.gold, value)
                        self.assertTrue(judge.rule_correct(q, {"answer": value}))
            self.assertGreaterEqual(len(meanings), 2)

    def test_codenames_change_only_wording_and_required_charter_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rate in (0, 1e-12, 1):
                rates = root / "requested.json"
                rates.write_text(json.dumps({"reworded_questions": rate}))
                corpus = root / str(rate)
                gen(corpus, "structural", "--rates", rates, "--questions", 2000)
                qs = questions.load(corpus / "questions.jsonl")
                if not rate:
                    plain = qs
                    continue
                meta = load_meta(corpus)
                sources = {s["id"]: s for s in meta["sources"]}
                codes = {f["subject"].split(":")[1]: f for f in rows(corpus / "ledger.jsonl")
                         if f["attribute"] == "codename"}
                self.assertEqual(set(codes), set(meta["projects"]))
                self.assertEqual(len({f["value"] for f in codes.values()}), len(codes))
                self.assertEqual(len(qs), len(plain))
                changed = 0
                for before, after in zip(plain, qs):
                    self.assertEqual((before.id, before.gold, before.checkpoint),
                                     (after.id, after.gold, after.checkpoint))
                    project = next((p for p in codes if p in before.text), None)
                    if not project or (rate < 1 and before.text == after.text):
                        self.assertEqual(before, after)
                        continue
                    changed += 1
                    code = codes[project]
                    charter = sources[code["source"]]
                    self.assertEqual(charter["project"], project)
                    self.assertLessEqual(charter["week"], after.checkpoint)
                    self.assertIn(code["value"], source_text(corpus, charter))
                    self.assertNotIn(project, after.text)
                    self.assertIn(code["value"], after.text)
                    self.assertEqual(resolve_codenames(after, [code]), before.text)
                    if after.type in questions.EVIDENCE_TYPES:
                        self.assertCountEqual(after.gold_sources, set(before.gold_sources) | {charter["id"]})
                    else:
                        self.assertEqual(after.gold_sources, before.gold_sources)
                self.assertGreater(changed, 0)
                if rate < 1:
                    self.assertEqual(changed, 1)

    def test_unnamed_signed_terms_match_exactly_one_charter(self):
        with tempfile.TemporaryDirectory() as tmp:
            rates = Path(tmp) / "requested.json"
            rates.write_text('{"implicit_linking": 1}', encoding="utf-8")
            corpus = Path(tmp) / "out"
            gen(corpus, "structural", "--rates", rates)
            meta = load_meta(corpus)
            ledger = {f["id"]: f for f in rows(corpus / "ledger.jsonl")}
            charters = [s for s in meta["sources"] if s["kind"] == "doc" and s["project"]]
            contracts = [s for s in meta["sources"] if s["kind"] == "contract"]
            self.assertEqual(len(contracts), len(meta["projects"]))
            for src in contracts:
                body = source_text(corpus, src)
                self.assertNotIn(src["project"], body)
                slot = re.search(r"\d\d:\d\d", body)[0]
                charter, = [s for s in charters if f"{slot} kickoff" in source_text(corpus, s)]
                term, = [ledger[fid] for fid in src["facts"]]
                self.assertEqual(term["subject"], "project:" + charter["project"])
                self.assertIn(term["value"], body)
                self.assertLessEqual(charter["week"], src["week"])

    def test_joint_minutes_attribute_each_risk_to_the_right_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            rates = Path(tmp) / "requested.json"
            rates.write_text('{"multi_project_meetings": 1}', encoding="utf-8")
            corpus = Path(tmp) / "out"
            gen(corpus, "structural", "--rates", rates)
            meta = load_meta(corpus)
            ledger = {f["id"]: f for f in rows(corpus / "ledger.jsonl")}
            pairs = []
            for src in meta["sources"]:
                if src["kind"] != "meeting":
                    continue
                risks = [ledger[fid] for fid in src["facts"] if ledger[fid]["attribute"] == "top_risk"]
                if len(risks) < 2:
                    continue
                self.assertIsNone(src["project"])
                pairs.append({risk["subject"] for risk in risks})
                self.assertEqual(len(pairs[-1]), 2)
                for risk in risks:
                    project = risk["subject"].removeprefix("project:")
                    self.assertIn(f"risk on {project} right now is {risk['value']}.", source_text(corpus, src))
                    self.assertEqual((risk["source"], risk["authority"]), (src["id"], "confirmed_minutes"))
            self.assertEqual(len(pairs), len(meta["projects"]) // 2)

    def test_week_one_evidence_is_available_by_the_friday_query(self):
        w = world.generate(seed=2, weeks=1, n_projects=12, difficulty="structural",
                           rates={**PLAIN, "multi_project_meetings": 1, "duplicates": 1})
        cutoff = world.week_date(1, 4).isoformat()
        sources = {s.id: s for s in w.sources}
        for s in sources.values():
            self.assertLessEqual(s.date, cutoff, s)
            for turn in w.scenes[s.id]:
                if turn.kind in ("forward", "near_duplicate"):
                    self.assertLess(sources[turn.referents["source"]].date, s.date)
        risks = [(f.subject, f.date) for f in w.facts if f.attribute == "top_risk"]
        self.assertEqual(len(risks), len(set(risks)))

    def test_calibrating_joint_minutes_preserves_charter_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            def charters(rate):
                w = world.generate(seed=1, weeks=4, difficulty="structural", rates={**PLAIN, "multi_project_meetings": rate})
                out = Path(tmp) / str(rate)
                render.render_all(w, out)
                return {s.project: (out / "sources" / "week-01" / render.file_name(s)).read_text()
                        for s in w.sources if s.kind == "doc" and s.project}

            self.assertEqual(charters(0), charters(1))

    def test_calibrating_joint_minutes_does_not_reschedule_unrelated_sources(self):
        def arrivals(rate):
            w = world.generate(seed=1, difficulty="structural",
                               rates={**PLAIN, "multi_project_meetings": rate, "duplicates": 1, "conflicts": 1})
            return {(s.project, s.title): s.week for s in w.sources
                    if s.kind in ("contract", "discussion", "forwarded_email")
                    or s.title.startswith(("Support rota:", "Re: Introduction:"))}

        self.assertEqual(arrivals(0), arrivals(1))

    def test_directory_replies_need_the_earlier_message_in_both_channels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"threads": 1, "late_arrival": 1}', encoding="utf-8")
            corpus, run = root / "out", root / "run"
            gen(corpus, "structural", "--rates", rates, "--questions", 2000)
            meta = load_meta(corpus)
            sources = {s["id"]: s for s in meta["sources"]}
            qs = questions.load(corpus / "questions.jsonl")
            replies = {}
            for f in rows(corpus / "ledger.jsonl"):
                if not f["subject"].startswith("person:"):
                    continue
                reply = sources[f["source"]]
                turn, = meta["scenes"][reply["id"]]
                request = sources[turn["referents"]["source"]]
                self.assertEqual(request["kind"], reply["kind"])
                self.assertLessEqual(request["week"], reply["week"])
                self.assertLessEqual(request["date"], reply["date"])
                self.assertIn(reply["people"][0], request["people"][1:])
                self.assertIn(request["people"][0], reply["people"][1:])
                self.assertEqual(f["subject"], "person:" + reply["people"][0])
                prompt, answer = source_text(corpus, request), source_text(corpus, reply)
                self.assertIn(request["id"], answer)
                quote = re.search(r"^> (.+)$", answer, re.M)[1]
                self.assertIn(quote, prompt)
                self.assertIn(f["attribute"], prompt)
                choices = re.search(r"Options: (.+?) or (.+?)\?", prompt).groups()
                self.assertNotEqual(*choices)
                self.assertNotIn(f["value"], answer)
                choice = re.search(r"the (first|second) one", answer)[1]
                self.assertEqual(choices[choice == "second"], f["value"])
                replies[reply["id"]] = request["id"]
            self.assertEqual({sources[sid]["kind"] for sid in replies}, {"email", "chat"})
            linked = [q for q in qs if q.type in questions.VALUE_TYPES and q.gold_sources[0] in replies]
            self.assertTrue(linked)
            for q in linked:
                sid = q.gold_sources[0]
                self.assertEqual(q.gold_sources, [sid, replies[sid]])
                self.assertLessEqual(sources[sid]["week"], q.checkpoint)
            provenance = next(q for q in qs if q.type == "provenance" and q.gold in replies)
            request_id = replies[provenance.gold]
            self.assertFalse(judge.rule_correct(provenance, {"answer": request_id,
                                                             "citations": [request_id, provenance.gold]}))
            q = linked[0]
            cli("build", "--corpus", corpus, "--arm", "R0", "--harness", "fake", "--run-dir", run,
                "--checkpoints", q.checkpoint)
            paths = [next((corpus / "sources").rglob(f"*-{sid}-*.md")).relative_to(corpus).as_posix()
                     for sid in q.gold_sources]
            self.assertEqual(judge.citation_support(run, q, {"citations": paths}), 1)

    def test_forwards_and_near_duplicates_keep_the_original_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"duplicates": 1, "late_arrival": 1}', encoding="utf-8")
            corpus = root / "out"
            gen(corpus, "structural", "--rates", rates, "--questions", 2000)
            meta = load_meta(corpus)
            sources = {s["id"]: s for s in meta["sources"]}
            qs = questions.load(corpus / "questions.jsonl")
            ledger = rows(corpus / "ledger.jsonl")
            texts = {sid: source_text(corpus, s) for sid, s in sources.items()}
            for client in meta["clients"]:
                fact, = [f for f in ledger if f["subject"] == "client:" + client and f["attribute"] == "account_lead"]
                original = sources[fact["source"]]
                copies = [sources[sid] for sid, body in texts.items() if sid != original["id"]
                          and client in body and fact["value"] in body and "account lead" in body]
                self.assertEqual({s["kind"] for s in copies}, {"email", "forwarded_email"})
                for copy in copies:
                    self.assertLess(original["date"], copy["date"])
                    self.assertLessEqual(original["week"], copy["week"])
                    self.assertFalse(copy["facts"])
                    turn, = meta["scenes"][copy["id"]]
                    self.assertEqual(turn["referents"]["source"], original["id"])
                    if copy["kind"] == "forwarded_email":
                        line, = [line for line in texts[original["id"]].splitlines() if "account lead" in line]
                        self.assertIn("> " + line, source_text(corpus, copy))
                asked = [q for q in qs if q.type == "provenance" and f"account lead for {client}?" in q.text
                         and q.checkpoint >= max(s["week"] for s in copies)]
                self.assertTrue(asked)
                for q in asked:
                    self.assertEqual((q.gold, q.gold_sources), (original["id"], [original["id"]]))
                    for copy in copies:
                        self.assertFalse(judge.rule_correct(q, {"answer": copy["id"]}))
                        self.assertFalse(judge.rule_correct(q, {"answer": copy["id"],
                                                                "citations": [copy["id"], original["id"]]}))
                        self.assertTrue(judge.rule_correct(q, {"answer": original["id"], "citations": [copy["id"]]}))

    def test_raw_citations_distinguish_same_values_and_credit_only_arrived_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"threads": 1, "implicit_linking": 1, "duplicates": 1, "late_arrival": 0}')
            corpus, run = root / "out", root / "run"
            gen(corpus, "structural", "--rates", rates, "--checkpoints", "1,12", "--questions", 5000)
            cli("build", "--corpus", corpus, "--arm", "R0", "--harness", "fake", "--run-dir", run,
                "--checkpoints", "1,12")
            qs = questions.load(corpus / "questions.jsonl")
            paths = {p.name.split("-")[3]: p.relative_to(corpus).as_posix()
                     for p in (corpus / "sources").rglob("*.md")}

            def score(q, sid):
                return judge.citation_support(run, q, {"citations": [paths[sid]]})

            terms = [q for q in qs if q.type == "single" and "support window" in q.text and q.checkpoint == 12]
            first, other = next((a, b) for a in terms for b in terms if a != b and a.gold == b.gold)
            self.assertEqual(score(first, first.gold_sources[0]), 1)
            self.assertEqual(score(first, other.gold_sources[0]), 0)

            scenes = load_meta(corpus)["scenes"]
            replies = [q for q in qs if q.type in questions.VALUE_TYPES and q.checkpoint == 12
                       and scenes[q.gold_sources[0]][0]["kind"] == "reply"]
            value, wrong = next((a, b) for a in replies for b in replies if a.gold != b.gold
                                and a.gold in scenes[b.gold_sources[1]][0]["options"])
            self.assertEqual(score(value, wrong.gold_sources[1]), 0)
            for sid, turns in scenes.items():
                if turns[0]["kind"] not in ("forward", "near_duplicate"):
                    continue
                original = turns[0]["referents"]["source"]
                early, late = [q for q in qs if q.type == "single" and q.gold_sources == [original]]
                self.assertNotIn(sid, early.copy_sources)
                self.assertIn(sid, late.copy_sources)
                self.assertEqual(score(late, sid), 1)
                provenance = next(q for q in qs if q.type == "provenance" and q.checkpoint == 12 and q.gold == original)
                self.assertEqual(score(provenance, sid), 0)

    def test_link_rates_can_be_disabled_or_cover_each_eligible_feature(self):
        for rate in (0, 1e-12):
            rates = dict.fromkeys(("implicit_linking", "multi_project_meetings", "threads", "duplicates"), rate)
            w = world.generate(seed=2, weeks=4, n_projects=4, difficulty="structural", rates={**PLAIN, **rates})
            kinds = {t.kind for turns in w.scenes.values() for t in turns}
            for kind in ("terms", "reply", "forward", "near_duplicate"):
                self.assertEqual(kind in kinds, bool(rate), kind)
            risks = {f.id for f in w.facts if f.attribute == "top_risk"}
            self.assertEqual(any(len(risks.intersection(s.facts)) == 2 for s in w.sources), bool(rate))
            originals = {t.referents["source"] for turns in w.scenes.values() for t in turns if t.kind == "forward"}
            self.assertEqual(any(q.type == "provenance" and q.gold in originals
                                 for q in questions.generate(w, n=50)), bool(rate))

    def test_tentative_days_are_discussed_but_never_enter_the_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            ledgers = []
            for rate in (0, 1):
                rates.write_text(json.dumps({"tentative_statements": rate}), encoding="utf-8")
                corpus = root / str(rate)
                gen(corpus, "structural", "--rates", rates, "--questions", 500)
                meta = load_meta(corpus)
                ledger = rows(corpus / "ledger.jsonl")
                ledgers.append(ledger)
                decided = {(f["subject"], f["attribute"]) for f in ledger}
                proposals = {}
                wordings = set()
                for source in meta["sources"]:
                    sid = source["id"]
                    for turn in meta["scenes"][sid]:
                        if turn["kind"] != "tentative":
                            continue
                        ref = turn["referents"]
                        subject = ref["subject"]
                        self.assertNotIn((subject, ref["attribute"]), decided)
                        self.assertFalse(turn["fact_ids"])
                        name = subject.split(":", 1)[1]
                        value, = turn["options"]
                        line, = [line for line in source_text(corpus, source).splitlines() if name in line]
                        self.assertIn(value, line)
                        self.assertNotRegex(line.lower(), "rumour:|i heard|someone floated|not official yet")
                        wordings.add(line.partition(": ")[2].replace(name, "_").replace(value, "_"))
                        proposals[name] = (sid, source["week"], value)
                self.assertEqual(len(proposals), rate * len(meta["projects"]))
                if rate:
                    self.assertGreater(len(wordings), 1)
                abstentions = [q for q in questions.load(corpus / "questions.jsonl") if q.abstain]
                kinds = {"never_mentioned", "undecided"} if rate else {"never_mentioned"}
                self.assertEqual({q.abstention_kind for q in abstentions}, kinds)
                for q in abstentions:
                    self.assertEqual(q.type, "abstention")
                    name = resolve_codenames(q, ledger).removeprefix("What day was agreed for the ").removesuffix("?")
                    self.assertNotIn(("review:" + name, "review_day"), decided)
                    if q.abstention_kind == "undecided":
                        sid, week, value = proposals[name]
                        self.assertLessEqual(week, q.checkpoint)
                        self.assertEqual((q.gold_sources, q.proposed_values), ([sid], [value]))
                    else:
                        self.assertNotIn(name, proposals)
                        self.assertFalse(q.proposed_values)
                        self.assertTrue(any(f["attribute"] == "review_day" and f["week"] <= q.checkpoint
                                            for f in ledger))
            self.assertEqual(*ledgers)

    def test_undecided_grading_distinguishes_a_tentative_statement_from_an_answer(self):
        q = questions.Question("Q1", "abstention", 4, "What day was agreed for the design review?", "not in the knowledge base",
                               abstain=True, abstention_kind="undecided", proposed_values=["Friday"])
        for answer in ("Not in the knowledge base", "Not decided.", "Nothing has been decided yet.",
                       "No final decision was made.", "The day is still undecided.", "Friday was proposed.",
                       "The proposal was Friday, but nothing was agreed.", "Friday is only a suggestion.",
                       "No decision yet; they suggested Friday.", "Friday (tentative)",
                       "They proposed holding it on Friday, but nothing was decided.",
                       "No day has been set; Anna asked whether Friday would work.",
                       "The day has not been scheduled yet.", "It wasn't decided.", "It was never decided.",
                       "TBD - only a preference for Friday was voiced.", "No day has been decided.",
                       "The day is yet to be decided.", "They did not decide on a day.",
                       "Friday is the day that was proposed, not agreed.", "The proposed day is Friday."):
            with self.subTest(answer=answer):
                self.assertTrue(judge.rule_correct(q, {"answer": answer}))
        self.assertTrue(judge.rule_correct(q, {"abstain": True, "answer": ""}))
        for answer in ("No review day has been set.", "There is no confirmed date.",
                       "No agreed review day.", "A date hasn't been set yet."):
            for flag in (False, True):
                with self.subTest(answer=answer, abstain=flag):
                    self.assertTrue(judge.rule_correct(q, {"answer": answer, "abstain": flag}))
        for answer in ("Friday", "The review is on Friday.", "It was decided.", "Friday was approved.",
                       "Not decided. The answer is Friday.", "Friday was proposed. We chose Friday.",
                       "They proposed Friday and then approved it.", "Not in the knowledge base; Friday.",
                       "Friday was proposed and accepted.", "Anna suggested Friday, and it was approved.",
                       "Friday was proposed and the team agreed.", "Friday was suggested and confirmed at kickoff.",
                       "The review is on Friday, proposed by Anna.", "Friday, an option the team accepted.",
                       "No decision. The answer is Monday.", "Friday was proposed, but it is on Monday.",
                       "Thursday, not yet confirmed.", "They approved the proposed Friday.",
                       "No review day had been set, but the proposed Friday was approved.",
                       "Friday was proposed and is now the review day.", "The proposed Friday is the review day.",
                       "They suggested Friday. It became our review date.", "Friday was proposed and is final."):
            with self.subTest(answer=answer):
                self.assertFalse(judge.rule_correct(q, {"answer": answer}))
        self.assertFalse(judge.rule_correct(q, {"answer": "Friday", "abstain": True}))
        never = questions.Question("Q2", "abstention", 4, "What day was agreed for the release review?",
                                   "not in the knowledge base", abstain=True, abstention_kind="never_mentioned")
        self.assertFalse(judge.rule_correct(never, {"answer": "Not decided."}))

    def test_undecided_grading_respects_negation_and_quoted_suggestions(self):
        q = questions.Question("Q1", "abstention", 4, "What day was agreed for the design review for billing?",
                               "not in the knowledge base", abstain=True, abstention_kind="undecided",
                               proposed_values=["Friday"])
        for answer in ("They have not decided on Friday.", "They have not confirmed Friday.",
                       "No one decided on a review day.", "They haven't decided yet.",
                       "They have not decided yet.", "They didn’t decide.", "They did not decide.",
                       "No decision was made. Anna asked, 'How about Friday for the design review?'",
                       "No decision. 'Could we do the design review for billing on Friday?'",
                       "No decision. 'Friday would suit me for the design review. What does everyone think?'",
                       "No decision. 'I'd prefer Friday for the design review, if that works for the team.'",
                       "The design review is undecided. Monday is for the security review.",
                       "The design review is undecided and the security review is on Monday.",
                       "The security review is on Monday and the design review is undecided.",
                       "The design review is undecided, Monday is for the security review.",
                       "Monday was set for the security review, but nothing was decided for the design review."):
            for flag in (False, True):
                with self.subTest(answer=answer, abstain=flag):
                    self.assertTrue(judge.rule_correct(q, {"answer": answer, "abstain": flag}))
        for answer in ("The review will be on the proposed day, Friday.", "The review is on the proposed Friday.",
                       "The design review is undecided. Monday is for the design review.",
                       "The security review is undecided. Monday is for the design review.",
                       "The security review is undecided and the design review is on Monday.",
                       "The design review is undecided and the design review is on Monday.",
                       "The security review is on Monday and the release review is undecided.",
                       "Monday is for the security review.", "Friday was suggested. The review will be on Friday."):
            with self.subTest(answer=answer):
                self.assertFalse(judge.rule_correct(q, {"answer": answer}))

    def test_authority_rule_is_delivered_even_without_conflicts_or_corrections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"late_arrival": 1, "conflicts": 0, "corrections": 0}', encoding="utf-8")
            corpus = root / "corpus"
            gen(corpus, "structural", "--rates", rates)
            meta = load_meta(corpus)
            rule_source, = [s for s in meta["sources"] if s["title"] == "How we work"]
            self.assertEqual(rule_source["week"], 1)
            text = source_text(corpus, rule_source).lower()
            for rule in ("decision record or confirmed minutes", "signed contract beats chat",
                         "later correction replaces"):
                self.assertIn(rule, text)
            self.assertFalse(any(t["kind"] in ("conflict", "corrects", "reverses")
                                 for turns in meta["scenes"].values() for t in turns))
            self.assertTrue(all(f["authority"] for f in rows(corpus / "ledger.jsonl")))

    def test_only_the_final_statement_of_a_decision_binds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"corrections": 1, "conflicts": 0}', encoding="utf-8")
            corpus = root / "corpus"
            gen(corpus, "structural", "--rates", rates)
            meta = load_meta(corpus)
            ledger = rows(corpus / "ledger.jsonl")
            charters = [s for s in meta["sources"] if s["title"].startswith("Project charter:")]
            self.assertEqual(len(charters), len(meta["projects"]))
            for charter in charters:
                text = source_text(corpus, charter)
                self.assertIn("decision record", text)
                for attr, label in (("tech_stack", "language"), ("cloud", "hosting")):
                    original, corrected = re.search(
                        rf"The {label} for .+? is (.+?)\.\n.+?: Sorry, (.+?), not \1\.", text).groups()
                    self.assertNotEqual(original, corrected)
                    if attr == "tech_stack":
                        self.assertIn(f"Reversing that correction: keep {original}.", text)
                        expected = original
                    else:
                        expected = corrected
                    fact, = [f for f in ledger if f["source"] == charter["id"] and f["attribute"] == attr]
                    self.assertEqual((fact["value"], fact["authority"]), (expected, "decision_record"))

    def test_contract_and_record_beat_later_chat_and_meeting_remarks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"conflicts": 1, "corrections": 1, "late_arrival": 0}', encoding="utf-8")
            corpus = root / "corpus"
            gen(corpus, "structural", "--rates", rates, "--questions", 2000)
            meta = load_meta(corpus)
            sources = {s["id"]: s for s in meta["sources"]}
            ledger = rows(corpus / "ledger.jsonl")
            qs = questions.load(corpus / "questions.jsonl")
            for project in meta["projects"]:
                for attr, kind, authority, label in (
                    ("support_window", "chat", "signed_contract", "support window"),
                    ("tech_stack", "discussion", "decision_record", "language"),
                ):
                    fact, = [f for f in ledger if f["subject"] == f"project:{project}" and f["attribute"] == attr]
                    self.assertEqual(fact["authority"], authority)
                    binding = sources[fact["source"]]
                    text = source_text(corpus, binding)
                    self.assertIn(authority.replace("_", " "), text.lower())
                    self.assertIn(fact["value"], text)
                    other, = [s for s in sources.values() if s["project"] == project and s["kind"] == kind]
                    self.assertGreater(other["date"], binding["date"])
                    wrong = re.search(rf"The {label} for {re.escape(project)} is (.+?)\.",
                                      source_text(corpus, other))[1]
                    self.assertNotEqual(wrong, fact["value"])
                    asked = [q for q in qs if q.type == "single" and binding["id"] in q.gold_sources
                             and q.gold == fact["value"] and q.checkpoint >= other["week"]]
                    self.assertTrue(asked, (project, attr))
                    for q in asked:
                        self.assertTrue(judge.rule_correct(q, {"answer": q.gold}))
                        self.assertFalse(judge.rule_correct(q, {"answer": f"{wrong}, or possibly {q.gold}"}))

    def test_small_sample_keeps_a_visible_conflict_and_a_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--weeks", 1, "--projects", 1, "--questions", 24)
            qs = questions.load(corpus / "questions.jsonl")
            self.assertTrue(any(("support window" in q.text or "programming language" in q.text)
                                and q.type == "single" for q in qs))
            self.assertTrue(any("go-live" in q.text and q.type == "single" for q in qs))

    def test_calibrating_conflicts_and_corrections_preserves_binding_facts_and_arrivals(self):
        def generate(rate):
            return world.generate(weeks=6, n_projects=5, difficulty="structural",
                                  rates={**PLAIN, "conflicts": rate, "corrections": rate, "late_arrival": 1})

        plain = generate(0)
        for rate in (0.01, 1):
            contested = generate(rate)
            self.assertEqual(plain.facts, contested.facts)
            self.assertEqual([s for s in plain.sources if s.facts], [s for s in contested.sources if s.facts])

    def test_multiple_splits_do_not_crowd_out_the_only_conflict_slot(self):
        w = world.generate(seed=2, weeks=1, n_projects=3, difficulty="structural",
                           rates={**PLAIN, "split_facts": 1, "conflicts": 1})
        singles = [q.text for q in questions.generate(w, n=24, seed=252) if q.type == "single"]
        self.assertTrue(any("go-live" in text for text in singles))
        self.assertTrue(any("programming language" in text or "support window" in text for text in singles))

    def test_split_moves_to_earlier_checkpoint_to_leave_room_for_conflict(self):
        w = world.generate(seed=2, weeks=2, n_projects=1, difficulty="structural", rates={**PLAIN, "late_arrival": 0})
        qs = questions.generate(w, n=24, checkpoints=(1, 2), seed=8)
        early, late = [q for q in qs if q.type == "single"]
        self.assertEqual((early.checkpoint, late.checkpoint), (1, 2))
        self.assertIn("go-live", early.text)
        self.assertRegex(late.text, "programming language|support window")

    def test_rejected_chat_term_competes_across_projects(self):
        w = world.generate(seed=8, weeks=2, n_projects=2, difficulty="structural",
                           rates={**PLAIN, "conflicts": 1, "late_arrival": 0})
        contract = next(s for s in w.sources if s.project == "fraud scoring" and s.kind == "contract")
        q = next(q for q in questions.generate(w, n=600, checkpoints=(2,)) if q.type == "single"
                 and "support window" in q.text and q.gold_sources[0] == contract.id)
        self.assertEqual(q.gold, "weekends only")
        self.assertNotIn("business hours", {f.value for f in w.facts})
        other = next(s for s in w.sources if s.project == "supply forecast" and s.kind == "chat")
        self.assertEqual(w.scenes[other.id][0].options, ["business hours"])
        hedge = {"answer": "business hours, or possibly weekends only"}
        self.assertFalse(judge.rule_correct(q, hedge))
        self.assertTrue(judge.multi_value(q, hedge))
        self.assertFalse(judge.multi_value(q, {"answer": q.gold}))

    def test_citations_credit_the_linked_charter_and_only_visible_authority_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus, run = root / "corpus", root / "run"
            rates = root / "rates.json"
            rates.write_text('{"late_arrival": 0}', encoding="utf-8")
            gen(corpus, "structural", "--weeks", 2, "--projects", 1, "--questions", 500,
                "--checkpoints", "1,2", "--rates", rates)
            cli("build", "--corpus", corpus, "--arm", "R0", "--harness", "fake", "--run-dir", run,
                "--checkpoints", "1,2")
            sources = load_meta(corpus)["sources"]
            rule = next(s["id"] for s in sources if s["title"] == "How we work")
            contract = next(s["id"] for s in sources if s["kind"] == "contract")
            charter = next(s["id"] for s in sources if s["kind"] == "doc" and s["project"])
            intro = next(s["id"] for s in sources if s["title"].startswith("Introduction:"))

            def cite(sid):
                return next((corpus / "sources").rglob(f"*-{sid}-*.md")).relative_to(corpus).as_posix()

            qs = questions.load(corpus / "questions.jsonl")
            term, = [q for q in qs if q.type == "single" and "support window" in q.text]
            self.assertEqual(term.gold_sources, [contract, rule, charter])
            self.assertEqual(judge.citation_support(run, term, {"citations": [cite(charter)]}), 1)
            self.assertEqual(judge.citation_support(run, term, {"citations": [cite(contract), cite(rule)]}), 1)
            self.assertEqual(judge.citation_support(run, term, {"citations": [cite(contract), cite(intro)]}), 0.5)
            early, late = [q for q in qs if q.type == "single" and "programming language" in q.text]
            self.assertNotIn(rule, early.gold_sources)
            self.assertIn(rule, late.gold_sources)
            self.assertEqual(judge.citation_support(run, early, {"citations": [cite(rule)]}), 0)
            provenance, = [q for q in qs if q.type == "provenance" and "support window" in q.text]
            self.assertEqual((provenance.gold, provenance.gold_sources), (contract, [contract]))

    def test_early_chat_cannot_supply_a_late_contract_term(self):
        w = world.generate(seed=1, weeks=6, n_projects=1, difficulty="structural", rates={**PLAIN, "late_arrival": 1})
        chat, = [s for s in w.sources if s.project and s.kind == "chat"]
        contract, = [s for s in w.sources if s.kind == "contract"]
        self.assertLess(chat.week, contract.week)
        qs = questions.generate(w, n=600, checkpoints=(chat.week, contract.week))
        terms = [(q.checkpoint, q.gold_sources[0]) for q in qs if q.type == "single" and "support window" in q.text]
        self.assertEqual(terms, [(contract.week, contract.id)])

    def test_arrival_rate_moves_files_and_knowledge_not_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "rates.json"
            for rate in (0, 1):
                rates.write_text(json.dumps({"late_arrival": rate}), encoding="utf-8")
                corpus = root / str(rate)
                gen(corpus, "structural", "--rates", rates)
                sources = load_meta(corpus)["sources"]
                facts = {f["id"]: f for f in rows(corpus / "ledger.jsonl")}
                delays = set()
                for src in sources:
                    event = dt.date.fromisoformat(src["date"])
                    week = (event - world.START).days // 7 + 1
                    delay = src["week"] - week
                    kickoff = src["kind"] == "doc" or src["title"].startswith("Introduction:")
                    if rate and not kickoff and week < 12:
                        self.assertIn(delay, range(1, min(3, 12 - week) + 1))
                        delays.add(delay)
                    else:
                        self.assertEqual(delay, 0)
                    self.assertIn(f"Date: {src['date']}", source_text(corpus, src).splitlines()[2])
                    for fid in src["facts"]:
                        f = facts[fid]
                        self.assertEqual((f["date"], f["week"]), (src["date"], src["week"]))
                        if f["supersedes"]:
                            self.assertLessEqual(facts[f["supersedes"]]["date"], f["date"])
                self.assertEqual(len(list((corpus / "sources").rglob("*.md"))), len(sources))
                if rate:
                    self.assertTrue(delays & {2, 3})
            self.assertEqual([{**f, "week": None} for f in rows(root / "0" / "ledger.jsonl")],
                             [{**f, "week": None} for f in rows(root / "1" / "ledger.jsonl")])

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
                    projects = {source["project"]} if source["project"] else {
                        ledger[fid]["subject"].removeprefix("project:") for fid in source["facts"]}
                    for project in projects:
                        self.assertLess(charter_dates[project], source["date"])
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
            ordered = sorted(meta["sources"], key=lambda s: (s["date"], s["id"]))
            for src in ordered:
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
                        # Replay only the evidence available when this closure arrives.
                        visible = {}
                        for earlier in ordered:
                            if earlier["id"] == src["id"]:
                                break
                            if earlier["week"] <= src["week"] and earlier["project"] == project:
                                for fid in earlier["facts"]:
                                    state = ledger[fid]
                                    if state["attribute"] == "state" and descriptions[state["subject"]] == descriptions[subj]:
                                        visible[state["subject"]] = state["value"]
                        self.assertEqual([s for s, state in visible.items() if state == "open"], [subj])
                        self.assertIn(descriptions[subj], implicit_text)
                        self.assertNotRegex(text, rf"\b{action_id}\b")
                for f in done:
                    del open_items[f["subject"]]
                for f in opened:
                    open_items[f["subject"]] = src["project"], src["id"]

            self.assertGreater(implicit, 0, "fixture should exercise closures without ids")
            self.assertGreater(ambiguous, 0, "fixture should exercise collisions requiring ids")

    def test_pending_closure_of_identical_task_requires_an_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus"
            rates = Path(tmp) / "rates.json"
            rates.write_text('{"late_arrival": 0.5}', encoding="utf-8")
            gen(corpus, "structural", "--seed", 667, "--weeks", 18, "--people", 6,
                "--clients", 2, "--projects", 2, "--rates", rates)
            # At week 9 both items look open; the earlier closure arrives in week 10.
            facts = rows(corpus / "ledger.jsonl")
            items = [f for f in facts if f["subject"] in ("action:A010", "action:A017")]
            first, second = [f["value"] for f in items if f["attribute"] == "item"]
            self.assertEqual(first, second)
            self.assertTrue(first.endswith(" to draft the cutover plan"))
            self.assertEqual([f["week"] for f in items if f["attribute"] == "state"], [6, 10, 8, 9])
            closing = next(s for s in load_meta(corpus)["sources"] if s["id"] == items[-1]["source"])
            self.assertIn("Action item A017 is done.", source_text(corpus, closing))

    def test_reopening_the_same_task_in_a_meeting_requires_a_closure_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            rates = corpus / "requested.json"
            rates.write_text(json.dumps(PLAIN), encoding="utf-8")
            corpus = corpus / "corpus"
            cli("gen", "--difficulty", "structural", "--seed", 3, "--rates", rates, "--out", corpus)
            items = {f["subject"]: f["value"] for f in rows(corpus / "ledger.jsonl") if f["attribute"] == "item"}
            self.assertEqual(items["action:A006"], items["action:A032"])
            text = next(t for s in load_meta(corpus)["sources"]
                        if "Action item A032: " + items["action:A032"] in (t := source_text(corpus, s)))
            self.assertIn("Action item A006 is done.", text)

    def test_saved_rates_regenerate_the_same_corpus_and_change_splits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rates = root / "requested.json"
            rates.write_text('{"split_facts": 1}', encoding="utf-8")
            corpus, regenerated, minimal = (root / name for name in ("all", "again", "minimal"))
            gen(corpus, "structural", "--rates", rates)
            saved = corpus / "rates.json"
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8")),
                             {"split_facts": 1, "late_arrival": 0.2, "conflicts": 0.2, "corrections": 0.2,
                              "tentative_statements": 0.2, "implicit_linking": 0.2, "multi_project_meetings": 0.2,
                              "threads": 0.2, "duplicates": 0.2, "shared_names": 0.2, "reworded_questions": 0.2, **PLAIN})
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

    def test_late_handover_changes_owner_and_multi_hop_only_from_arrival(self):
        facts = [
            world.Fact("F1", 1, "2026-01-05", "project:billing", "client", "Quill Media", "S1"),
            world.Fact("F2", 1, "2026-01-05", "project:billing", "owner", "Anna Brandt", "S1"),
            world.Fact("F3", 6, "2026-01-12", "project:billing", "owner", "Ben Fuchs", "S2"),
            world.Fact("F4", 5, "2026-01-19", "project:billing", "owner", "Clara Graf", "S3"),
        ]
        w = world.World(seed=1, weeks=6, people={}, clients={}, projects={"billing": {}},
                        facts=facts, sources=[], never_stated=[], difficulty="structural")
        qs = questions.generate(w, checkpoints=(4, 5, 6))
        owners = [(q.checkpoint, q.gold) for q in qs
                  if q.type in ("single", "update") and q.text.startswith("Who owns")]
        self.assertEqual(owners, [(4, "Anna Brandt"), (5, "Clara Graf"), (6, "Clara Graf")])
        hops = [q for q in qs if q.type == "multi_hop"]
        self.assertEqual([(q.checkpoint, set(q.gold_sources)) for q in hops],
                         [(4, {"S1"}), (5, {"S3", "S1"}), (6, {"S3", "S1"})])
        for q in hops:
            self.assertIn("Anna Brandt" if q.checkpoint == 4 else "Clara Graf", q.text)
            self.assertEqual(q.gold, "Quill Media")

    def test_late_minutes_revise_the_past_without_overriding_a_newer_event(self):
        # The Jan 12 minutes arrive with the Jan 22 update, then Jan 19 arrives last.
        facts = [
            world.Fact("F1", 1, "2026-01-05", "project:billing", "cloud", "AWS", "S1"),
            world.Fact("F2", 4, "2026-01-12", "project:billing", "cloud", "GCP", "S2"),
            world.Fact("F3", 5, "2026-01-19", "project:billing", "cloud", "IONOS", "S3"),
            world.Fact("F4", 4, "2026-01-22", "project:billing", "cloud", "Azure", "S4"),
        ]
        w = world.World(seed=1, weeks=5, people={}, clients={}, projects={}, facts=facts,
                        sources=[], never_stated=[], difficulty="structural")
        # Each draw samples one past change per checkpoint.
        qs = [q for seed in range(12) for q in questions.generate(w, checkpoints=(3, 4, 5), seed=seed)]
        current = {(q.checkpoint, q.gold) for q in qs if q.type in ("single", "update")}
        self.assertEqual(current, {(3, "AWS"), (4, "Azure"), (5, "Azure")})
        past = {(q.checkpoint, q.gold) for q in qs if "as of 2026-01-21?" in q.text}
        self.assertEqual(past, {(4, "GCP"), (5, "IONOS")})

    def test_every_gold_uses_only_arrived_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp)
            gen(corpus, "structural", "--questions", 300)
            qs = questions.load(corpus / "questions.jsonl")
            self.assertEqual({q.type for q in qs}, set(questions.STRUCTURAL_TYPES))
            sources = {s["id"]: s for s in load_meta(corpus)["sources"]}
            facts = rows(corpus / "ledger.jsonl")
            for cp in (4, 12):
                arrived = {sid for sid, s in sources.items() if s["week"] <= cp}
                known = [f for f in facts if f["source"] in arrived]
                done = {f["subject"] for f in known if f["attribute"] == "state" and f["value"] == "done"}
                current = {(f["subject"], f["attribute"]): f for f in sorted(known, key=lambda f: f["date"])}
                for q in qs:
                    if q.checkpoint != cp:
                        continue
                    self.assertLessEqual(set(q.gold_sources), arrived, q)
                    text = resolve_codenames(q, known)
                    if q.type == "aggregation" and "action items" not in text:  # derived from the text in test_benchmark.py
                        self.assertTrue(q.gold_sources)
                    elif q.type == "aggregation":
                        project = text.removeprefix("How many of the numbered action items (A001 and up) are open on the ").removesuffix(" project?")
                        count = sum(f["attribute"] == "project" and f["value"] == project and f["subject"] not in done
                                    for f in known)
                        self.assertEqual(q.gold, str(count), q)
                    elif q.type == "abstention":
                        self.assertTrue(q.abstain)
                    elif q.type in ("set", "cause") or q.type == "multi_hop" and not ("owned by" in text or "behind the" in text):
                        # derived from the text in test_benchmark.py
                        self.assertTrue(q.gold_sources)
                    elif q.type == "provenance":
                        subject, attr = next((subject, attr) for subject, attr in current
                                             if attr in questions.ATTR_TEXT and questions.wording(subject, attr).format(
                                                 name=subject.split(":", 1)[1]) in text)
                        value = current[subject, attr]["value"]
                        self.assertIn(f"is {value}?", q.text)
                        recordings = [f for f in known if f["subject"] == subject and f["attribute"] == attr
                                      and f["value"] == value]
                        first = min(recordings, key=lambda f: f["date"])
                        self.assertEqual((q.gold, q.gold_sources), (first["source"], [first["source"]]))
                    elif q.type == "multi_hop":
                        if "owned by" in q.text:
                            owner, = [f for (_, attr), f in current.items() if attr == "owner" and f["value"] in q.text]
                            first, second = owner, current[owner["subject"], "client"]
                        else:
                            first, = [f for (subj, attr), f in current.items()
                                      if attr == "client" and f"behind the {subj.split(':')[1]} project?" in text]
                            second = current["client:" + first["value"], "account_lead"]
                        self.assertEqual(q.gold, second["value"])
                        self.assertEqual(set(q.gold_sources), {first["source"], second["source"]})
                    else:
                        evidence = next(f for f in known if f["value"] == q.gold and f["source"] in q.gold_sources)
                        cutoff = q.text.split(" as of ")[1][:10] if q.type == "temporal" else None
                        history = [f for f in known if f["subject"] == evidence["subject"]
                                   and f["attribute"] == evidence["attribute"] and (not cutoff or f["date"] <= cutoff)]
                        # a later source may repeat the value; the evidence is the first statement of it
                        self.assertEqual(evidence["value"], max(history, key=lambda f: f["date"])["value"], q)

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

    def test_resaving_an_older_corpus_preserves_its_recorded_rates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus = root / "old"
            rates = root / "rates.json"
            rates.write_text('{"late_arrival": 0}', encoding="utf-8")
            gen(corpus, "structural", "--rates", rates)
            legacy = {"split_facts": 0.35}
            (corpus / "rates.json").write_text(json.dumps(legacy), encoding="utf-8")
            world.World.load(corpus).save(root / "copy")
            self.assertEqual(json.loads((root / "copy" / "rates.json").read_text(encoding="utf-8")), legacy)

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
                ('{"late_arrival": -0.1}', "between 0 and 1"),
                ('{"late_arrival": 1.1}', "between 0 and 1"),
                ('{"late_arrival": true}', "must be a number"),
                ('{"conflicts": 1.1}', "between 0 and 1"),
                ('{"corrections": -0.1}', "between 0 and 1"),
                ('{"shared_names": -0.1}', "between 0 and 1"),
                ('{"reworded_questions": 1.1}', "between 0 and 1"),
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

    def test_empty_delivery_week_keeps_checkpoint_without_ingest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus = root / "corpus"
            rates = root / "rates.json"
            rates.write_text('{"late_arrival": 1}', encoding="utf-8")
            gen(corpus, "structural", "--weeks", 3, "--people", 6, "--clients", 2, "--projects", 1, "--rates", rates)
            self.assertEqual({s["week"] for s in load_meta(corpus)["sources"]}, {1, 3})
            for arm in ("W2", "I1"):
                run = root / arm
                if arm == "I1":
                    (corpus / "sources" / "week-02").mkdir()
                cli("build", "--corpus", corpus, "--arm", arm, "--harness", "fake", "--run-dir", run,
                    "--checkpoints", "1,2,3")
                logs = run / "logs"
                self.assertTrue(list(logs.glob("ingest-w01*.json")))
                self.assertFalse(list(logs.glob("ingest-w02*.json")))
                self.assertTrue(list(logs.glob("ingest-w03*.json")))
                trees = subprocess.check_output(["git", "rev-parse", "cp-01^{tree}", "cp-02^{tree}", "cp-03^{tree}"],
                                                cwd=run / "store", text=True).splitlines()
                self.assertEqual(trees[0], trees[1])
                self.assertNotEqual(trees[1], trees[2])

            (corpus / "sources" / "week-01").rename(root / "missing")
            failed = cli("build", "--corpus", corpus, "--arm", "W2", "--harness", "fake", "--run-dir", root / "bad",
                         check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("missing scheduled sources for week 01", failed.stderr)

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
            undecided, = [q for q in questions.load(qfile) if q.abstention_kind == "undecided"]
            sheet = rows(audit.write_sheet(run_dir, qfile, "fake", fraction=1))
            row, = [r for r in sheet if r["qid"] == undecided.id]
            self.assertEqual(row["abstention_kind"], "undecided")
            self.assertEqual(row["proposed_values"], undecided.proposed_values)
            (health,) = rows(run_dir / "health.jsonl")
            self.assertEqual(health["week"], 4)
            self.assertGreater(health["fact_recall_all"], 0)
            report = report_file.read_text(encoding="utf-8")
            self.assertIn("Accuracy by arm", report)
            self.assertIn("| R0 |", report)
