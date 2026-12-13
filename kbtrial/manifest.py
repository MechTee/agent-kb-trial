"""Freeze a corpus as a release asset and verify the extracted files before ingest."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tarfile
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO, Iterator, Optional

from . import render


MANIFEST = Path(__file__).resolve().parent.parent / "corpus-manifest.json"


def _outside_corpus(root: Path, corpus: Path, description: str) -> Path:
    root = root.resolve()
    if root.is_relative_to(corpus):
        raise SystemExit(f"{description} {root} is inside corpus {corpus.name!r}; choose a directory outside the corpus")
    return root


@contextmanager
def _snapshot_fd(source, entry, parent, info, flags=0):
    fd = os.open(entry, os.O_RDONLY | flags | getattr(os, "O_NOFOLLOW", 0), dir_fd=parent)
    try:
        opened = os.fstat(fd)
        if not os.path.samestat(info, opened) or stat.S_IFMT(info.st_mode) != stat.S_IFMT(opened.st_mode):
            raise ValueError(f"{source} changed type or identity while snapshotting")
        yield fd
    finally:
        os.close(fd)


def _copy_snapshot(source: Path, target: Path, parent: Optional[int] = None) -> None:
    entry = source if parent is None else source.name
    info = os.lstat(entry, dir_fd=parent)
    mode = info.st_mode
    if getattr(info, "st_reparse_tag", 0) and info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
        # Windows directory junctions look like directories to lstat.
        raise ValueError(f"not a regular file or directory: {source}")
    if stat.S_ISDIR(mode):
        target.mkdir()
        with ExitStack() as stack:
            fd = None
            if os.scandir in os.supports_fd and os.open in os.supports_dir_fd:
                # Descend relative to the open directory, not through a live path
                # that could have been replaced with a link after classification.
                fd = stack.enter_context(_snapshot_fd(source, entry, parent, info, getattr(os, "O_DIRECTORY", 0)))
            children = stack.enter_context(os.scandir(source if fd is None else fd))
            for child in children:
                _copy_snapshot(source / child.name, target / child.name, fd)
    elif stat.S_ISREG(mode):
        # If the file was replaced after lstat, don't follow a link or block on a FIFO,
        # and verify the opened descriptor before accepting any bytes.
        flags = getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with _snapshot_fd(source, entry, parent, info, flags) as fd, \
                os.fdopen(fd, "rb", closefd=False) as reader, target.open("wb") as writer:
            shutil.copyfileobj(reader, writer)
    else:
        raise ValueError(f"not a regular file or directory: {source}")


@contextmanager
def snapshot(corpus: Path) -> Iterator[Path]:
    """Yield a private copy of the corpus under its original directory name."""
    with ExitStack() as stack:
        try:
            root = _outside_corpus(Path(tempfile.gettempdir()), corpus.resolve(), "temporary root")
            directory = stack.enter_context(tempfile.TemporaryDirectory(prefix="kbt-corpus-", dir=root))
            inputs = Path(directory) / corpus.name
            _copy_snapshot(corpus, inputs)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"cannot snapshot corpus {corpus.name!r}: {exc}") from exc
        yield inputs


class _ArchiveSink:
    def __init__(self, output: Optional[BinaryIO]):
        self.sha256 = hashlib.sha256()
        self.output = output

    def write(self, block: bytes) -> None:
        self.sha256.update(block)
        if self.output is not None:
            self.output.write(block)


def _add_tree(tar: tarfile.TarFile, corpus: Path, folder: Path) -> None:
    for path in sorted(folder.iterdir()):
        info = path.lstat()
        member = tarfile.TarInfo(path.relative_to(corpus).as_posix())
        if stat.S_ISDIR(info.st_mode):
            member.type = tarfile.DIRTYPE
            member.mode = 0o755
            tar.addfile(member)
            _add_tree(tar, corpus, path)
        elif stat.S_ISREG(info.st_mode):
            member.mode = 0o644
            member.size = info.st_size
            with path.open("rb") as source:
                tar.addfile(member, source)
        else:
            raise ValueError(f"not a regular file or directory: {path}")


def _archive_checksum(corpus: Path, output: Optional[BinaryIO] = None) -> str:
    # Use the same stream for the release asset and build verification. TarInfo starts with
    # zeroed timestamps and owner IDs, so extraction under a different user or umask is fine.
    sink = _ArchiveSink(output)
    try:
        with tarfile.open(fileobj=sink, mode="w|", format=tarfile.PAX_FORMAT) as tar:
            _add_tree(tar, corpus, corpus)
    except (OSError, ValueError, tarfile.TarError) as exc:
        action = "pack" if output is not None else "verify"
        raise SystemExit(f"could not {action} corpus {corpus.name!r}: {exc}") from exc
    return sink.sha256.hexdigest()


def _load_manifest() -> dict:
    error = f"invalid corpus manifest {MANIFEST.name}"
    try:
        entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{error}: {exc}") from exc
    if not isinstance(entries, dict):
        raise SystemExit(f"{error}: expected an object keyed by corpus name")
    for name, entry in entries.items():
        checksum = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise SystemExit(f"{error}: entry for {name!r} must have a valid sha256 checksum")
    return entries


def frozen_entry(corpus: Path) -> Optional[dict]:
    """Look up a resolved corpus by directory name; an invalid manifest is not an absent entry."""
    return _load_manifest().get(corpus.name)


@contextmanager
def _manifest_lock() -> Iterator[None]:
    try:
        from fcntl import LOCK_EX, flock
    except ImportError as exc:
        raise SystemExit("pack requires POSIX file locking (fcntl.flock)") from exc
    # The manifest inode changes on publication; its parent directory stays put.
    fd = os.open(MANIFEST.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        flock(fd, LOCK_EX)
        yield
    finally:
        os.close(fd)


def _record_count(path: Path) -> int:
    with path.open(encoding="utf-8") as source:
        return sum(1 for line in source if line.strip())


def _source_files(corpus: Path, world: dict) -> set[Path]:
    sources = corpus / "sources"
    expected = set()
    for metadata in world["sources"]:
        src = SimpleNamespace(**metadata)
        filename = render.file_name(src)
        if Path(filename).name != filename:
            raise SystemExit(f"could not pack corpus {corpus.name!r}: invalid source filename in world.json: {filename!r}")
        expected.add(sources / f"week-{src.week:02d}" / filename)
    if len(expected) != len(world["sources"]):
        raise SystemExit(f"could not pack corpus {corpus.name!r}: duplicate source path in world.json")
    actual = {path for path in sources.rglob("*") if stat.S_ISREG(path.lstat().st_mode)}
    if expected != actual:
        details = []
        for problem, paths in (("missing", expected - actual), ("unexpected", actual - expected)):
            if paths:
                details.append(f"{len(paths)} {problem} source file(s), e.g. {min(paths).relative_to(corpus)}")
        raise SystemExit(f"could not pack corpus {corpus.name!r}: {'; '.join(details)}")
    return actual


def _counts(corpus: Path, world: dict, sources: set[Path]) -> dict:
    words = 0
    for path in sources:
        with path.open(encoding="utf-8") as source:
            words += sum(len(line.split()) for line in source)
    return {"sources": len(sources), "words": words, "projects": len(world["projects"]),
            "facts": _record_count(corpus / "ledger.jsonl"), "questions": _record_count(corpus / "questions.jsonl")}


def pack(corpus: Path, out: Path, generator_commit: str, release_asset: str) -> Path:
    """Write a deterministic tarball and add its immutable entry to the tracked manifest."""
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", generator_commit):
        raise SystemExit("--generator-commit must be the full commit hash used to generate this corpus")
    corpus = corpus.resolve()
    if out.resolve().is_relative_to(corpus):
        raise SystemExit("write the tarball outside the corpus directory")
    archive_root = _outside_corpus(out.parent, corpus, "tarball staging directory")
    manifest_root = _outside_corpus(MANIFEST.parent, corpus, "manifest staging directory")
    output_path = archive_root / out.name
    name = corpus.name
    with _manifest_lock(), ExitStack() as stack:
        if os.path.lexists(output_path):
            raise SystemExit(f"{out} already exists; choose a new output path")
        entries = _load_manifest()
        if name in entries:
            raise SystemExit(f"corpus {name!r} is already frozen; use a new name for a new release asset")

        inputs = stack.enter_context(snapshot(corpus))
        world = json.loads((inputs / "world.json").read_text(encoding="utf-8"))
        mode = world.get("difficulty", "basic")
        rates = inputs / "rates.json"
        feature_rates = {}
        if mode == "structural":
            if not rates.is_file():
                raise SystemExit(f"structural corpus {name!r} is missing {rates.name}")
            feature_rates = json.loads(rates.read_text(encoding="utf-8"))
            if not isinstance(feature_rates, dict) or not feature_rates:
                raise SystemExit(f"{rates} must contain the feature rates used for generation")
        sources = _source_files(inputs, world)
        entry = {"seed": world["seed"], "mode": mode, "size_rung": world.get("size_rung"),
                 "rates": feature_rates, "rates_file": rates.name if feature_rates else None,
                 "generator_commit": generator_commit, "release_asset": release_asset,
                 "counts": _counts(inputs, world, sources)}
        # Stage both outputs before publishing either. Neither temp file is part of the corpus.
        archive_dir = stack.enter_context(tempfile.TemporaryDirectory(dir=archive_root))
        manifest_dir = stack.enter_context(tempfile.TemporaryDirectory(dir=manifest_root))
        archive = Path(archive_dir) / out.name
        with archive.open("wb") as output:
            entry["sha256"] = _archive_checksum(inputs, output)
        entries[name] = entry
        staged_manifest = Path(manifest_dir) / MANIFEST.name
        staged_manifest.write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            # Atomically publish without clobbering an output created by a non-pack process.
            os.link(archive, output_path)
        except FileExistsError as exc:
            raise SystemExit(f"{out} already exists; choose a new output path") from exc
        staged_manifest.replace(MANIFEST)
    return out


def verify(corpus: Path, entry: dict) -> str:
    """Verify a corpus directory against an already validated entry and return its checksum."""
    actual = _archive_checksum(corpus)
    expected = entry["sha256"]
    if actual != expected:
        message = f"frozen corpus {corpus.name!r} checksum mismatch (expected {expected}, got {actual})"
        if entry.get("release_asset"):
            message += f"; fetch the release asset at {entry['release_asset']}"
        raise SystemExit(message)
    return actual
