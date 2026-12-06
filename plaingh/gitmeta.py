"""Attach real git metadata to a tree that plaingh downloaded.

plaingh mirrors the *working tree* only: that is what makes it fast, but the result
cannot be committed to or pushed from.  This module clones just the commit and
tree objects (``--filter=blob:none --no-checkout``, tens of megabytes instead of
the full history), drops ``.git`` into the existing tree, and rebuilds the index
from ``HEAD`` **without rewriting a single file**.

After that ``git status`` is clean and you can commit/push normally: the remote
already owns the blobs you did not touch, so only your changes travel.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

STATE_DIR = ".plaingh"


class AttachError(RuntimeError):
    """Something made the attach impossible; the message says what to do."""


def _rmtree(path: str) -> None:
    """shutil.rmtree that survives git's read-only object files on Windows."""
    def handle(func, target, _exc):
        try:
            os.chmod(target, 0o700)
        except OSError:
            pass
        try:
            func(target)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=lambda f, t, e: handle(f, t, e))
    else:  # pragma: no cover - Python 3.10/3.11
        shutil.rmtree(path, onerror=handle)


def _run(args: list[str], cwd: str | None = None, timeout: float = 1800.0,
         check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                            timeout=timeout, errors="replace")
    if check and result.returncode != 0:
        raise AttachError("%s failed (%d): %s"
                          % (" ".join(args[:3]), result.returncode,
                             (result.stderr or result.stdout).strip()[:300]))
    return result


def git_available() -> bool:
    return shutil.which("git") is not None


def attach(workdir: str, remote: str, ref: str = "HEAD", force: bool = False,
           log=print) -> dict:
    """Give ``workdir`` a ``.git`` that matches ``remote``, reusing its files.

    Returns a dict with ``files``, ``modified``, ``untracked``, ``deleted``.
    """
    if not git_available():
        raise AttachError("git is not installed — install Git, then rerun")
    workdir = os.path.abspath(workdir)
    if not os.path.isdir(workdir):
        raise AttachError("directory not found: %s" % workdir)
    if not os.listdir(workdir):
        raise AttachError("%s is empty — download the tree first (plaingh get)" % workdir)

    git_dir = os.path.join(workdir, ".git")
    if os.path.exists(git_dir):
        if not force:
            raise AttachError("%s already has .git — pass --force to replace it" % workdir)
        _rmtree(git_dir)

    log("cloning metadata only (no file contents)…")
    # Keep the scratch clone on the destination volume: os.rename() across
    # drives degrades to a copy that chokes on git's read-only object files.
    tmp = tempfile.mkdtemp(prefix="plaingh-meta-", dir=os.path.dirname(workdir) or None)
    created = False
    try:
        _run(["git", "clone", "--filter=blob:none", "--no-checkout", "--quiet",
              remote, tmp])
        meta_git = os.path.join(tmp, ".git")
        if not os.path.isdir(meta_git):
            raise AttachError("metadata clone produced no .git (is the remote reachable?)")
        try:
            os.rename(meta_git, git_dir)
        except OSError:
            shutil.copytree(meta_git, git_dir)
            _rmtree(meta_git)
        created = True

        # Line endings are the classic trap: Git for Windows would otherwise want
        # to convert every text file to CRLF and report the whole tree modified.
        # protectNTFS=false is what makes repositories with Windows-illegal names
        # (``*``, ``:``, trailing dots) attachable at all: the index may reference
        # them even though the files on disk carry sanitized names.
        for key, value in (("core.autocrlf", "false"), ("core.eol", "lf"),
                           ("core.fileMode", "false"), ("core.protectNTFS", "false")):
            _run(["git", "-C", workdir, "config", key, value])

        # Tool-owned files must not show up as untracked noise.
        exclude = os.path.join(git_dir, "info", "exclude")
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "a", encoding="utf-8") as handle:
            handle.write("\n%s/\n" % STATE_DIR)

        log("rebuilding the index from %s (no downloads)…" % ref)
        _run(["git", "-C", workdir, "read-tree", ref])
        total_hint = _run(["git", "-C", workdir, "ls-files"], check=False).stdout.count("\n")
        log("hashing %d local files — this can take minutes for a large tree…" % total_hint)
        refresh = _run(["git", "-C", workdir, "update-index", "--refresh"], check=False)
        if refresh.returncode not in (0, 1):
            raise AttachError("update-index failed: %s"
                              % (refresh.stderr or refresh.stdout).strip()[:200])

        status = _run(["git", "-C", workdir, "status", "--short"], check=False)
        lines = [line for line in status.stdout.splitlines() if line.strip()]
        total = _run(["git", "-C", workdir, "ls-files"], check=False).stdout.count("\n")
        counts = {"files": total, "modified": 0, "untracked": 0, "deleted": 0}
        for line in lines:
            code = line[:2]
            if "D" in code:
                counts["deleted"] += 1
            elif "??" in code:
                counts["untracked"] += 1
            else:
                counts["modified"] += 1
        counts["renamed"] = _renamed_count(workdir)
    except Exception:
        if created:
            _rmtree(git_dir)      # never leave a half-built .git behind
        raise
    finally:
        _rmtree(tmp)
    return counts


def _renamed_count(workdir: str) -> int:
    path = os.path.join(workdir, STATE_DIR, "renamed.txt")
    try:
        with open(path, encoding="utf-8") as handle:
            return sum(1 for line in handle if line.strip() and not line.startswith("#"))
    except OSError:
        return 0


def describe(counts: dict) -> str:
    """Human summary + a warning when the index does not match the tree."""
    total = max(counts.get("files", 0), 1)
    renamed = counts.get("renamed", 0)
    dirty = counts.get("modified", 0) + counts.get("deleted", 0)
    lines = ["attached: %d files in the index, %d modified, %d deleted, %d untracked"
             % (counts.get("files", 0), counts.get("modified", 0),
                counts.get("deleted", 0), counts.get("untracked", 0))]
    if dirty > max(2, total * 0.01):
        lines.append("warning: %d of %d files differ from HEAD — usually line endings "
                     "or file modes; check `git config core.autocrlf` and "
                     "`git config core.fileMode`" % (dirty, total))
    else:
        if renamed or counts.get("deleted"):
            lines.append("note: %d file(s) exist under sanitized names "
                         "(see %s/renamed.txt); git reports them as "
                         "deleted/untracked until you `git add -A`"
                         % (renamed or counts["deleted"], STATE_DIR))
        lines.append("next: git checkout -b my-edits && git add -A && git commit")
    return "\n".join(lines)
