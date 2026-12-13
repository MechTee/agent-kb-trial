"""Frozen builds consume verified inputs without overwriting earlier runs."""

import json
import os
import shutil
import subprocess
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

    def configure_ingest(self, script, *args):
        shutil.copytree(test_manifest.ROOT / "arms" / "W2", self.repo / "arms" / "W2")
        harnesses = self.repo / "harnesses.json"
        config = json.loads(harnesses.read_text(encoding="utf-8"))
        config["fake"]["cmd"] = ["{python}", "-c", script, *map(str, args)]
        harnesses.write_text(json.dumps(config), encoding="utf-8")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout

    def dirty_parent_checkout(self):
        self.git(self.repo, "init", "-q", "-b", "main")
        tracked = self.repo / "tracked.txt"
        tracked.write_text("staged\n", encoding="utf-8")
        self.git(self.repo, "add", tracked.name)
        tracked.write_text("uncommitted\n", encoding="utf-8")
        return tracked

    def test_ingests_verified_week_after_the_live_week_changes(self):
        self.pack(self.corpus, self.archive)
        source = next(p for p in (self.corpus / "sources" / "week-02").rglob("*") if p.is_file())
        expected = source.read_bytes()
        # The ingest harness runs after the current week's inputs have been copied to the store.
        script = """
from pathlib import Path
import sys

if Path('_raw/week-01').is_dir() and not Path('_raw/week-02').exists():
    Path(sys.argv[1]).write_bytes(b'changed during week one ingest')
"""
        self.configure_ingest(script, source)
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

    def test_rejects_build_destinations_linked_into_frozen_corpus(self):
        self.pack(self.corpus, self.archive)
        target = self.corpus / "sources" / "week-01"
        original_files = sorted(target.iterdir())
        for name in ("logs", "store", "tools"):
            for resume in (False, True):
                with self.subTest(name=name, resume=resume):
                    run = self.root / f"{name}-{resume}"
                    if resume:
                        self.build(self.corpus, run, "--weeks", 1)
                    else:
                        run.mkdir()
                    path = run / name
                    if path.exists():
                        path.rename(run / f"original-{name}")
                    path.symlink_to(target, target_is_directory=True)
                    args = ("--resume",) if resume else ()
                    result = self.build(self.corpus, run, *args, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{path} is inside frozen corpus", result.stderr)
                    self.assertEqual((run / "run.json").exists(), resume)
                    self.assertEqual(sorted(target.iterdir()), original_files)

    def test_rejects_temporary_root_inside_frozen_corpus(self):
        self.pack(self.corpus, self.archive)
        target = self.corpus / "sources"
        original_files = sorted(target.iterdir())
        alias = self.root / "tmp-alias"
        alias.symlink_to(target, target_is_directory=True)
        run = self.root / "unsafe-tmpdir"
        with patch.dict(os.environ, TMPDIR=str(alias)):
            result = self.build(self.corpus, run, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("inside", result.stderr)
        self.assertIn("corpus", result.stderr)
        self.assertFalse(run.exists())
        self.assertEqual(sorted(target.iterdir()), original_files)

    def test_resume_rejects_incomplete_store_without_resetting_a_checkout(self):
        tracked = self.dirty_parent_checkout()
        for damage in ("missing-git", "unborn-head", "no-setup-commit", "wrong-worktree"):
            with self.subTest(damage=damage):
                run = self.repo / "runs" / damage
                self.build(self.corpus, run, "--weeks", 1)
                store = run / "store"
                if damage == "wrong-worktree":
                    self.git(store, "config", "core.worktree", str(self.repo))
                elif damage == "no-setup-commit":
                    # Simulate a shallow copy retaining only the most recent week's commit.
                    (store / ".git" / "shallow").write_text(self.git(store, "rev-parse", "HEAD"), encoding="ascii")
                else:
                    shutil.rmtree(store / ".git")
                    if damage == "unborn-head":
                        self.git(store, "init", "-q", "-b", "main")
                untracked = store / "untracked.txt"
                untracked.write_text("unfinished work\n", encoding="utf-8")

                result = self.build(self.corpus, run, "--resume", check=False)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("incomplete store", result.stderr)
                self.assertIn("start a new run directory", result.stderr)
                self.assertEqual(tracked.read_text(encoding="utf-8"), "uncommitted\n")
                self.assertEqual(untracked.read_text(encoding="utf-8"), "unfinished work\n")

    def test_failed_ingest_with_missing_store_repository_leaves_parent_untouched(self):
        tracked = self.dirty_parent_checkout()
        self.configure_ingest("import shutil, sys; shutil.rmtree('.git'); sys.exit(1)")
        run = self.repo / "runs" / "interrupted"
        result = self.command("build", "--corpus", self.corpus, "--arm", "W2", "--harness", "fake", "--run-dir", run,
                              check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("incomplete store", result.stderr)
        self.assertEqual(tracked.read_text(encoding="utf-8"), "uncommitted\n")

    def test_resume_initializes_a_fresh_unlisted_run(self):
        run = self.root / "never-built"
        self.build(self.corpus, run, "--resume", "--weeks", 1)
        next_week = run / "store" / "sources" / "week-02"
        self.assertFalse(next_week.exists())

        self.build(self.corpus, run, "--resume")

        self.assertTrue(next_week.is_dir())

    def test_unrelated_log_json_does_not_block_initialization(self):
        run = self.root / "unrelated-log"
        config = run / "logs" / "config.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"keep": true}\n', encoding="utf-8")

        self.build(self.corpus, run)

        self.assertTrue((run / "store" / "sources" / "week-02").is_dir())
        self.assertEqual(config.read_text(encoding="utf-8"), '{"keep": true}\n')

    def test_storeless_runs_with_build_logs_are_not_reinitialized(self):
        for name in ("setup.json", "ingest-w02.json", "ingest-w02-s1-try1.json", "post-w02-try1.json"):
            run = self.root / name.removesuffix(".json")
            log = run / "logs" / name
            log.parent.mkdir(parents=True)
            log.write_text('{"rc": 1}\n', encoding="utf-8")
            for args, expected in (((), "holds earlier run metadata or results"), (("--resume",), "store is missing")):
                with self.subTest(name=name, args=args):
                    result = self.build(self.corpus, run, *args, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(expected, result.stderr)
                    self.assertFalse((run / "store").exists())
                    self.assertEqual(log.read_text(encoding="utf-8"), '{"rc": 1}\n')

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
