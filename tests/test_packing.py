"""Corpus packing validation and competing publications."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from textwrap import dedent
from unittest import mock

try:
    import fcntl
except ImportError:
    fcntl = None

from kbtrial import manifest
from test_manifest import ASSET, GENERATOR_COMMIT, ManifestFixture


class CorpusPackingTest(ManifestFixture):
    def cli(self, *args, script=None):
        launcher = ("-m", "kbtrial") if script is None else (
            "-c", script + '\nimport runpy\nrunpy.run_module("kbtrial", run_name="__main__")')
        return subprocess.run([sys.executable, *launcher, *map(str, args)], cwd=self.repo,
                              capture_output=True, text=True, timeout=10)

    def pack_cli(self, corpus=None, script=None):
        return self.cli("pack", "--corpus", self.corpus if corpus is None else corpus, "--out", self.archive,
                        "--generator-commit", GENERATOR_COMMIT, "--release-asset", ASSET, script=script)

    def assert_pack_rejected(self, *diagnostics, corpus=None, script=None):
        previous = self.manifest.read_bytes()
        result = self.pack_cli(corpus, script)
        self.assertNotEqual(result.returncode, 0)
        for diagnostic in diagnostics:
            self.assertIn(diagnostic, result.stderr)
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.manifest.read_bytes(), previous)

    def test_pack_rejects_missing_source(self):
        source = min((self.corpus / "sources").rglob("*.md"))
        source.unlink()
        self.assert_pack_rejected("missing source file", str(source.relative_to(self.corpus)))

    def test_pack_rejects_missing_sources_directory(self):
        shutil.rmtree(self.corpus / "sources")
        self.assert_pack_rejected("missing source file")

    def test_pack_rejects_two_sources_claiming_one_file(self):
        path = self.corpus / "world.json"
        world = json.loads(path.read_text(encoding="utf-8"))
        world["sources"].append(world["sources"][0])
        path.write_text(json.dumps(world), encoding="utf-8")
        self.assert_pack_rejected("duplicate source path")

    def test_pack_rejects_a_source_filename_outside_its_week(self):
        path = self.corpus / "world.json"
        world = json.loads(path.read_text(encoding="utf-8"))
        world["sources"][0]["date"] = str(self.root / "elsewhere")
        path.write_text(json.dumps(world), encoding="utf-8")
        self.assert_pack_rejected("invalid source filename", "world.json")

    def test_pack_rejects_unexpected_source(self):
        extra = self.corpus / "sources" / "week-01" / "stray.txt"
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_text("Not declared in world metadata.\n", encoding="utf-8")
        self.assert_pack_rejected("unexpected source file", str(extra.relative_to(self.corpus)))

    def test_pack_uses_the_inventory_bytes_and_counts_from_one_copy(self):
        expected = {p.relative_to(self.corpus).as_posix(): p.read_bytes()
                    for p in self.corpus.rglob("*") if p.is_file()}
        result = self.pack_cli(script=dedent("""
            import sys
            import tarfile
            from pathlib import Path

            open_archive = tarfile.open
            corpus = Path(sys.argv[sys.argv.index("--corpus") + 1])

            def mutate_live_corpus(*args, **kwargs):
                source = min((corpus / "sources").rglob("*.md"))
                source.write_text("A replacement for the original source.\\n", encoding="utf-8")
                source.with_name("unexpected.txt").write_text("Undeclared content.\\n", encoding="utf-8")
                (corpus / "world.json").write_text('{"seed": 99}', encoding="utf-8")
                (corpus / "questions.jsonl").write_text("", encoding="utf-8")
                return open_archive(*args, **kwargs)

            tarfile.open = mutate_live_corpus
        """))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((self.corpus / "world.json").read_text(encoding="utf-8"))["seed"], 99)
        with tarfile.open(self.archive) as tar:
            archived = {member.name: tar.extractfile(member).read() for member in tar if member.isfile()}
        self.assertEqual(archived, expected)
        entry = json.loads(self.manifest.read_text(encoding="utf-8"))[self.corpus.name]
        self.assertEqual(entry["seed"], 3)
        sources = [data for path, data in expected.items() if path.startswith("sources/")]
        self.assertEqual(entry["counts"]["sources"], len(sources))
        self.assertEqual(entry["counts"]["words"], sum(len(data.decode("utf-8").split()) for data in sources))
        self.assertEqual(entry["counts"]["questions"], self.counts["questions"])

    def test_pack_rejects_metadata_symlink(self):
        path = self.corpus / "world.json"
        target = self.root / "outside.json"
        path.rename(target)
        path.symlink_to(target)
        self.assert_pack_rejected("not a regular file or directory", "world.json")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires named pipes")
    def test_pack_rejects_metadata_fifo_without_opening_it(self):
        path = self.corpus / "world.json"
        path.unlink()
        os.mkfifo(path)
        self.assert_pack_rejected("not a regular file or directory", "world.json")

    def test_device_is_refused_before_any_open(self):
        # Supply the real null device's metadata without creating a device node in the fixture.
        self.assert_pack_rejected("not a regular file or directory", "device-node", script=dedent("""
            import os
            import sys
            from pathlib import Path

            corpus = Path(sys.argv[sys.argv.index("--corpus") + 1])
            (corpus / "device-node").touch()
            lstat = os.lstat
            def device_stat(path, *args, **kwargs):
                if os.path.basename(path) == "device-node":
                    return lstat(os.devnull)
                return lstat(path, *args, **kwargs)

            def reject_open(event, args):
                if event == "open" and isinstance(args[0], str) and os.path.basename(args[0]) == "device-node":
                    raise AssertionError("opened a device")
            os.lstat = device_stat
            sys.addaudithook(reject_open)
        """))

    def test_pack_rejects_temporary_root_resolving_inside_corpus(self):
        temp_root = self.corpus / "scratch"
        temp_root.mkdir()
        alias = self.root / "temp-alias"
        alias.symlink_to(temp_root, target_is_directory=True)
        with mock.patch.dict(os.environ, {"TMPDIR": str(alias)}):
            self.assert_pack_rejected("temporary root", "inside corpus")
        self.assertEqual(list(temp_root.iterdir()), [])

    def test_pack_rejects_manifest_staging_inside_corpus(self):
        self.assert_pack_rejected("manifest staging directory", "inside corpus", corpus=self.repo)

    def test_missing_fcntl_only_prevents_pack(self):
        script = 'import sys\nsys.modules["fcntl"] = None'
        output = self.root / "portable"
        result = self.cli("gen", "--out", output, "--weeks", 1, "--checkpoints", 1, "--questions", 1,
                          script=script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((output / "world.json").is_file())
        self.assert_pack_rejected("pack requires POSIX file locking", script=script)

    def test_pack_does_not_replace_an_output_created_while_staging(self):
        previous = self.manifest.read_bytes()
        result = self.pack_cli(script=dedent("""
            import sys
            import tarfile
            from pathlib import Path

            open_archive = tarfile.open
            output = Path(sys.argv[sys.argv.index("--out") + 1])

            def create_output(*args, **kwargs):
                output.write_bytes(b"Another writer's archive.")
                return open_archive(*args, **kwargs)

            tarfile.open = create_output
        """))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(self.archive.read_bytes(), b"Another writer's archive.")
        self.assertEqual(self.manifest.read_bytes(), previous)

    def test_pack_rejects_invalid_existing_manifest_entry(self):
        for entry in (None, [], {}, {"sha256": None}, {"sha256": "0" * 63}, {"sha256": "g" * 64}):
            with self.subTest(entry=entry):
                self.manifest.write_text(json.dumps({"older-corpus": entry}), encoding="utf-8")
                self.assert_pack_rejected("invalid corpus manifest", "older-corpus", "sha256")

    def competing_pack(self, corpus, archive):
        first_loaded = threading.Event()
        second_attempted = threading.Event()
        read_text = Path.read_text
        flock = fcntl.flock

        def read(path, *args, **kwargs):
            text = read_text(path, *args, **kwargs)
            if path != self.manifest:
                return text
            if first_loaded.is_set():
                second_attempted.set()
            else:
                # Pause the first publisher with a copy of the old manifest. The second
                # must either contend on its lock or read that same manifest before it changes.
                first_loaded.set()
                self.assertTrue(second_attempted.wait(5), "second pack did not reach publication")
            return text

        def lock(fd, operation):
            if first_loaded.is_set() and operation == fcntl.LOCK_EX:
                try:
                    return flock(fd, operation | fcntl.LOCK_NB)
                except BlockingIOError:
                    second_attempted.set()
            return flock(fd, operation)

        with mock.patch.object(manifest, "MANIFEST", self.manifest), \
                mock.patch.object(Path, "read_text", read), \
                mock.patch.object(fcntl, "flock", lock), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(manifest.pack, self.corpus, self.archive, GENERATOR_COMMIT, ASSET)
            self.assertTrue(first_loaded.wait(5), "first pack did not read the manifest")
            second = pool.submit(manifest.pack, corpus, archive, GENERATOR_COMMIT, ASSET)
            first.result(timeout=5)
        return second

    @unittest.skipUnless(hasattr(fcntl, "flock"), "requires POSIX flock")
    def test_concurrent_packs_keep_both_entries(self):
        corpus = self.corpus.with_name("other")
        archive = self.archive.with_name("other.tar")
        shutil.copytree(self.corpus, corpus)
        (corpus / "note.txt").write_text("Different archive contents.\n", encoding="utf-8")
        repo_entries = set(self.repo.iterdir())

        self.competing_pack(corpus, archive).result()

        entries = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(set(entries), {self.corpus.name, corpus.name})
        for name, output in ((self.corpus.name, self.archive), (corpus.name, archive)):
            self.assertEqual(entries[name]["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertEqual(set(self.repo.iterdir()), repo_entries)

    @unittest.skipUnless(hasattr(fcntl, "flock"), "requires POSIX flock")
    def test_concurrent_pack_cannot_reuse_frozen_name(self):
        archive = self.archive.with_name("other.tar")
        second = self.competing_pack(self.corpus, archive)
        with self.assertRaisesRegex(SystemExit, "already frozen"):
            second.result()
        self.assertFalse(archive.exists())

    @unittest.skipUnless(hasattr(fcntl, "flock"), "requires POSIX flock")
    def test_concurrent_pack_cannot_replace_the_first_archive(self):
        corpus = self.corpus.with_name("other")
        shutil.copytree(self.corpus, corpus)
        (corpus / "note.txt").write_text("Different archive contents.\n", encoding="utf-8")
        second = self.competing_pack(corpus, self.archive)
        with self.assertRaisesRegex(SystemExit, "already exists"):
            second.result()
        entries = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(set(entries), {self.corpus.name})
        self.assertEqual(entries[self.corpus.name]["sha256"], hashlib.sha256(self.archive.read_bytes()).hexdigest())
