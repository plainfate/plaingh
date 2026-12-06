"""Configuration file support (``plaingh.toml``).

Precedence is always: **command line > config file > built-in default**.

The file is deliberately tiny and TOML-based; Python 3.10 users get a small
fallback parser for the subset this project writes, so ``plaingh`` stays
dependency-free on every supported interpreter.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths

try:  # Python >= 3.11
    import tomllib as _toml
except ModuleNotFoundError:  # pragma: no cover - exercised on 3.10 only
    _toml = None

FILENAME = "plaingh.toml"

DEFAULTS = {
    "mirrors": [],            # extra mirrors, added on top of the built-ins
    "disable_defaults": False,
    "mirror_strategy": "failover",
    "pin": "",
    "threads": "auto",
    "verify": "size",
    "order": "size-asc",
    "name_policy": None,          # None -> platform default (see validate)
    "lang": "",
    "chunk_size": 0,
    "chunk_threads": 4,
    "timeout": 60.0,
    "retries": 6,
    "rotate_every": 0,
}

# config key -> CLI attribute name (``--mirror`` is singular on purpose)
ARG_NAMES = {
    "mirrors": "mirror",
    "disable_defaults": "disable_defaults",
    "mirror_strategy": "mirror_strategy",
    "pin": "pin",
    "threads": "threads",
    "verify": "verify",
    "order": "order",
    "name_policy": "name_policy",
    "chunk_size": "chunk_size",
    "chunk_threads": "chunk_threads",
    "timeout": "timeout",
    "retries": "retries",
    "rotate_every": "rotate_every",
    "lang": "lang",
}

ENUMS = {
    "verify": ("none", "size", "sha1"),
    "lang": ("", "en", "zh"),
    "order": ("size-asc", "size-desc", "path"),
    "name_policy": ("keep", "fullwidth", "skip", "raise"),
    "mirror_strategy": ("failover", "rotate", "pin"),
}



class ConfigError(ValueError):
    """Malformed or contradictory configuration."""


def user_config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "plaingh" / FILENAME


def candidates() -> list[Path]:
    """Where a config file is looked for, in order."""
    return [Path.cwd() / FILENAME, user_config_path()]


def read_text(path: Path) -> str:
    """Read a config file whatever a Windows editor saved it as.

    ``plaingh`` itself always writes UTF-8 without a BOM, but files touched by
    PowerShell (BOM) or Notepad in ANSI mode (GBK on a Chinese system) would
    otherwise fail to parse with a cryptic TOML error.
    """
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text(encoding="gbk", errors="replace")


def discover() -> Path | None:
    for path in candidates():
        if path.is_file():
            return path
    return None


def load(path: str | None = None) -> tuple[dict, Path | None]:
    """Return ``(settings, source)``; ``settings`` already validated."""
    if path:
        target = Path(path).expanduser()
        if not target.is_file():
            raise ConfigError("config file not found: %s" % target)
        return validate(parse(read_text(target))), target
    found = discover()
    if found is None:
        return validate({}), None
    return validate(parse(read_text(found))), found


# ------------------------------------------------------------------ parsing
def parse(text: str) -> dict:
    """Parse the config file (``tomllib`` when available, else a small subset)."""
    text = text.lstrip("\ufeff")      # PowerShell writes a BOM; TOML does not allow it
    if _toml is not None:
        try:
            return _toml.loads(text)
        except Exception as exc:  # noqa: BLE001 - reported as ConfigError
            raise ConfigError("invalid TOML: %s" % exc) from exc
    return _mini_toml(text)  # pragma: no cover - Python 3.10 only


def _strip_comment(text: str) -> str:
    """Drop a trailing ``# comment`` while respecting quoted, escaped strings."""
    quote = None
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if quote == '"' and char == "\\":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char == "#":
            return text[:index]
    return text


def _parse_value(raw: str):
    value = raw.strip()
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_value(part) for part in _split_list(inner)]
    if value[:1] in ("'", '"'):
        quote = value[0]
        if not value.endswith(quote) or len(value) < 2:
            raise ConfigError("unterminated string: %r" % raw)
        inner = value[1:-1]
        return inner if quote == "'" else _unescape(inner)
    low = value.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        raise ConfigError("unsupported value: %r" % raw) from None


ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "r": "\r", "t": "\t"}


