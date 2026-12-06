"""Mirror handling: templates, health probing, Range detection, selection policy.

A GitHub mirror is just a URL template.  In mainland China the useful ones are
reverse proxies in front of raw.githubusercontent.com, and they behave very
differently: some throttle a single connection to ~0.1 MB/s, some cap file
size, some block ``.bak`` paths.  This module measures rather than assumes, and
it lets the operator override every decision by hand:

* ``--mirror NAME=URL`` (repeatable) — use exactly these endpoints;
* ``--mirror-strategy failover|rotate|pin`` — how to choose among them;
* ``--pin NAME`` — force one endpoint, ignore measurements;
* a control file — switch strategy or endpoint *while a download is running*.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request

from . import messages
from .paths import display_width, http_path

from ._version import __version__

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) plaingh/" + __version__

RAW = "https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"

# name -> template; placeholders: {owner} {repo} {ref} {path}
DEFAULT_TEMPLATES = [
    ("gh-proxy.org", "https://gh-proxy.org/" + RAW),
    ("gh-proxy.com", "https://gh-proxy.com/" + RAW),
    ("ghm.078465.xyz", "https://ghm.078465.xyz/" + RAW),
    ("direct", RAW),
    ("jsdelivr", "https://cdn.jsdelivr.net/gh/{owner}/{repo}@{ref}/{path}"),
]
BUILTIN = dict(DEFAULT_TEMPLATES)

# Hard limits some mirrors enforce (bytes); None means "no known limit".
MAX_SIZE = {"jsdelivr": 20 * 1024 * 1024}

PROBE_BYTES = 128 * 1024

STRATEGIES = ("failover", "rotate", "pin")

CONTROL_FILE = ".plaingh-control"


class MirrorSpecError(ValueError):
    """A ``--mirror`` value that cannot be understood."""


def parse_spec(spec: str, index: int = 0) -> tuple[str, str]:
    """Turn one ``--mirror`` value into ``(name, template)``.

    Accepted forms::

        gh-proxy.org                                   # built-in by name
        myproxy=https://my.host/{owner}/{repo}/{ref}/{path}
        https://my.host/{owner}/{repo}/{ref}/{path}    # unnamed template
    """
    text = (spec or "").strip()
    if not text:
        raise MirrorSpecError("empty --mirror value")
    name, sep, template = text.partition("=")
    if sep and "://" not in name:
        name = name.strip()
        template = template.strip()
        if not name or not template:
            raise MirrorSpecError("expected NAME=URL, got %r" % (spec,))
        if "{path}" not in template:
            raise MirrorSpecError("mirror template must contain {path}: %r" % (template,))
        return name, template
    if "://" in text:
        if "{path}" not in text:
            raise MirrorSpecError("mirror template must contain {path}: %r" % (text,))
        return "custom-%d" % index, text
    if text in BUILTIN:
        return text, BUILTIN[text]
    raise MirrorSpecError("unknown mirror %r (known: %s)"
                          % (text, ", ".join(BUILTIN)))


def pick_sample(entries, want_min: int = 64 * 1024, want_max: int = 4 * 1024 * 1024):
    """Pick a representative file for probing: 64 KiB–4 MiB when possible.

    Probing with a 12-byte file measures latency, not bandwidth, and makes a
    dead mirror look healthy.
    """
    usable = [e for e in entries if e.size]
    if not usable:
        return None
    band = [e for e in usable if want_min <= e.size <= want_max]
    if band:
        band.sort(key=lambda e: e.size)
        return band[len(band) // 2]
    return max(usable, key=lambda e: e.size)


class Mirror:
    def __init__(self, name: str, template: str, owner: str, repo: str, ref: str):
        self.name = name
        self.template = template
        self.owner = owner
        self.repo = repo
        self.ref = ref
        self.ok = False
        self.rate = 0.0          # bytes/s measured during the probe
        self.range_ok = False    # honours Range: bytes=0-1023
        self.errors = 0
        self.note = ""
        self.served_bytes = 0
        self.served_files = 0

    def url(self, path: str) -> str:
        return self.template.format(owner=self.owner, repo=self.repo, ref=self.ref,
                                    path=http_path(path))

    def supports(self, size: int) -> bool:
        limit = MAX_SIZE.get(self.name)
        return limit is None or size <= limit

    def probe(self, sample_path: str, sample_size: int = 0, timeout: float = 20.0,
              attempts: int = 2) -> "Mirror":
        url = self.url(sample_path)
        for attempt in range(attempts):
            started = time.time()
            try:
                request = urllib.request.Request(url, headers={"User-Agent": UA,
                                                               "Accept-Encoding": "identity"})
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    got = 0
                    while got < PROBE_BYTES:
                        chunk = response.read(min(65536, PROBE_BYTES - got))
                        if not chunk:
                            break
                        got += len(chunk)
                elapsed = max(time.time() - started, 1e-3)
                self.rate = got / elapsed
                self.ok = got > 0 and (sample_size == 0 or got == min(sample_size, PROBE_BYTES))
                self.note = "" if self.ok else "short/empty response (%d bytes)" % got
                if self.ok:
                    break
            except urllib.error.HTTPError as exc:
                self.ok = False
                self.note = "HTTP %d" % exc.code
                if exc.code < 500:
                    break           # 4xx will not get better by retrying
            except Exception as exc:
                self.ok = False
                self.note = repr(exc)[:80]

        # Range support decides whether a single file can be split into chunks.
        # Only meaningful for payloads bigger than the range we ask for.
        self.range_ok = False
        if self.ok and sample_size >= 4096:
            try:
                request = urllib.request.Request(url, headers={"User-Agent": UA,
                                                               "Range": "bytes=0-1023"})
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    self.range_ok = (response.status == 206
                                     and response.headers.get("Content-Range") is not None)
            except Exception:
                self.range_ok = False
        return self

    def __repr__(self) -> str:
        state = "ok" if self.ok else "dead"
        return "<%s %s %.0f KB/s range=%s%s>" % (
            self.name, state, self.rate / 1024, self.range_ok,
            (" " + self.note) if self.note else "")


class NoMirrorError(RuntimeError):
    pass


class MirrorSet:
    """Health-aware mirror scheduler with an explicit, overridable policy."""

    def __init__(self, owner: str, repo: str, ref: str, specs: list[str] | None = None,
                 timeout: float = 20.0, strategy: str = "failover",
                 pin: str | None = None, include_defaults: bool = True):
        self.timeout = timeout
        self.owner, self.repo, self.ref = owner, repo, ref
        self.strategy = strategy if strategy in STRATEGIES else "failover"
        pairs = list(DEFAULT_TEMPLATES) if include_defaults else []
        for index, spec in enumerate(specs or []):
            pairs.append(parse_spec(spec, index))
        seen: dict[str, int] = {}
        self.mirrors: list[Mirror] = []
        for name, template in pairs:
            # Keep names unique so --pin and the control file stay unambiguous.
            if name in seen:
                seen[name] += 1
                name = "%s#%d" % (name, seen[name])
            else:
                seen[name] = 0
            self.mirrors.append(Mirror(name, template, owner, repo, ref))
        self.pinned = pin or ""
        self._cursor = 0
        self._avoid = ""
        self._last: Mirror | None = None
        if self.pinned and not self.by_name(self.pinned):
            raise MirrorSpecError("cannot pin unknown mirror %r (have: %s)"
                                  % (self.pinned, ", ".join(m.name for m in self.mirrors)))
        if self.pinned:
            self.strategy = "pin"

    # -- lookup / policy --------------------------------------------------
    def by_name(self, name: str) -> Mirror | None:
        for mirror in self.mirrors:
            if mirror.name == name:
                return mirror
        return None

    def pin(self, name: str) -> None:
        if not self.by_name(name):
            raise MirrorSpecError("unknown mirror %r (have: %s)"
                                  % (name, ", ".join(m.name for m in self.mirrors)))
        self.pinned = name
        self.strategy = "pin"

    def add(self, name: str, template: str, sample_path: str | None = None,
            sample_size: int = 0, probe_timeout: float | None = None) -> "Mirror":
        """Add a mirror at runtime."""
        name = (name or "").strip()
        template = (template or "").strip()
        if "{path}" not in template:
            raise MirrorSpecError("mirror template must contain {path}")
        if not name:
            name = "custom-%d" % (len(self.mirrors) + 1)
        if self.by_name(name):
            raise MirrorSpecError("mirror %r already exists" % name)
        mirror = Mirror(name, template, self.owner, self.repo, self.ref)
        if sample_path:
            mirror.probe(sample_path, sample_size,
                         timeout=min(probe_timeout or self.timeout, 10.0))
        self.mirrors.append(mirror)
        return mirror

    def set_strategy(self, strategy: str) -> None:
        if strategy not in STRATEGIES:
            raise MirrorSpecError("unknown strategy %r (choose from %s)"
                                  % (strategy, ", ".join(STRATEGIES)))
        self.strategy = strategy
        if strategy != "pin":
            self.pinned = ""

    def advance(self) -> None:
        """Ask the next pick to avoid the mirror just used (``--rotate-every``)."""
        self._avoid = self._last.name if self._last else ""

    # -- health -----------------------------------------------------------
    def probe(self, sample_path: str, sample_size: int = 0, attempts: int = 2,
              timeout: float | None = None, on_result=None) -> "MirrorSet":
        """Probe every mirror in parallel; ``on_result`` fires as each finishes."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        timeout = timeout if timeout is not None else self.timeout
        if not self.mirrors:
            return self
        workers = max(1, min(len(self.mirrors), 8))
        with ThreadPoolExecutor(max_workers=workers) as pool_:
            futures = {pool_.submit(mirror.probe, sample_path, sample_size,
                                    timeout, attempts): mirror
                       for mirror in self.mirrors}
            for future in as_completed(futures):
                mirror = futures[future]
                try:
                    future.result()
                except Exception as exc:      # noqa: BLE001
                    mirror.ok = False
                    mirror.note = repr(exc)[:80]
                if on_result is not None:
                    try:
                        on_result(mirror)
                    except Exception:         # noqa: BLE001
                        pass
        return self

    @property
    def healthy(self) -> list[Mirror]:
        return [m for m in self.mirrors if m.ok]

    def _usable(self, size: int, excluded: set[str]) -> list[Mirror]:
        return [m for m in self.healthy
                if m.supports(size) and m.name not in excluded]

    def pick(self, size: int, exclude: set[str] | None = None) -> Mirror | None:
        """Choose a mirror according to the active strategy."""
        hard = set(exclude or ())
        soft = self._avoid
        self._avoid = ""

        usable = self._usable(size, hard | ({soft} if soft else set()))
        if not usable:                      # never strand a file because of a soft avoid
            usable = self._usable(size, hard)
        if not usable:
            return None

        if self.strategy == "pin":
            pinned = self.by_name(self.pinned)
            chosen = pinned if pinned in usable else None
        elif self.strategy == "rotate":
            order = {mirror.name: index for index, mirror in enumerate(self.mirrors)}
            usable.sort(key=lambda m: order[m.name])
            index = self._cursor % len(usable)
            self._cursor = (index + 1) % len(usable)
            chosen = usable[index]
        else:                               # failover: fastest first, switch on failure
            usable.sort(key=lambda m: -m.rate)
            chosen = usable[0]

        self._last = chosen
        return chosen

    def penalize(self, mirror: Mirror) -> None:
        mirror.errors += 1
        if mirror.errors >= 3:
            mirror.ok = False
            mirror.note = "disabled after %d failures" % mirror.errors

    def supports_range(self) -> bool:
        return any(m.ok and m.range_ok for m in self.mirrors)

    # -- operator control -------------------------------------------------
    def apply_control(self, path: str | None, extra=None) -> str | None:
        """Apply commands from a control file, then truncate it.

        The file makes "switch mirror now" possible without a TTY: while a big
        download runs, write one of these lines into it::

            switch gh-proxy.com      # pin that endpoint
            strategy rotate          # spread load across healthy mirrors
            strategy failover        # back to fastest-wins
            threads 32               # change concurrency live
            pause / resume           # stop or resume handing out files
        """
        if not path:
            return None
        try:
            with open(path, encoding="utf-8-sig") as handle:   # tolerate a BOM
                lines = handle.read().splitlines()
        except OSError:
            return None
        if not lines:
            return None
        applied = []
        for line in lines:
            parts = line.strip().lstrip("\ufeff").split()
            if not parts or parts[0].startswith("#"):
                continue
            command = parts[0].lower()
            try:
                if command == "switch" and len(parts) > 1:
                    self.pin(parts[1])
                    applied.append("pinned %s" % parts[1])
                elif command == "strategy" and len(parts) > 1:
                    self.set_strategy(parts[1])
                    applied.append("strategy %s" % parts[1])
                elif command == "probe":
                    applied.append("probe requested (takes effect on next run)")
                else:
                    handled = extra(command, parts) if extra else None
                    applied.append(handled or ("ignored: %s" % line.strip()))
            except MirrorSpecError as exc:
                applied.append("error: %s" % exc)
        try:
            open(path, "w", encoding="utf-8").close()
        except OSError:
            pass
        return "; ".join(applied) if applied else None

    # -- reporting --------------------------------------------------------
    def describe(self, lang: str = "zh") -> str:
        ok = messages.t(lang, "mirror.ok")
        dead = messages.t(lang, "mirror.dead")
        chunk = messages.t(lang, "mirror.chunk")
        def pad(text: str, width: int) -> str:
            return text + " " * max(0, width - display_width(text))

        lines = []
        for mirror in self.mirrors:
            lines.append("%s %s %10.1f KB/s  %s=%-5s %s" % (
                pad(mirror.name, 18), pad(ok if mirror.ok else dead, 8),
                mirror.rate / 1024, chunk, str(mirror.range_ok), mirror.note))
        return "\n".join(lines)

    def summary(self, lang: str = "zh") -> str:
        """Per-mirror usage table printed at the end of a run."""
        rows = [m for m in self.mirrors if m.served_files]
        if not rows:
            return ""
        def pad(text: str, width: int) -> str:
            return text + " " * max(0, width - display_width(text))

        def rpad(text: str, width: int) -> str:
            return " " * max(0, width - display_width(text)) + text

        out = ["%s %s  %s" % (pad(messages.t(lang, "usage.mirror"), 18),
                              rpad(messages.t(lang, "usage.files"), 5),
                              rpad(messages.t(lang, "usage.bytes"), 10))]
        for mirror in sorted(rows, key=lambda m: -m.served_bytes):
            out.append("%s %5d  %10.1f MiB" % (pad(mirror.name, 18), mirror.served_files,
                                               mirror.served_bytes / 1024**2))
        return "\n".join(out)
