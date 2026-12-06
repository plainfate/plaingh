"""CLI surface: repeatable globs, human-readable sizes, short aliases.

These helpers exist so the argument parser stays declarative while the values
it accepts become friendlier: ``--include a --include b``, ``--max-size 10M``,
``-j 32``, ``-y``, ``-n``.
"""

from __future__ import annotations

import argparse

SIZE_SUFFIXES = {
    "": 1,
    "b": 1,
    "k": 1024, "kb": 1024, "kib": 1024,
    "m": 1024**2, "mb": 1024**2, "mib": 1024**2,
    "g": 1024**3, "gb": 1024**3, "gib": 1024**3,
    "t": 1024**4, "tb": 1024**4, "tib": 1024**4,
}


def parse_size(text: str) -> int:
    """Parse ``1024``, ``10M``, ``1.5 GiB``, ``500k`` into bytes."""
    if isinstance(text, int):
        return text
    raw = str(text).strip().lower().replace(" ", "")
    if not raw:
        raise argparse.ArgumentTypeError("empty size")
    number = raw
    suffix = ""
    for index, char in enumerate(raw):
        if char.isalpha():
            number, suffix = raw[:index], raw[index:]
            break
    if suffix not in SIZE_SUFFIXES:
        raise argparse.ArgumentTypeError(
            "unknown size unit %r (use B, K, M, G or T)" % suffix)
    try:
        value = float(number)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number: %r" % text) from None
    if value < 0:
        raise argparse.ArgumentTypeError("size must not be negative")
    return int(value * SIZE_SUFFIXES[suffix])


def join_globs(values) -> str | None:
    """Turn repeated ``--include``/``--exclude`` options into one pattern list."""
    if not values:
        return None
    if isinstance(values, str):
        values = [values]
    parts = []
    for item in values:
        parts.extend(part.strip() for part in str(item).split(",") if part.strip())
    return ",".join(parts) if parts else None