def _unescape(text: str) -> str:
    """Decode the escapes this project's writer emits (TOML basic strings)."""
    if "\\" not in text:
        return text
    out = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            nxt = text[index + 1]
            out.append(ESCAPES.get(nxt, nxt))
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _split_list(inner: str) -> list[str]:
    """Split a TOML array body on top-level commas (quotes and escapes aware)."""
    parts, current, quote, escaped = [], [], None, False
    for char in inner:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if quote == '"' and char == "\\":
            current.append(char)
            escaped = True
            continue
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
            current.append(char)
        elif char == ",":
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current))
    return [part for part in (p.strip() for p in parts) if part]


def _mini_toml(text: str) -> dict:  # pragma: no cover - Python 3.10 only
    """Fallback parser for Python 3.10, where ``tomllib`` does not exist.

    Handles what this project writes and what users reasonably edit: comments,
    blank lines, quoted and bare strings, ints/floats/booleans, and — crucially —
    **arrays spanning several lines**, which the starter template uses.
    """
    text = text.lstrip("\ufeff")
    data: dict = {}
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        index += 1
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            continue                      # [section] headers are flattened
        key, separator, raw = line.partition("=")
        if not separator:
            raise ConfigError("line %d: expected key = value" % index)
        key = key.strip().strip('"')

        # Keep pulling lines until every bracket opened here is closed again.
        while raw.count("[") > raw.count("]") or raw.count("{") > raw.count("}"):
            if index >= len(lines):
                raise ConfigError("unterminated array for key %r" % key)
            raw += " " + _strip_comment(lines[index]).strip()
            index += 1

        data[key] = _parse_value(_strip_comment(raw).strip())
    return data


# --------------------------------------------------------------- validation
def validate(raw: dict) -> dict:
    settings = dict(DEFAULTS)
    for key, value in (raw or {}).items():
        if key not in DEFAULTS:
            raise ConfigError("unknown config key %r (known: %s)"
                              % (key, ", ".join(sorted(DEFAULTS))))
        settings[key] = value

    # Platform default: Windows has to rewrite names, POSIX must not touch them.
    if settings["name_policy"] is None:
        settings["name_policy"] = paths.default_name_policy()

    for key, allowed in ENUMS.items():
        if settings[key] not in allowed:
            raise ConfigError("config %s must be one of %s, got %r"
                              % (key, ", ".join(allowed), settings[key]))

    mirrors = settings["mirrors"]
    if isinstance(mirrors, str):
        mirrors = [mirrors]
    if not isinstance(mirrors, (list, tuple)):
        raise ConfigError("config mirrors must be a list of strings")
    settings["mirrors"] = [str(item) for item in mirrors]

    threads = settings["threads"]
    if threads != "auto":
        try:
            threads = int(threads)
        except (TypeError, ValueError):
            raise ConfigError("config threads must be a number or 'auto'") from None
        if threads < 1:
            raise ConfigError("config threads must be >= 1")
    settings["threads"] = threads

    for key in ("chunk_size", "chunk_threads", "retries", "rotate_every"):
        try:
            settings[key] = int(settings[key])
        except (TypeError, ValueError):
            raise ConfigError("config %s must be an integer" % key) from None
        if settings[key] < 0:
            raise ConfigError("config %s must be >= 0" % key)

    try:
        settings["timeout"] = float(settings["timeout"])
    except (TypeError, ValueError):
        raise ConfigError("config timeout must be a number") from None
    if settings["timeout"] <= 0:
        raise ConfigError("config timeout must be > 0")

    settings["disable_defaults"] = bool(settings["disable_defaults"])

    if not isinstance(settings["pin"], str):
        raise ConfigError("config pin must be a string")
    return settings


# ------------------------------------------------------------------ helpers
def apply(args) -> list[str]:
    """Fill unset CLI options from config/defaults; return what came from config."""
    if getattr(args, "no_config", False):
        settings, source = validate({}), None
    else:
        settings, source = load(getattr(args, "config", None))
    used: list[str] = []
    for key, attr in ARG_NAMES.items():
        if getattr(args, attr, None) is None:
            setattr(args, attr, settings[key])
            if source is not None:
                used.append(key)
    if getattr(args, "pin", None) and not getattr(args, "mirror_strategy", None):
        args.mirror_strategy = "pin"
    args.config_source = str(source) if source else ""
    args._settings = settings        # subcommands may need a default (e.g. verify mode)
    return used



