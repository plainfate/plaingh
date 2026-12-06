"""Path helpers: HTTP encoding, Windows-safe names, long-path support.

The rules implemented here are the ones that actually bite when mirroring a
GitHub tree onto Windows:

* ``<>:"|?*`` and control characters are illegal in a file name;
* a segment may not end with a space or a dot;
* ``CON``/``NUL``/``COM1``… are reserved device names;
* a segment longer than 255 UTF-16 units cannot be created;
* a total path longer than ``MAX_PATH`` needs the ``\\\\?\\`` prefix.
"""

from __future__ import annotations

import os
import sys
import unicodedata
from urllib.parse import quote

# Characters Windows forbids inside a path segment.
ILLEGAL_CHARS = set('<>:"|?*') | {chr(c) for c in range(32)}

# Characters we map to their full-width look-alike instead of dropping them.
FULLWIDTH = {
    "<": "\uff1c",
    ">": "\uff1e",
    ":": "\uff1a",
    '"': "\uff02",
    "|": "\uff5c",
    "?": "\uff1f",
    "*": "\uff0a",
}

RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    "%s%d" % (prefix, i) for prefix in ("COM", "LPT") for i in range(1, 10)
}

MAX_SEGMENT = 180  # stay well below the 255 limit

IS_WINDOWS = sys.platform == "win32"

# keep     – store the name verbatim (POSIX: only "/" and NUL are special)
# fullwidth – replace illegal characters with look-alikes (Windows default)
# skip     – drop illegal characters
# raise    – refuse the name outright
NAME_POLICIES = ("keep", "fullwidth", "skip", "raise")


def default_name_policy() -> str:
    """Windows cannot store many legal Git names; POSIX can, so do not touch them."""
    return "fullwidth" if IS_WINDOWS else "keep"


class IllegalName(ValueError):
    """Raised when ``policy='raise'`` meets a name Windows cannot store."""


def needs_fix(segment: str) -> bool:
    """True when ``segment`` cannot be used verbatim as a Windows file name."""
    if segment in ("", ".", ".."):
        return True
    if any(c in ILLEGAL_CHARS for c in segment):
        return True
    if segment != segment.rstrip(" ."):
        return True
    if segment.split(".")[0].upper() in RESERVED_NAMES:
        return True
    if len(segment) > MAX_SEGMENT:
        return True
    return False


def sanitize_segment(segment: str, policy: str = "fullwidth") -> str:
    """Return a segment that the current platform accepts.

    policy:
        ``keep``      – store verbatim (POSIX default)
        ``fullwidth`` – replace illegal characters with look-alikes (Windows default)
        ``skip``      – drop illegal characters
        ``raise``     – refuse to touch the name, raise :class:`IllegalName`
    """
    if policy not in NAME_POLICIES:
        raise ValueError("unknown policy: %r" % (policy,))

    if policy == "keep":
        if segment in ("", ".", ".."):
            return "_"
        return segment

    fixed = segment
    for char in ILLEGAL_CHARS:
        if char in fixed:
            if policy == "raise":
                raise IllegalName("illegal character %r in %r" % (char, segment))
            fixed = fixed.replace(char, FULLWIDTH.get(char, "") if policy == "fullwidth" else "")

    fixed = fixed.rstrip(" .")
    if fixed in ("", ".", ".."):
        fixed = "_"
    if fixed.split(".")[0].upper() in RESERVED_NAMES:
        fixed = "_" + fixed
    if len(fixed) > MAX_SEGMENT:
        stem, dot, ext = fixed.rpartition(".")
        if dot and len(ext) <= 12:
            fixed = stem[: MAX_SEGMENT - len(ext) - 1] + "." + ext
        else:
            fixed = fixed[:MAX_SEGMENT]
    return fixed


def sanitize_path(path: str, policy: str = "fullwidth") -> str:
    """Sanitize every segment of a posix-style relative path."""
    return "/".join(sanitize_segment(seg, policy) for seg in path.split("/"))


def is_clean(path: str) -> bool:
    """True when every segment of ``path`` is already Windows-legal."""
    return all(not needs_fix(seg) for seg in path.split("/"))


def http_path(path: str) -> str:
    """Percent-encode a posix relative path for a raw.githubusercontent URL."""
    return "/".join(quote(seg, safe="") for seg in path.split("/"))


def long_path(path: str) -> str:
    """Absolute path, ``\\\\?\\``-prefixed when it would otherwise overflow."""
    absolute = os.path.abspath(path)
    if not IS_WINDOWS:
        return absolute
    if absolute.startswith("\\\\?\\"):
        return absolute
    if len(absolute) >= 240 or absolute.startswith("\\\\"):
        if absolute.startswith("\\\\"):
            return "\\\\?\\UNC\\" + absolute[2:]
        return "\\\\?\\" + absolute
    return absolute


def local_path(root: str, rel: str) -> str:
    """Join ``root`` and a posix relative path into an OS path."""
    return long_path(os.path.join(root, *rel.split("/")))


def mkdirs_for(path: str) -> None:
    """Create the parent directory of ``path`` (long-path aware)."""
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)


def safe_relpath(rel: str) -> str:
    """Reject absolute paths and ``..`` escapes coming from a remote tree."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError("refusing path traversal: %r" % (rel,))
    if not parts:
        raise ValueError("empty path")
    return "/".join(parts)


def human_bytes(num: float) -> str:
    """Format a byte count with a binary unit."""
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(num) < 1024 or unit == "TiB":
            return "%.1f %s" % (num, unit) if unit != "B" else "%d B" % num
        num /= 1024.0
    return "%.1f TiB" % num


def display_width(text: str) -> int:
    """Rough terminal width of ``text`` (CJK counts as two columns)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
