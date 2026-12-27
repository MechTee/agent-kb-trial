"""Run an agent under test in a bubblewrap sandbox.

The agent sees the store at /kb, the system's read-only /usr, an empty home and nothing else: not the corpus
with its ledger and golds, not other runs, not this repository. At query time the store is mounted read-only, so
one snapshot can serve many questions at once. An arm's own command-line tools (tools/bin of its run directory)
run in a second sandbox inside the first, without network and without the harness's credentials.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

KB = "/kb"
HOME = "/home/agent"
_ETC = ["resolv.conf", "hosts", "nsswitch.conf", "ssl", "ca-certificates", "localtime", "ld.so.cache", "ld.so.conf",
        "ld.so.conf.d", "pki"]


def available() -> bool:
    return shutil.which("bwrap") is not None


def _base(network: bool) -> List[str]:
    args = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid", "--unshare-ipc",
            "--unshare-uts", *([] if network else ["--unshare-net"]), "--hostname", "kb", "--ro-bind", "/usr", "/usr",
            "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run"]
    for name in _ETC:
        if os.path.exists(f"/etc/{name}"):
            args += ["--ro-bind", os.path.realpath(f"/etc/{name}"), f"/etc/{name}"]
    return args


def wrap(cmd: List[str], store: Path, writable: bool, env: Dict[str, str], files: Optional[Dict[str, Path]] = None,
         binds: Optional[Dict[str, Path]] = None, tools: Optional[Path] = None,
         network: bool = True, home: Optional[Path] = None) -> Tuple[List[str], Dict[str, str]]:
    """The sandboxed command and the environment to start it with.

    `files` are copied into the agent's home as private copies (credentials: the agent's process may change its
    copy, never the original). `binds` are mounted read-only at the given absolute paths. `tools` is an arm's tool
    directory, mounted read-only at /tools with /tools/bin on PATH. Secrets travel in the environment, never on the
    command line, where any process on the machine could read them. The agent's home is empty and forgotten afterwards,
    unless `home` names a directory for it: then a later session can go on where this one ended.
    """
    args = _base(network)
    args += ["--perms", "0700", "--dir", HOME]
    args += ["--bind", str(home), HOME] if home else ["--tmpfs", HOME]
    for target, source in (binds or {}).items():
        args += ["--ro-bind", str(source), target]
    path = "/usr/bin"
    if tools is not None:
        args += ["--ro-bind", str(tools), "/tools"]
        path = "/tools/bin:" + path
    args += ["--bind" if writable else "--ro-bind", str(store), KB, "--chdir", KB]
    full = {"HOME": HOME, "PATH": path, "LANG": "C.UTF-8", "TERM": "dumb", "TZ": "UTC", "USER": "agent",
            "GIT_CEILING_DIRECTORIES": "/", **env}
    if files:
        # A tmpfs home starts empty. Seed it from read-only mounts, then start the agent.
        seed = []
        for i, (target, source) in enumerate(files.items()):
            args += ["--ro-bind", str(source), f"/seed/{i}"]
            seed.append(f'mkdir -p "$(dirname "{target}")" && cp -r /seed/{i} "{target}"')
        cmd = ["/bin/sh", "-c", " && ".join(seed) + ' && exec "$@"', "sh", *cmd]
    return [*args, "--", *cmd], full
