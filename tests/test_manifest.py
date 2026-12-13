"""Offline corpus freeze tests through the public CLI."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
GENERATOR_COMMIT = "0123456789abcdef0123456789abcdef01234567"
ASSET = "https://github.com/MechTee/agent-kb-trial/releases/download/test/frozen.tar"


class ManifestFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Exercise the tracked manifest in an isolated checkout layout, without altering the real one.
        self.repo = self.root / "repo"
        shutil.copytree(ROOT / "kbtrial", self.repo / "kbtrial", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "arms" / "R0", self.repo / "arms" / "R0")
        shutil.copytree(ROOT / "prompts", self.repo / "prompts")
        shutil.copy2(ROOT / "harnesses.json", self.repo)
        self.manifest = self.repo / "corpus-manifest.json"
        self.manifest.write_text("{}\n", encoding="utf-8")
        self.corpus = self.root / "original" / "frozen"
        self.archive = self.root / "frozen.tar"
        generated = self.command("gen", "--out", self.corpus, "--difficulty", "hard", "--seed", 3, "--weeks", 2,
                                 "--questions", 10, "--checkpoints", 2)
        self.counts = json.loads(generated.stdout)

    def command(self, *args, check=True):
        result = subprocess.run([sys.executable, "-m", "kbtrial", *map(str, args)], cwd=self.repo,
                                capture_output=True, text=True)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def pack(self, corpus, archive, check=True):
        return self.command("pack", "--corpus", corpus, "--out", archive,
                            "--generator-commit", GENERATOR_COMMIT, "--release-asset", ASSET, check=check)

    def build(self, corpus, run, *args, check=True):
        return self.command("build", "--corpus", corpus, "--arm", "R0", "--harness", "fake",
                            "--run-dir", run, "--checkpoints", 2, *args, check=check)


class CorpusManifestTest(ManifestFixture):
    def test_release_archive_bytes_match_the_original_format(self):
        # Captured with pack at 48a9632. A format change would strand existing release assets.
        tiny = self.root / "tiny"
        week = tiny / "sources" / "week-01"
        week.mkdir(parents=True)
        (week / "2026-01-05-S0001-doc.md").write_bytes(b"First source.\n")
        (tiny / "world.json").write_bytes(
            b'{"seed":1,"projects":{},"sources":[{"id":"S0001","kind":"doc","week":1,"date":"2026-01-05"}]}\n')
        (tiny / "questions.jsonl").touch()
        (tiny / "ledger.jsonl").touch()
        self.pack(tiny, self.archive)
        self.assertEqual(hashlib.sha256(self.archive.read_bytes()).hexdigest(),
                         "a6f66115424c4571c1454ad6a453b657ddd1962ec76723974fbb5be599c1d10d")

    def test_packed_asset_verifies_after_extraction_without_archive(self):
        self.pack(self.corpus, self.archive)
        entry = json.loads(self.manifest.read_text(encoding="utf-8"))["frozen"]
        self.assertEqual(entry["sha256"], hashlib.sha256(self.archive.read_bytes()).hexdigest())
        self.assertEqual(entry["generator_commit"], GENERATOR_COMMIT)
        self.assertEqual(entry["release_asset"], ASSET)
        self.assertEqual((entry["seed"], entry["mode"], entry["size_rung"], entry["rates"]), (3, "hard", None, {}))
        for key in ("sources", "facts", "questions"):
            self.assertEqual(entry["counts"][key], self.counts[key], key)
        expected = {p.relative_to(self.corpus): p.read_bytes() for p in self.corpus.rglob("*") if p.is_file()}

        fetched = self.root / "download" / "frozen"
        with tarfile.open(self.archive) as tar:
            tar.extractall(fetched)
        self.assertEqual({p.relative_to(fetched): p.read_bytes() for p in fetched.rglob("*") if p.is_file()}, expected)
        self.archive.unlink()
        shutil.rmtree(self.corpus)
        for p in fetched.rglob("*"):
            os.utime(p, (123456789, 123456789))
            p.chmod(0o700 if p.is_dir() else 0o600)

        run = self.root / "verified-run"
        self.build(fetched, run)
        result = self.root / "report.md"
        shutil.rmtree(fetched)
        self.command("report", run, "--out", result)
        self.assertIn(f"`frozen`: frozen ingest verified at build (SHA-256 `{entry['sha256']}`)",
                      result.read_text(encoding="utf-8"))

    def test_pre_snapshot_run_does_not_inherit_stronger_verification_on_report_or_resume(self):
        self.pack(self.corpus, self.archive)
        run = self.root / "older-run"
        self.build(self.corpus, run, "--weeks", 1)
        path = run / "run.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        self.assertIs(meta.pop("snapshot_verified"), True)
        path.write_text(json.dumps(meta), encoding="utf-8")
        pending = run / "store" / "pending.txt"
        pending.write_text("keep this", encoding="utf-8")

        result = self.build(self.corpus, run, "--resume", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("start a new run directory", result.stderr)
        self.assertEqual(pending.read_text(encoding="utf-8"), "keep this")
        report = self.root / "report.md"
        self.command("report", run, "--out", report)
        text = report.read_text(encoding="utf-8")
        self.assertIn(f"checksum checked before ingest; no verified snapshot (SHA-256 `{meta['corpus_sha256']}`)", text)
        self.assertNotIn("frozen ingest verified at build", text)

    def test_build_and_resume_refuse_changed_sources_before_touching_run(self):
        self.pack(self.corpus, self.archive)
        resumed = self.root / "resumed-run"
        self.build(self.corpus, resumed, "--weeks", 1)
        pending = resumed / "store" / "pending.txt"
        pending.write_text("uncommitted work", encoding="utf-8")
        source = next(p for p in (self.corpus / "sources").rglob("*") if p.is_file())
        with source.open("a", encoding="utf-8") as f:
            f.write("\nChanged source text\n")

        fresh = self.root / "fresh-run"
        # Path spelling must not turn a listed directory into an unlisted corpus.
        for corpus, run, args in ((self.corpus / "sources" / "..", fresh, ()),
                                  (self.corpus, resumed, ("--resume",))):
            with self.subTest(resume=bool(args)):
                result = self.build(corpus, run, *args, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("frozen corpus 'frozen' checksum mismatch", result.stderr)
        self.assertFalse(fresh.exists())
        self.assertEqual(pending.read_text(encoding="utf-8"), "uncommitted work")
        self.assertFalse((resumed / "store" / "sources" / "week-02").exists())

    def test_unlisted_build_keeps_its_not_frozen_status_after_later_pack(self):
        run = self.root / "unlisted-run"
        self.build(self.corpus, run, "--weeks", 1)
        self.assertTrue(any((run / "store" / "sources" / "week-01").iterdir()))
        self.pack(self.corpus, self.archive)

        report = self.root / "report.md"
        self.command("report", run, "--out", report)
        self.assertIn("`frozen`: not frozen", report.read_text(encoding="utf-8"))
        result = self.build(self.corpus, run, "--resume", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("start a new run directory", result.stderr)

    def test_pack_records_structural_rates_and_refuses_to_replace_a_freeze(self):
        world_path = self.corpus / "world.json"
        world = json.loads(world_path.read_text(encoding="utf-8"))
        world.update(difficulty="structural", size_rung="S")
        world_path.write_text(json.dumps(world), encoding="utf-8")
        rates_path = self.corpus / "rates.json"
        missing = self.pack(self.corpus, self.archive, check=False)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("missing rates.json", missing.stderr)
        self.assertFalse(self.archive.exists())
        self.assertEqual(json.loads(self.manifest.read_text(encoding="utf-8")), {})
        rates_path.write_text('{"split_facts": 0.3, "late_arrival": 0.05}\n', encoding="utf-8")
        self.pack(self.corpus, self.archive)
        manifest = self.manifest.read_text(encoding="utf-8")
        entry = json.loads(manifest)["frozen"]
        self.assertEqual((entry["mode"], entry["size_rung"], entry["rates_file"]), ("structural", "S", "rates.json"))
        self.assertEqual(entry["rates"], {"split_facts": 0.3, "late_arrival": 0.05})

        rates_path.write_text('{"split_facts": 0.31, "late_arrival": 0.05}\n', encoding="utf-8")
        new_archive = self.root / "new.tar"
        result = self.pack(self.corpus, new_archive, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already frozen", result.stderr)
        self.assertFalse(new_archive.exists())
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), manifest)