def _quote(value) -> str:
    """Escape a value for a TOML basic string."""
    text = str(value)
    text = (text.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t"))
    return '"%s"' % text


def dump(settings: dict) -> str:
    """Render settings back to TOML (the subset this project uses)."""
    lines = ["# plaingh configuration - written by `plaingh config`", ""]
    for key, value in settings.items():
        if key not in DEFAULTS:
            continue
        if isinstance(value, bool):
            lines.append("%s = %s" % (key, "true" if value else "false"))
        elif isinstance(value, (int, float)):
            lines.append("%s = %s" % (key, value))
        elif isinstance(value, (list, tuple)):
            lines.append("%s = [%s]" % (key, ", ".join(_quote(item) for item in value)))
        else:
            lines.append("%s = %s" % (key, _quote(value)))
    return "\n".join(lines) + "\n"


def write_settings(path: str, settings: dict) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump(settings), encoding="utf-8")


def read_raw(path: str | None = None) -> tuple[dict, Path | None]:
    """Load the config file without validation (used by ``plaingh config``)."""
    if path:
        target = Path(path).expanduser()
        if not target.is_file():
            raise ConfigError("config file not found: %s" % target)
        return parse(read_text(target)), target
    found = discover()
    if found is None:
        return {}, None
    return parse(read_text(found)), found

def add_mirror_spec(spec: str, path: str | None = None) -> tuple[Path, list[str]]:
    """Append a mirror spec to the config file, creating it when needed."""
    if path and not Path(path).expanduser().is_file():
        raw, source = {}, None
    else:
        raw, source = read_raw(path)
    mirrors = raw.get("mirrors")
    if isinstance(mirrors, str):
        mirrors = [mirrors]
    mirrors = list(mirrors or [])
    if spec not in mirrors:
        mirrors.append(spec)
    raw["mirrors"] = mirrors
    settings = {**validate({}), **raw}
    settings["mirrors"] = mirrors
    validate(settings)
    # Reject a spec the downloader could not use, before it reaches the file.
    from . import mirrors as mirrors_mod
    for spec in mirrors:
        try:
            mirrors_mod.parse_spec(spec)
        except mirrors_mod.MirrorSpecError as exc:
            raise ConfigError(str(exc)) from exc
    target = source or (Path(path).expanduser() if path else user_config_path())
    write_settings(str(target), settings)
    return Path(target), mirrors


def write_template(path: str) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE, encoding="utf-8")
    return target


TEMPLATE = """# plaingh configuration — everything here is optional.
# Precedence: command line > this file > built-in defaults.

# Mirrors to use, in the order you want them tried.  Each entry is either a
# built-in name or "name=URL_TEMPLATE" (the template must contain {path}).
# Built-ins: gh-proxy.org, gh-proxy.com, ghm.078465.xyz, direct, jsdelivr
# Extra mirrors, ADDED on top of the built-in ones (gh-proxy.org, gh-proxy.com,
# ghm.078465.xyz, direct, jsdelivr).  Set disable_defaults = true to use only
# the entries below.
mirrors = [
    "gh-proxy.org",
    "gh-proxy.com",
]

disable_defaults = false

# failover = fastest healthy mirror wins (default)
# rotate   = spread files across healthy mirrors, in list order
# pin      = use only `pin` below, ignore measurements
mirror_strategy = "failover"
pin = ""

# Workers: a number, or "auto" to hill-climb between 8 and 64 connections.
threads = "auto"

# Existing-file check: none | size | sha1
verify = "size"

# Download order: size-asc | size-desc | path
order = "size-asc"

# Windows-illegal names: fullwidth | skip | raise
name_policy = "fullwidth"

# Split single files across connections (0 disables; needs Range support).
chunk_size = 0
chunk_threads = 4

# Switch to the next mirror after this many bytes (0 disables).
rotate_every = 0

timeout = 60.0
retries = 6
"""
