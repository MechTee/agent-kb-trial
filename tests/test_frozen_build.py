"""Frozen builds consume verified inputs without overwriting earlier runs."""

import json
import os
import shutil
from unittest.mock import patch

import test_manifest
from test_manifest import ManifestFixture


class FrozenBuildTest(ManifestFixture):
    def setUp(self):
        super().setUp()
        self.scratch = self.root / "build-tmp"
        self.scratch.mkdir()
        env = patch.dict(os.environ, TMPDIR=str(self.scratch))
        env.start()
        self.addCleanup(env.stop)

    def test_ingests_verified_week_after_the_live_week_changes(self):
        self.pack(self.corpus, self.archive)
        source = next(p for p in (self.corpus / "sources" / "week-02").rglob("*") if p.is_file())
        expected = source.read_bytes()
        shutil.copytree(test_manifest.ROOT / "arms" / "W2", self.repo / "arms" / "W2")
        harnesses = self.repo / "harnesses.json"
        config = json.loads(harnesses.read_text(encoding="utf-8"))
        # The ingest harness runs after the current week's inputs have been copied to the store.
        script = """
from pathlib import Path
import sys

if Path('_raw/week-01').is_dir() and not Path('_raw/week-02').exists():
    Path(sys.argv[1]).write_bytes(b'changed during week one ingest')
"""
        config["fake"]["cmd"] = ["{python}", "-c", script, str(source)]
        harnesses.write_text(json.dumps(config), encoding="utf-8")
        alias = self.root / "corpus-alias"
        alias.symlink_to(self.corpus, target_is_directory=True)
        run = self.root / "snapshot-run"
        self.command("build", "--corpus", alias, "--arm", "W2", "--harness", "fake", "--run-dir", run)

        self.assertEqual(source.read_bytes(), b"changed during week one ingest")
        ingested = run / "store" / "_raw" / source.relative_to(self.corpus / "sources")
        self.assertEqual(ingested.read_bytes(), expected)
        meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["corpus"], str(self.corpus.resolve()))
        self.assertEqual(meta["corpus_sha256"], json.loads(self.manifest.read_text(encoding="utf-8"))["frozen"]["sha256"])
        self.assertFalse(any(self.scratch.iterdir()))

    def test_rejects_a_null_manifest_entry_before_creating_run_files(self):
        self.manifest.write_text(json.dumps({self.corpus.name: None}), encoding="utf-8")
        run = self.root / "invalid-manifest-run"
        result = self.build(self.corpus, run, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid corpus manifest", result.stderr)
        self.assertFalse(run.exists())

    def test_rejects_a_source_symlink_even_if_its_target_has_the_original_bytes(self):
        self.pack(self.corpus, self.archive)
        source = next(p for p in (self.corpus / "sources").rglob("*") if p.is_file())
        target = self.root / source.name
        source.rename(target)
        source.symlink_to(target)
        run = self.root / "invalid-run"
        result = self.build(self.corpus, run, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a regular file or directory", result.stderr)
        self.assertFalse(run.exists())
        self.assertFalse(any(self.scratch.iterdir()))

    def test_rejects_run_dirs_in_frozen_corpus_including_symlink_aliases(self):
        self.pack(self.corpus, self.archive)
        alias = self.root / "corpus-alias"
        alias.symlink_to(self.corpus, target_is_directory=True)
        for base in (self.corpus, alias):
            for run in (base, base / "runs" / "nested"):
                with self.subTest(run=run):
                    result = self.build(self.corpus, run, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("inside frozen corpus 'frozen'", result.stderr)
        for name in ("runs", "store", "logs", "run.json"):
            self.assertFalse((self.corpus / name).exists())

    def test_missing_store_cannot_relabel_earlier_metadata_or_results(self):
        run = self.root / "unlisted-run"
        self.build(self.corpus, run)
        self.command("ask", "--run-dir", run, "--questions", self.corpus / "questions.jsonl",
                     "--harness", "fake", "--limit", 1)
        meta = run / "run.json"
        original_meta = meta.read_bytes()
        answers = run / "answers-fake.jsonl"
        original_answers = answers.read_bytes()
        self.assertTrue(original_answers)
        results_only = self.root / "results-only"
        results_only.mkdir()
        retained_answers = answers.rename(results_only / answers.name)
        shutil.rmtree(run / "store")
        self.pack(self.corpus, self.archive)

        for run_dir, args, expected in (
                (run, (), "holds earlier run metadata or results"),
                (results_only, (), "holds earlier run metadata or results"),
                (run, ("--resume",), "store is missing"),
                (self.root / "never-built", ("--resume",), "store is missing")):
            with self.subTest(run=run_dir, args=args):
                result = self.build(self.corpus, run_dir, *args, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)
                self.assertFalse((run_dir / "store").exists())
        self.assertEqual(meta.read_bytes(), original_meta)
        self.assertEqual(retained_answers.read_bytes(), original_answers)
        self.assertFalse((results_only / "run.json").exists())
        self.assertFalse((self.root / "never-built").exists())
