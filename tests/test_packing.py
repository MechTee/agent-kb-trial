"""Corpus packing validation and competing publications."""

import fcntl
import hashlib
import json
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from kbtrial import manifest
from test_manifest import ASSET, GENERATOR_COMMIT, ManifestFixture


class CorpusPackingTest(ManifestFixture):
    def assert_pack_rejected(self, *diagnostics):
        previous = self.manifest.read_bytes()
        result = self.pack(self.corpus, self.archive, check=False)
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

    def test_pack_rejects_unexpected_source(self):
        extra = self.corpus / "sources" / "week-01" / "stray.txt"
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_text("Not declared in world metadata.\n", encoding="utf-8")
        self.assert_pack_rejected("unexpected source file", str(extra.relative_to(self.corpus)))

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

    def test_concurrent_pack_cannot_reuse_frozen_name(self):
        archive = self.archive.with_name("other.tar")
        second = self.competing_pack(self.corpus, archive)
        with self.assertRaisesRegex(SystemExit, "already frozen"):
            second.result()
        self.assertFalse(archive.exists())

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
