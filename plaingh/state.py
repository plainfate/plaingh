"""Persisted run state, manifests and local-tree scanning.

Everything lives under ``DEST/.plaingh/`` so the mirrored tree itself stays clean:

``run.json``       what the last download asked for (used by ``plaingh resume``)
``selected.txt``   the paths that were requested (used by ``plaingh verify``)
``failed.txt``     paths that failed, with the reason
``manifest.json``  path / size / sha1 of the remote tree (``plaingh manifest``)
"""

from __future__ import annotations

import json
import os
import time

from .paths import local_path
from .verify import MISSING, check_file

STATE_DIR = ".plaingh"
RUN_FILE = "run.json"
MANIFEST_FILE = "manifest.json"
SELECTED_FILE = "selected.txt"


def state_dir(root: str) -> str:
    return os.path.join(root, STATE_DIR)


def _read_json(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path: str, data: dict) -> bool:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ run.json
def write_run(root: str, info: dict) -> bool:
    info = dict(info)
    info.setdefault("updated", time.strftime("%Y-%m-%d %H:%M:%S"))
    return _write_json(os.path.join(state_dir(root), RUN_FILE), info)


def read_run(root: str) -> dict | None:
    return _read_json(os.path.join(state_dir(root), RUN_FILE))


def find_run(start: str = ".") -> tuple[str, dict] | None:
    """Locate the nearest directory that has a ``run.json`` (walk upwards)."""
    current = os.path.abspath(start)
    while True:
        info = read_run(current)
        if info is not None:
            return current, info
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


# ------------------------------------------------------------- selected.txt
def write_selected(root: str, paths) -> bool:
    path = os.path.join(state_dir(root), SELECTED_FILE)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            for item in paths:
                handle.write(str(item) + "\n")
        return True
    except OSError:
        return False


def read_selected(root: str) -> list[str]:
    path = os.path.join(state_dir(root), SELECTED_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]
    except OSError:
        return []


# ------------------------------------------------------------ manifest.json
def write_manifest(root: str, repo: str, ref: str, sha: str, entries) -> bool:
    data = {
        "repo": repo,
        "ref": ref,
        "commit": sha,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": [{"path": e.path, "size": e.size, "sha1": e.sha} for e in entries],
    }
    return _write_json(os.path.join(state_dir(root), MANIFEST_FILE), data)


def read_manifest(root: str) -> dict | None:
    return _read_json(os.path.join(state_dir(root), MANIFEST_FILE))


# ------------------------------------------------------------------- scanning
def scan(root: str, entries, mode: str = "size") -> dict:
    """Compare a local directory against expected entries.

    Returns ``{"ok": [...], "missing": [...], "changed": [...], "bytes_*": ...}``.
    ``mode`` is ``size`` (fast) or ``sha1`` (reads every file).
    """
    ok, missing, changed = [], [], []
    bytes_ok = bytes_missing = 0
    for entry in entries:
        path = local_path(root, entry.path)
        state = check_file(path, entry.size, entry.sha, mode)
        if state == "ok":
            ok.append(entry)
            bytes_ok += entry.size
        elif state == MISSING:
            missing.append(entry)
            bytes_missing += entry.size
        else:
            changed.append(entry)
            bytes_missing += entry.size
    return {
        "ok": ok,
        "missing": missing,
        "changed": changed,
        "bytes_ok": bytes_ok,
        "bytes_missing": bytes_missing,
    }


def disk_usage(root: str) -> tuple[int, int]:
    """(bytes, file count) actually present under ``root``, ignoring .plaingh/."""
    total = 0
    count = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != STATE_DIR]
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
                count += 1
            except OSError:
                continue
    return total, count


def read_failures(root: str) -> list[tuple[str, str]]:
    path = os.path.join(state_dir(root), "failed.txt")
    rows = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.rstrip("\n")
                if not line:
                    continue
                name, _, reason = line.partition("\t")
                rows.append((name, reason))
    except OSError:
        pass
    return rows


def read_lfs(root: str) -> list[str]:
    """Paths recorded as Git LFS pointers by the last download."""
    path = os.path.join(state_dir(root), "lfs.txt")
    try:
        with open(path, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]
    except OSError:
        return []


def orphans(root: str, entries) -> list[str]:
    """Local files that the remote tree no longer contains (ignoring .plaingh/)."""
    expected = {e.path for e in entries}
    found = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != STATE_DIR]
        for name in files:
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if rel not in expected:
                found.append(rel)
    return sorted(found)
