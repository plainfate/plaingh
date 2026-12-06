"""Content verification using git's blob object format."""

from __future__ import annotations

import hashlib
import os

CHUNK = 1 << 20

OK = "ok"
MISSING = "missing"
SIZE = "size"
SHA = "sha"


def blob_sha1(data: bytes) -> str:
    """git blob id of an in-memory payload."""
    header = b"blob %d\0" % len(data)
    digest = hashlib.sha1()
    digest.update(header)
    digest.update(data)
    return digest.hexdigest()


def blob_sha1_file(path: str, size: int | None = None) -> str:
    """git blob id of a file, streamed so huge PDFs do not sit in RAM."""
    if size is None:
        size = os.path.getsize(path)
    digest = hashlib.sha1()
    digest.update(b"blob %d\0" % size)
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def check_file(path: str, size: int, sha1: str | None = None, mode: str = "size") -> str:
    """Classify a local file against the expected size/sha1.

    mode: ``size`` (fast, default) or ``sha1`` (reads the whole file).
    Returns one of OK / MISSING / SIZE / SHA.
    """
    try:
        actual = os.path.getsize(path)
    except OSError:
        return MISSING
    if actual != size:
        return SIZE
    if mode == "sha1" and sha1:
        if blob_sha1_file(path, actual) != sha1:
            return SHA
    return OK
