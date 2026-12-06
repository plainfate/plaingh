"""Command line interface.

Subcommands: get, list, verify, mirrors, doctor, attach, init,
status, resume, sync, clean, repos, config, manifest.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from ._version import __version__
from . import api as api_mod
from . import arghelp
from . import messages
from . import config as config_mod
from . import gitmeta
from . import mirrors as mirrors_mod
from . import pool
from . import state as state_mod
from .paths import display_width, human_bytes, local_path
from .verify import MISSING, OK, SHA, SIZE, check_file

REPO_RE = re.compile(r"([^/]+)/([^/@]+?)(?:\.git)?(?:@([^/]+))?$")

# Chinese is the default: this project is written for Chinese users.
_LANG = os.environ.get("PLAINGH_LANG", "zh")


def m(name: str, **kwargs) -> str:
    return messages.t(_LANG, name, **kwargs)


def force_utf8_streams() -> None:
    """Make stdout/stderr survive a non-UTF-8 console (cp1252, GBK…).

    Windows redirects console output with the locale encoding, so printing
    Chinese help text to a file raised UnicodeEncodeError and killed the
    process.  Reconfiguring to UTF-8 with replacement is the portable fix.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def _prescan_lang(argv: list[str]) -> str | None:
    """Read --lang before argparse builds its help strings."""
    for index, item in enumerate(argv):
        if item == "--lang" and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith("--lang="):
            return item.split("=", 1)[1]
    return None

CARD = m("card", version=__version__)


# ---------------------------------------------------------------- helpers
def parse_repo(text: str) -> tuple[str, str, str | None]:
    """Accept ``owner/repo``, ``owner/repo@ref`` and full GitHub URLs."""
    cleaned = text.strip()
    for prefix in ("https://", "http://"):
        while prefix in cleaned:
            cleaned = cleaned.split(prefix, 1)[1]
    cleaned = cleaned.rstrip("/")
    if cleaned.startswith("github.com/"):
        cleaned = cleaned[len("github.com/"):]
    match = REPO_RE.search(cleaned)
    if not match:
        raise SystemExit("cannot parse repository %r (expected owner/repo)" % (text,))
    owner, repo, ref = match.group(1), match.group(2), match.group(3)
    return owner, repo, ref


def match_paths(entries, include: str | None, exclude: str | None):
    def matches(path: str, patterns: list[str]) -> bool:
        base = path.rsplit("/", 1)[-1]
        for pattern in patterns:
            if "/" in pattern:
                if fnmatch.fnmatch(path, pattern):
                    return True
            elif fnmatch.fnmatch(base, pattern):
                return True
        return False

    inc = [p for p in (include or "").split(",") if p]
    exc = [p for p in (exclude or "").split(",") if p]
    out = []
    for entry in entries:
        if inc and not matches(entry.path, inc):
            continue
        if exc and matches(entry.path, exc):
            continue
        out.append(entry)
    return out


def build_api(args, quiet: bool = False):
    """Resolve the ref and fetch the tree, failing over across API bases."""
    if not quiet:
        print(m("fetching"), flush=True)
    bases = [args.api_mirror] if args.api_mirror else None
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    cache_dir = None if getattr(args, "no_cache", False) else getattr(args, "cache_dir", None)
    return api_mod.connect_tree(args.owner, args.repo, args.ref, bases=bases, token=token,
                                timeout=args.timeout, cache_dir=cache_dir)


def default_ref(api, owner: str, repo: str, ref: str) -> str:
    """Turn ``HEAD`` into a concrete branch name so raw URLs work everywhere."""
    if ref != "HEAD":
        return ref
    try:
        return api._json("/repos/%s/%s" % (owner, repo))["default_branch"]
    except Exception:            # noqa: BLE001 - fall back to master
        return "master"


def make_mirror_set(args, ref: str) -> mirrors_mod.MirrorSet:
    """Build the mirror set: built-ins plus whatever was added, unless disabled."""
    return mirrors_mod.MirrorSet(
        args.owner, args.repo, ref,
        specs=args.mirror or None,
        timeout=args.timeout,
        strategy=args.mirror_strategy or "failover",
        pin=args.pin or None,
        include_defaults=not getattr(args, "disable_defaults", False))


def describe_policy(args) -> str:
    strategy = "pin" if args.pin else (args.mirror_strategy or "failover")
    pinned = (" pinned=%s" % args.pin) if args.pin else ""
    builtin = 0 if getattr(args, "disable_defaults", False) else len(mirrors_mod.DEFAULT_TEMPLATES)
    count = builtin + len(args.mirror or [])
    return m("policy", strategy=strategy, pinned=pinned, count=count)


def free_space(path: str) -> int | None:
    """Free bytes on the volume that will hold ``path`` (walks up to a parent)."""
    probe = os.path.abspath(path)
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def confirm_plan(dest: str, files: int, total: int, yes: bool) -> bool | None:
    """Show what is about to happen; None means "not enough space"."""
    free = free_space(dest)
    def label(text: str) -> str:
        pad = max(0, 10 - display_width(text))
        return "  " + text + " " * pad

    print()
    print(label(m("plan.dest")) + os.path.abspath(dest))
    print(label(m("plan.files")) + str(files))
    print(label(m("plan.size")) + human_bytes(total))
    if free is not None:
        print(label(m("plan.free")) + human_bytes(free))
    if free is not None and free < total:
        print("\n  " + m("plan.nospace", need=human_bytes(total), free=human_bytes(free)))
        print("  " + m("plan.nospace_hint"))
        return None
    if yes or not sys.stdin.isatty():
        return True
    try:
        answer = input("\n  " + m("plan.start")).strip().lower()
    except (EOFError, OSError):
        return True          # no usable stdin: behave like --yes
    return answer in ("", "y", "yes")


# ---------------------------------------------------------------- commands
def cmd_list(args) -> int:
    api, sha, entries = build_api(args)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if args.limit:
        entries = entries[: args.limit]
    if args.json:
        print(json.dumps([{"path": e.path, "size": e.size, "sha": e.sha} for e in entries],
                         ensure_ascii=False, indent=2))
    else:
        for entry in entries:
            print("%12d  %s" % (entry.size, entry.path))
        print("\n%d files, %s" % (len(entries), human_bytes(sum(e.size for e in entries))))
    return 0


def cmd_mirrors(args) -> int:
    if not args.repo:
        rows = [{"name": name, "template": template,
                 "max_size": mirrors_mod.MAX_SIZE.get(name)}
                for name, template in mirrors_mod.DEFAULT_TEMPLATES]
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            print(m("mirrors.builtin"))
            for row in rows:
                limit = row["max_size"]
                print("%-16s %s%s" % (row["name"], row["template"],
                                      ("  (max %s)" % human_bytes(limit)) if limit else ""))
            print("\n" + m("mirrors.hint2"))
            print(m("mirrors.defaults_note"))
        return 0

    api, sha, entries = build_api(args)
    sample = mirrors_mod.pick_sample(entries)
    if sample is None:
        print(m("nothing"), file=sys.stderr)
        return 2

    added = list(getattr(args, "add", None) or [])
    if added:
        args.mirror = list(args.mirror or []) + added
    if not args.json:
        print(m("probe.with", path=sample.path, size=human_bytes(sample.size)) + "\n")
    mirror_set = make_mirror_set(args, args.ref)
    mirror_set.probe(sample.path, sample.size, attempts=1,
                     timeout=min(args.timeout, 10.0))
    if args.json:
        print(json.dumps([{"name": m.name, "ok": m.ok, "rate": round(m.rate, 1),
                           "range": m.range_ok, "note": m.note}
                          for m in mirror_set.mirrors], indent=2))
    else:
        print(mirror_set.describe())
        print("\n" + describe_policy(args))

    if added and getattr(args, "save", False):
        for spec in added:
            try:
                target, _ = config_mod.add_mirror_spec(spec, getattr(args, "config", None))
                print(m("mirror.saved", spec=spec, path=str(target)))
            except config_mod.ConfigError as exc:
                print(m("err.config", err=exc), file=sys.stderr)
                return 2
    return 0


def _download_entries(args, api, ref, entries, dest: str, remember: bool = True) -> int:
    """Probe mirrors, run the downloader and report. Shared by get/sync/resume."""
    mirror_set = make_mirror_set(args, ref)
    sample = mirrors_mod.pick_sample(entries)
    if args.no_probe:
        for mirror in mirror_set.mirrors:
            mirror.ok = True
            mirror.note = "unprobed"
    else:
        print(m("probing", count=len(mirror_set.mirrors)), flush=True)

        def report(mirror):
            state = ("%6.1f KB/s" % (mirror.rate / 1024)) if mirror.ok else (mirror.note or "unavailable")
            print("  %-16s %s" % (mirror.name, state), flush=True)

        # Fast pass first: a mirror that cannot answer in a few seconds is not
        # worth blocking the download for.  Only a total wipeout triggers a
        # patient second pass.
        mirror_set.probe(sample.path, sample.size, attempts=1,
                         timeout=min(args.timeout, 6.0), on_result=report)
        if not mirror_set.healthy:
            print(m("probe.retry"), flush=True)
            mirror_set.probe(sample.path, sample.size, attempts=2,
                             timeout=min(args.timeout, 12.0), on_result=report)
    if args.pin:
        pinned = mirror_set.by_name(args.pin)
        if pinned is None or not pinned.ok:
            print(m("mirrors.pin_dead", name=args.pin,
                    note=pinned.note if pinned else "unknown"), file=sys.stderr)
            return 3
    if not mirror_set.healthy:
        print(m("mirrors.none") + "\n" + mirror_set.describe(), file=sys.stderr)
        print(m("mirrors.none_hint"), file=sys.stderr)
        return 3
    if not args.quiet:
        if args.chunk_size and not mirror_set.supports_range():
            print("note: no mirror honours Range — chunked mode disabled", flush=True)
            args.chunk_size = 0

    control_path = args.control_file
    if control_path is None:
        control_path = os.path.join(dest, pool.STATE_DIR, mirrors_mod.CONTROL_FILE)
    elif control_path.lower() in ("none", "off", ""):
        control_path = None

    downloader = pool.Downloader(
        entries, dest, mirror_set, api=api, owner=args.owner, repo=args.repo,
        threads=args.threads, verify=args.verify, retries=args.retries, timeout=args.timeout,
        order=args.order, name_policy=args.name_policy, chunk_size=args.chunk_size,
        chunk_threads=args.chunk_threads, quiet=args.quiet, log_path=args.log,
        control_path=control_path, rotate_every=args.rotate_every,
        lang=args.lang or _LANG)
    if remember:
        state_mod.write_run(dest, {
            "repo": "%s/%s" % (args.owner, args.repo),
            "ref": ref,
            "dest": os.path.abspath(dest),
            "include": arghelp.join_globs(args.include),
            "exclude": arghelp.join_globs(args.exclude),
            "min_size": args.min_size,
            "max_size": args.max_size,
            "threads": args.threads,
            "verify": args.verify,
            "order": args.order,
            "name_policy": args.name_policy,
            "mirror": args.mirror,
            "mirror_strategy": args.mirror_strategy,
            "pin": args.pin,
            "chunk_size": args.chunk_size,
            "retries": args.retries,
            "files": len(entries),
            "bytes": sum(e.size for e in entries),
        })
    print(m("start"), flush=True)
    stats = downloader.run()

    print("\n" + stats.summary(_LANG))
    print("%s: %s" % (m("done.location"), os.path.abspath(dest)))
    if stats.lfs:
        print(m("lfs.warn", count=len(stats.lfs),
                path=os.path.join(dest, pool.STATE_DIR, pool.LFS_FILE)))
        print(m("lfs.hint"))
    if stats.failures:
        report = os.path.join(dest, pool.STATE_DIR, pool.FAILED_FILE)
        print(m("done.failed", count=len(stats.failures), path=report))
        print(m("done.retry_hint"))
        return 1
    return 0


def _get_args(**overrides) -> argparse.Namespace:
    """A Namespace carrying every option ``cmd_get`` expects (for resume/sync)."""
    base = dict(
        dest=None, ref="HEAD", include=None, exclude=None, limit=0, timeout=60.0,
        token=None, api_mirror=None,
        cache_dir=os.path.join(tempfile.gettempdir(), "plaingh-cache"), no_cache=False,
        config=None, no_config=False, mirror=None, mirror_strategy=None, pin=None,
        threads=None, verify=None, yes=True, retry_failed=False, no_probe=False,
        dry_run=False, quiet=False, lang=None, log=None, min_size=0, max_size=0,
        order=None, name_policy=None, retries=None, chunk_size=None,
        chunk_threads=None, rotate_every=None, control_file=None, owner="", repo="",
    )
    base.update(overrides)
    return argparse.Namespace(**base)


def _fill_defaults(args) -> None:
    """Give a subcommand the options it does not declare but the pipeline needs."""
    for key, value in vars(_get_args()).items():
        if not hasattr(args, key):
            setattr(args, key, value)


def _human_table(rows, headers) -> str:
    """Simple aligned table (CJK aware)."""
    widths = [display_width(h) for h in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], display_width(str(cell)))
    out = []
    header = "  ".join(str(h) + " " * (widths[i] - display_width(str(h)))
                       for i, h in enumerate(headers))
    out.append(header)
    out.append("  ".join("-" * w for w in widths))
    for row in rows:
        out.append("  ".join(str(c) + " " * (widths[i] - display_width(str(c)))
                             for i, c in enumerate(row)))
    return "\n".join(out)


def cmd_get(args) -> int:
    dest = args.dest or args.repo
    api, sha, entries = build_api(args, quiet=args.quiet)
    ref = default_ref(api, args.owner, args.repo, args.ref)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if args.min_size:
        entries = [e for e in entries if e.size >= args.min_size]
    if args.max_size:
        entries = [e for e in entries if e.size <= args.max_size]
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2
    if args.limit:
        entries = entries[: args.limit]

    if args.retry_failed:
        report = os.path.join(dest, pool.STATE_DIR, pool.FAILED_FILE)
        if not os.path.exists(report):
            print(m("retry.nolist", path=report), file=sys.stderr)
            return 2
        with open(report, encoding="utf-8-sig") as handle:   # tolerate a BOM
            wanted = {line.split("\t", 1)[0].strip() for line in handle if line.strip()}
        entries = [e for e in entries if e.path in wanted]
        if not entries:
            print(m("retry.empty"))
            return 0
        print(m("retrying", count=len(entries)), flush=True)

    total = sum(e.size for e in entries)
    print(m("get.header", repo=args.repo, ref=ref, files=len(entries),
            size=human_bytes(total), policy=describe_policy(args)), flush=True)
    if args.dry_run:
        for entry in entries:
            print("%12d  %s" % (entry.size, entry.path))
        return 0

    decision = confirm_plan(dest, len(entries), total, args.yes)
    if decision is None:
        return 4
    if not decision:
        print(m("plan.cancelled"))
        return 0

    return _download_entries(args, api, ref, entries, dest)


def cmd_verify(args) -> int:
    api, sha, entries = build_api(args)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))

    # A partial download (--include/--max-size/--limit) must not turn into
    # "thousands of files missing": check what was actually requested.
    selected_path = os.path.join(args.dest, pool.STATE_DIR, pool.SELECTED_FILE)
    if not args.all and os.path.exists(selected_path):
        try:
            with open(selected_path, encoding="utf-8") as handle:
                wanted = {line.strip() for line in handle if line.strip()}
        except OSError:
            wanted = set()
        if wanted:
            entries = [e for e in entries if e.path in wanted]
            print(m("verify.subset", count=len(entries)), flush=True)

    if args.limit:
        entries = entries[: args.limit]
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2

    def check(entry):
        path = local_path(args.dest, entry.path)
        mode = args.check or getattr(args, "_settings", {}).get("verify") or "size"
        return entry, check_file(path, entry.size, entry.sha, mode)

    workers = args.threads
    if workers in (None, "auto"):
        workers = min(32, (os.cpu_count() or 4) * 2)
    workers = max(1, int(workers))

    started = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool_:
        results = list(pool_.map(check, entries))

    problems = [(state, entry) for entry, state in results if state != OK]
    if args.json:
        print(json.dumps({
            "checked": len(results),
            "ok": len(results) - len(problems),
            "problems": [{"state": state, "path": entry.path, "size": entry.size}
                         for state, entry in problems],
        }, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    total_bytes = sum(entry.size for entry, state in results if state == OK)
    print(m("verify.summary", checked=len(results), ok=len(results) - len(problems),
            bytes=human_bytes(total_bytes), bad=len(problems), secs=time.time() - started))
    for state, entry in problems[:20]:
        label = {MISSING: "missing", SIZE: "size-mismatch", SHA: "sha-mismatch"}.get(state, state)
        print("  %-13s %s (%s)" % (label, entry.path[:100], human_bytes(entry.size)))
    if len(problems) > 20:
        print("  … and %d more" % (len(problems) - 20))
    if problems:
        print(m("verify.hint"))
    return 0 if not problems else 1


def cmd_doctor(args) -> int:
    """一条命令回答"为什么用不了"。"""
    problems = 0

    def line(mark: str, text: str, hint: str = "") -> None:
        nonlocal problems
        label = {"OK": m("doctor.ok"), "WARN": m("doctor.warn"), "FAIL": m("doctor.fail")}[mark]
        if mark == "FAIL":
            problems += 1
        print("%-4s %s" % (label, text))
        if hint:
            print("     " + m("doctor.next", hint=hint))

    version_ok = sys.version_info >= (3, 10)
    line("OK" if version_ok else "FAIL",
         m("doctor.python", value=sys.version.split()[0]),
         "" if version_ok else m("doctor.hint_python"))

    git = shutil.which("git")
    line("OK" if git else "WARN",
         m("doctor.git", value=git or m("doctor.notfound")),
         "" if git else m("doctor.hint_git"))

    found = config_mod.discover()
    line("OK" if found else "WARN",
         m("doctor.config", value=str(found) if found else m("doctor.config_none")),
         "" if found else m("doctor.hint_config"))

    free = free_space(os.getcwd())
    if free is not None:
        mark = "OK" if free > 5 * 1024**3 else "WARN"
        line(mark, m("doctor.disk", free=human_bytes(free), where=os.getcwd()),
             "" if mark == "OK" else m("doctor.hint_disk"))

    if getattr(args, "owner", None):
        print("\n" + m("doctor.api"))
        for base in api_mod.API_BASES:
            started = time.time()
            try:
                client = api_mod.GitHubApi(base, token=args.token, timeout=8.0, retries=1)
                client.commit(args.owner, args.repo, args.ref)
                line("OK", "%s (%.1fs)" % (base, time.time() - started))
            except Exception as exc:      # noqa: BLE001
                text = str(exc)
                if "rate limit" in text.lower():
                    line("WARN", "%s (%s)" % (base, text[:60]), m("doctor.hint_rate"))
                else:
                    line("FAIL", "%s (%s)" % (base, text[:60]), m("doctor.hint_api"))

        print("\n" + m("doctor.mirrors"))
        try:
            api, sha, entries = api_mod.connect_tree(
                args.owner, args.repo, args.ref, token=args.token, timeout=args.timeout)
            sample = mirrors_mod.pick_sample(entries)
            mirror_set = make_mirror_set(args, args.ref)
            if sample:
                mirror_set.probe(sample.path, sample.size, attempts=1,
                                 timeout=min(args.timeout, 10.0))
            for mirror in mirror_set.mirrors:
                if mirror.ok:
                    line("OK", "%-16s %8.1f KB/s  range=%s"
                         % (mirror.name, mirror.rate / 1024, mirror.range_ok))
                else:
                    line("WARN", "%-16s %s" % (mirror.name, mirror.note or m("doctor.notfound")),
                         m("doctor.hint_mirror"))
            dead = [item for item in mirror_set.mirrors if not item.ok]
            if len(dead) >= 3:
                line("WARN", m("doctor.mirrors_dead", count=len(dead)),
                     m("doctor.hint_mirrors"))
        except Exception as exc:          # noqa: BLE001
            line("FAIL", m("doctor.tree_fail", err=str(exc)[:80]), m("doctor.hint_tree"))
    else:
        print("\n" + m("doctor.skip"))
        print("     " + m("doctor.tip"))

    print("\n" + m("doctor.problems", count=problems))
    return 0 if problems == 0 else 1


def cmd_attach(args) -> int:
    """Give an already-downloaded tree its git metadata back."""
    dest = args.dest or args.repo
    if args.force and not args.yes and sys.stdin.isatty():
        print(m("attach.confirm", path=os.path.abspath(dest)))
        try:
            if input("  continue? [y/N] ").strip().lower() not in ("y", "yes"):
                print("cancelled")
                return 0
        except (EOFError, OSError):
            pass
    remote = args.remote or "https://github.com/%s/%s.git" % (args.owner, args.repo)
    if not args.quiet:
        print(m("attach.start", remote=remote), flush=True)
    counts = gitmeta.attach(dest, remote, ref=args.ref, force=args.force)
    print(gitmeta.describe(counts))
    return 0


def cmd_init(args) -> int:
    target = args.path
    if os.path.exists(target) and not args.force:
        print("%s already exists (use --force to overwrite)" % target, file=sys.stderr)
        return 1
    written = config_mod.write_template(target)
    print("wrote %s" % written)
    print("next: edit it, then run `plaingh get owner/repo -o DIR`")
    return 0


# ---------------------------------------------------------------- argparse
# ---------------------------------------------------------------- status
def cmd_status(args) -> int:
    root = args.dest or "."
    info = state_mod.read_run(root)
    if info is None:
        found = state_mod.find_run(root)
        if found:
            root, info = found
    manifest = state_mod.read_manifest(root)
    selected = state_mod.read_selected(root)
    failures = state_mod.read_failures(root)

    if info is None and manifest is None and not selected:
        print(m("status.none", path=os.path.abspath(root)), file=sys.stderr)
        print(m("status.none_hint"), file=sys.stderr)
        return 2

    entries = []
    if manifest:
        entries = [api_mod.Entry(f.get("path", ""), f.get("size", 0), f.get("sha1", ""))
                   for f in manifest.get("files", []) if f.get("path")]
    result = None
    present = missing = changed = 0
    bytes_present = bytes_missing = 0
    if entries:
        result = state_mod.scan(root, entries, "size")
        present, missing, changed = len(result["ok"]), len(result["missing"]), len(result["changed"])
        bytes_present, bytes_missing = result["bytes_ok"], result["bytes_missing"]
    elif selected:
        for rel in selected:
            if os.path.exists(local_path(root, rel)):
                present += 1
            else:
                missing += 1

    disk_bytes, disk_files = state_mod.disk_usage(root)
    payload = {
        "dest": os.path.abspath(root),
        "repo": (info or {}).get("repo") or (manifest or {}).get("repo") or "",
        "ref": (info or {}).get("ref") or (manifest or {}).get("ref") or "",
        "files": len(entries) or len(selected),
        "present": present,
        "missing": missing,
        "changed": changed,
        "bytes_present": bytes_present,
        "bytes_missing": bytes_missing,
        "disk_bytes": disk_bytes,
        "disk_files": disk_files,
        "failed": len(failures),
        "last_run": (info or {}).get("updated") or (manifest or {}).get("created") or "",
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    rows = [
        (m("status.repo"), payload["repo"] or "-"),
        (m("status.dest"), payload["dest"]),
        (m("status.files"), m("status.files_value", total=payload["files"], present=present,
                              missing=missing, changed=changed)),
        (m("status.size"),
         m("status.size_value", present=human_bytes(bytes_present),
           missing=human_bytes(bytes_missing)) if entries else "—"),
        (m("status.failed"), str(len(failures))),
        (m("status.disk"), "%s / %d" % (human_bytes(disk_bytes), disk_files)),
        (m("status.lfs"), str(len(state_mod.read_lfs(root)))),
        (m("status.last"), payload["last_run"] or "-"),
    ]
    width = max(display_width(row[0]) for row in rows)
    for key, value in rows:
        print("  %s%s" % (key + " " * (width - display_width(key) + 2), value))
    if missing or changed:
        print("\n" + m("status.hint_repair"))
    return 0


# ---------------------------------------------------------------- resume
def cmd_resume(args) -> int:
    found = state_mod.find_run(args.dest or ".")
    if found is None:
        print(m("resume.none"), file=sys.stderr)
        print(m("resume.none_hint"), file=sys.stderr)
        return 2
    root, info = found
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    try:
        owner, repo, _ = parse_repo(info.get("repo", ""))
    except SystemExit:
        print(m("resume.bad", info=info.get("repo")), file=sys.stderr)
        return 2

    overrides = dict(
        owner=owner, repo=repo, dest=root, ref=info.get("ref") or "HEAD",
        min_size=info.get("min_size") or 0, max_size=info.get("max_size") or 0,
        threads=info.get("threads"), verify=info.get("verify"), order=info.get("order"),
        name_policy=info.get("name_policy"), mirror=info.get("mirror"),
        mirror_strategy=info.get("mirror_strategy"), pin=info.get("pin"),
        chunk_size=info.get("chunk_size"), retries=info.get("retries"),
        quiet=args.quiet, log=args.log, dry_run=args.dry_run,
        no_probe=args.no_probe, yes=not args.ask,
    )
    for key in ("include", "exclude"):
        value = info.get(key)
        overrides[key] = [value] if value else None
    print(m("resume.start", repo=info.get("repo", "?"), dest=os.path.abspath(root)), flush=True)
    return cmd_get(_get_args(**overrides))


# ---------------------------------------------------------------- sync
def cmd_sync(args) -> int:
    _fill_defaults(args)
    dest = args.dest or args.repo
    api, sha, entries = build_api(args)
    ref = default_ref(api, args.owner, args.repo, args.ref)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if args.min_size:
        entries = [e for e in entries if e.size >= args.min_size]
    if args.max_size:
        entries = [e for e in entries if e.size <= args.max_size]
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2

    mode = args.check or "size"
    result = state_mod.scan(dest, entries, mode)
    added, updated = result["missing"], result["changed"]
    orphans = state_mod.orphans(dest, entries) if os.path.isdir(dest) else []

    # Deletion happens before the report so the numbers describe what really
    # happened; a JSON run never deletes without an explicit --yes.
    deleted: list[str] = []
    if args.delete and orphans and not args.dry_run:
        if args.yes:
            approved = True
        elif args.json:
            approved = False
        else:
            print("\n" + m("sync.delete_prompt", count=len(orphans)))
            try:
                approved = input("  " + m("plan.start")).strip().lower() in ("", "y", "yes")
            except (EOFError, OSError):
                approved = False
        if approved:
            for rel in orphans:
                try:
                    os.remove(local_path(dest, rel))
                    deleted.append(rel)
                except OSError:
                    pass

    payload = {
        "dest": os.path.abspath(dest),
        "repo": "%s/%s" % (args.owner, args.repo),
        "ref": ref,
        "added": len(added),
        "updated": len(updated),
        "unchanged": len(result["ok"]),
        "removable": len(orphans),
        "removed": len(deleted),
        "bytes_needed": result["bytes_missing"],
    }
    if args.json:
        payload["files"] = {"added": [e.path for e in added],
                            "updated": [e.path for e in updated],
                            "removable": orphans,
                            "removed": deleted}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if args.dry_run or not (added or updated):
            return 0
    else:
        print(m("sync.header", repo=payload["repo"], ref=ref), flush=True)
        print("  " + m("sync.counts", added=len(added), updated=len(updated),
                       unchanged=len(result["ok"]), removed=len(orphans)))
        if deleted:
            print("  " + m("sync.deleted", count=len(deleted)))
        if added or updated:
            print("  " + m("sync.need", size=human_bytes(result["bytes_missing"])))
        if args.dry_run:
            for entry in (added + updated)[: args.limit or len(added + updated)]:
                print("  %12d  %s" % (entry.size, entry.path))
            return 0

    todo = added + updated
    if not todo:
        print(m("sync.uptodate"))
        state_mod.write_manifest(dest, payload["repo"], ref, sha, entries)
        return 0

    decision = confirm_plan(dest, len(todo), result["bytes_missing"], args.yes)
    if decision is None:
        return 4
    if not decision:
        print(m("plan.cancelled"))
        return 0

    code = _download_entries(args, api, ref, todo, dest, remember=False)
    state_mod.write_manifest(dest, payload["repo"], ref, sha, entries)
    return code


# ---------------------------------------------------------------- clean
def cmd_clean(args) -> int:
    root = args.dest or "."
    if not os.path.isdir(root):
        print(m("status.none", path=os.path.abspath(root)), file=sys.stderr)
        return 2

    parts, freed = [], 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != pool.STATE_DIR]
        for name in files:
            if ".part" in name and (name.endswith(".part") or name.rsplit(".part", 1)[-1].isdigit()):
                full = os.path.join(base, name)
                try:
                    freed += os.path.getsize(full)
                except OSError:
                    pass
                parts.append(full)

    state_files = []
    if args.state:
        for name in (state_mod.RUN_FILE, state_mod.MANIFEST_FILE,
                     state_mod.SELECTED_FILE, "failed.txt", "renamed.txt"):
            full = os.path.join(state_mod.state_dir(root), name)
            if os.path.exists(full):
                state_files.append(full)

    cache_dir = os.path.join(tempfile.gettempdir(), "plaingh-cache")
    cache_hit = args.cache and os.path.isdir(cache_dir)

    payload = {"dest": os.path.abspath(root), "part_files": len(parts),
               "bytes": freed, "state_files": len(state_files), "cache": bool(cache_hit)}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(m("clean.header", dest=payload["dest"]))
        print("  " + m("clean.parts", count=len(parts), size=human_bytes(freed)))
        if args.state:
            print("  " + m("clean.state", count=len(state_files)))
        if args.cache:
            print("  " + m("clean.cache", path=cache_dir))

    if not (parts or state_files or cache_hit):
        print(m("clean.nothing"))
        return 0
    if not args.yes and not args.json:
        try:
            if input("  " + m("clean.confirm")).strip().lower() not in ("", "y", "yes"):
                print(m("plan.cancelled"))
                return 0
        except (EOFError, OSError):
            pass

    removed = 0
    for full in parts + state_files:
        try:
            os.remove(full)
            removed += 1
        except OSError:
            pass
    if cache_hit:
        shutil.rmtree(cache_dir, ignore_errors=True)
    if not args.json:
        print(m("clean.done", count=removed, size=human_bytes(freed)))
    return 0


# ---------------------------------------------------------------- repos
def cmd_repos(args) -> int:
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    bases = [args.api_mirror] if args.api_mirror else None
    api = api_mod.connect_owner(args.owner, bases=bases, token=token, timeout=args.timeout)
    rows = api.list_repos(args.owner, limit=args.limit, sort=args.sort)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print(m("repos.none", owner=args.owner))
        return 0
    table = [[r["name"], human_bytes(r["size_kb"] * 1024), r["default_branch"], r["updated"]]
             for r in rows]
    print(m("repos.header", owner=args.owner, count=len(rows)))
    print(_human_table(table, [m("repos.col_name"), m("repos.col_size"),
                               m("repos.col_branch"), m("repos.col_updated")]))
    print("\n" + m("repos.hint", owner=args.owner))
    return 0


# ---------------------------------------------------------------- config
def cmd_config(args) -> int:
    action = args.action
    target = args.file or getattr(args, "config", None)
    if action == "path":
        found = config_mod.discover() if not target else None
        path = str(found or (target or config_mod.user_config_path()))
        print(path)
        return 0

    # `set`/`unset` may create the file; reading it is only mandatory otherwise.
    if action in ("set", "unset") and target and not os.path.exists(target):
        raw, source = {}, None
    else:
        try:
            raw, source = config_mod.read_raw(target)
        except config_mod.ConfigError as exc:
            print(m("err.config", err=exc), file=sys.stderr)
            return 2

    if action == "show":
        settings = config_mod.validate(raw)
        if args.json:
            print(json.dumps(settings, ensure_ascii=False, indent=2))
            return 0
        print(m("config.source", path=str(source) if source else m("config.none")))
        width = max(display_width(k) for k in settings)
        for key, value in settings.items():
            print("  %s%s" % (key + " " * (width - display_width(key) + 2), value))
        return 0

    if action == "get":
        if args.key not in config_mod.DEFAULTS:
            print(m("config.unknown", key=args.key), file=sys.stderr)
            return 2
        print(raw.get(args.key, config_mod.DEFAULTS[args.key]))
        return 0

    if action in ("set", "unset"):
        if args.key not in config_mod.DEFAULTS:
            print(m("config.unknown", key=args.key), file=sys.stderr)
            return 2
        if action == "unset":
            raw.pop(args.key, None)
        else:
            if args.value is None:
                print(m("config.need_value", key=args.key), file=sys.stderr)
                return 2
            try:
                raw[args.key] = config_mod._parse_value(args.value)
            except config_mod.ConfigError:
                raw[args.key] = args.value
            config_mod.validate(raw)          # reject nonsense before writing
        path = str(source or target or config_mod.user_config_path())
        config_mod.write_settings(path, {**config_mod.validate({}), **raw})
        print(m("config.written", key=args.key, path=path))
        return 0

    print(m("config.usage"), file=sys.stderr)
    return 2


# ---------------------------------------------------------------- manifest
def cmd_manifest(args) -> int:
    dest = args.dest or args.repo
    api, sha, entries = build_api(args)
    ref = default_ref(api, args.owner, args.repo, args.ref)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2
    repo = "%s/%s" % (args.owner, args.repo)

    if args.check:
        old = state_mod.read_manifest(dest)
        if old is None:
            print(m("manifest.no_old", path=dest), file=sys.stderr)
            return 2
        before = {f["path"]: f for f in old.get("files", []) if f.get("path")}
        after = {e.path: e for e in entries}
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        changed = sorted(p for p in set(after) & set(before)
                         if after[p].sha and before[p].get("sha1")
                         and after[p].sha != before[p]["sha1"])
        payload = {"added": len(added), "removed": len(removed), "changed": len(changed),
                   "unchanged": len(set(after) & set(before)) - len(changed),
                   "added_paths": added[:50], "removed_paths": removed[:50],
                   "changed_paths": changed[:50]}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(m("manifest.check", repo=repo, added=payload["added"],
                    removed=payload["removed"], changed=payload["changed"],
                    unchanged=payload["unchanged"]))
        return 0 if not (added or removed or changed) else 1

    data = {
        "repo": repo, "ref": ref, "commit": sha,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": [{"path": e.path, "size": e.size, "sha1": e.sha} for e in entries],
    }
    if args.output:
        target = args.output
        os.makedirs(os.path.dirname(os.path.abspath(target)) or ".", exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    else:
        state_mod.write_manifest(dest, repo, ref, sha, entries)
        target = os.path.join(state_mod.state_dir(dest), state_mod.MANIFEST_FILE)

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(m("manifest.written", count=len(entries),
                size=human_bytes(sum(e.size for e in entries)), path=target))
    return 0


def build_parser(advanced: bool = False) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plaingh",
        description="Parallel, resumable downloader for GitHub repository trees "
                    "(built for throttled mirrors).",
        epilog="Exit codes: 0 ok · 1 some files failed · 2 bad arguments/config · "
               "3 no usable mirror · 4 not enough disk space · 130 interrupted. "
               "Config: ./plaingh.toml or %s" % config_mod.user_config_path())

    def opt(target, *flags, adv=False, **kwargs):
        if adv and not advanced:
            kwargs["help"] = argparse.SUPPRESS
        if "help" in kwargs and isinstance(kwargs["help"], str):
            kwargs["help"] = m(kwargs["help"]) if kwargs["help"].startswith("help.") else kwargs["help"]
        target.add_argument(*flags, **kwargs)

    opt(parser, "--version", action="version", version="plaingh " + __version__)
    opt(parser, "--lang", choices=messages.LANGS, default=None, help="help.lang")
    opt(parser, "--help-all", action="store_true",
        help="show every option, including advanced ones")

    def common(sub):
        opt(sub, "repo", help="help.repo")
        opt(sub, "--ref", default="HEAD", help="help.ref")
        opt(sub, "--include", action="append", default=None, metavar="GLOB",
            help="help.include")
        opt(sub, "--exclude", action="append", default=None, metavar="GLOB",
            help="help.exclude")
        opt(sub, "--limit", type=int, default=0, help="help.limit")
        opt(sub, "--timeout", type=float, default=None, help="help.timeout")
        opt(sub, "--token", "-T", default=None,
            help="GitHub token (or GITHUB_TOKEN)")
        opt(sub, "--api-mirror", default=None,
            help="help.api_mirror")
        opt(sub, "--cache-dir", default=os.path.join(tempfile.gettempdir(), "plaingh-cache"),
            adv=True, help="where to cache tree listings (default: %(default)s)")
        opt(sub, "--no-cache", action="store_true", adv=True,
            help="ignore and skip the tree cache")
        opt(sub, "--version", action="version", version="plaingh " + __version__)
        opt(sub, "--config", default=None, adv=True, help="config file to read (default: auto)")
        opt(sub, "--no-config", action="store_true", adv=True,
            help="ignore any config file")

    def mirror_options(sub):
        opt(sub, "--mirror", "--mirrors", dest="mirror", action="append", default=None,
            metavar="NAME=URL",
            help="help.mirror")
        opt(sub, "--mirror-strategy", default=None, choices=mirrors_mod.STRATEGIES,
            help="help.strategy")
        opt(sub, "--pin", default=None, metavar="NAME",
            help="help.pin")
        opt(sub, "--no-default-mirrors", dest="disable_defaults", action="store_true",
            default=None, help="help.no_default_mirrors")

    subs = parser.add_subparsers(dest="command")
    parser._plaingh_subs = []

    get = subs.add_parser(
        "get",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="download a tree")
    common(get)
    mirror_options(get)
    opt(get, "-o", "-d", "--dest", default=None, metavar="DIR",
        help="help.dest")
    opt(get, "--threads", "-j", default=None, help="help.threads")
    opt(get, "--verify", choices=("none", "size", "sha1"), default=None,
        help="help.verify")
    opt(get, "--yes", "-y", action="store_true", help="help.yes")
    opt(get, "--retry-failed", action="store_true",
        help="help.retry_failed")
    opt(get, "--no-probe", action="store_true",
        help="help.no_probe")
    opt(get, "--dry-run", "-n", action="store_true", help="help.dry_run")
    opt(get, "--quiet", "-q", action="store_true", help="help.quiet")
    opt(get, "--lang", choices=("en", "zh"), default=None,
        help="help.lang")
    opt(get, "--log", "-l", default=None, metavar="FILE", help="help.log")
    opt(get, "--min-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.min_size")
    opt(get, "--max-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.max_size")
    opt(get, "--order", choices=("size-asc", "size-desc", "path"), default=None, adv=True,
        help="download order (default: smallest first)")
    opt(get, "--name-policy", choices=("keep", "fullwidth", "skip", "raise"), default=None,
        adv=True, help="how to handle names the OS cannot store (default: platform)")
    opt(get, "--retries", type=int, default=None, adv=True)
    opt(get, "--chunk-size", type=arghelp.parse_size, default=None, adv=True,
        help="bytes per chunk for Range-capable mirrors (0 = one stream per file)")
    opt(get, "--chunk-threads", type=int, default=None, adv=True)
    opt(get, "--rotate-every", type=arghelp.parse_size, default=None, metavar="SIZE",
        adv=True,
        help="switch to the next mirror after this many bytes")
    opt(get, "--control-file", default=None, metavar="PATH", adv=True,
        help="file watched for live 'switch NAME' / 'strategy NAME' commands "
             "(default: DEST/%s/%s)" % (pool.STATE_DIR, mirrors_mod.CONTROL_FILE))
    get.epilog = (
        "examples:\n"
        "  plaingh get owner/repo                     # into ./repo\n"
        "  plaingh get owner/repo -o D:\\data -y      # pick the directory, no prompt\n"
        "  plaingh get owner/repo --include '*.pdf'    # only PDFs\n"
        "  plaingh get owner/repo --max-size 50M       # skip large files\n"
        "  plaingh get owner/repo -j 32 -q             # 32 workers, quiet\n"
        "  plaingh get owner/repo --retry-failed       # only what failed last time\n")
    get.set_defaults(func=cmd_get)

    listing = subs.add_parser("list", help="list the tree without downloading")
    common(listing)
    opt(listing, "--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    verify = subs.add_parser(
        "verify",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="compare a local directory with the remote tree")
    common(verify)
    opt(verify, "-d", "--dest", default=".", metavar="DIR", help="directory to check")
    opt(verify, "--check", "--mode", dest="check", choices=("size", "sha1"), default=None,
        help="how to compare: size (fast) or sha1 (reads everything)")
    opt(verify, "--verify", dest="check", choices=("size", "sha1"),
        help=argparse.SUPPRESS)          # kept for scripts written before 1.3
    opt(verify, "--threads", "-j", default=None,
        help="parallel hashing threads (default: 8)")
    opt(verify, "--json", action="store_true", help="help.json")
    opt(verify, "--all", action="store_true",
        help="check the whole repository, not just what the last download selected")
    verify.epilog = (
        "examples:\n"
        "  plaingh verify owner/repo -d repo            # compare sizes (seconds)\n"
        "  plaingh verify owner/repo -d repo --check sha1   # compare contents\n")
    verify.set_defaults(func=cmd_verify)

    mirrors = subs.add_parser("mirrors", help="show or probe mirror endpoints")
    opt(mirrors, "repo", nargs="?", help="owner/repo to probe with")
    opt(mirrors, "--ref", default="HEAD")
    opt(mirrors, "--json", action="store_true")
    opt(mirrors, "--timeout", type=float, default=None)
    opt(mirrors, "--token", default=None)
    opt(mirrors, "--api-mirror", default=None)
    opt(mirrors, "--cache-dir", default=os.path.join(tempfile.gettempdir(), "plaingh-cache"))
    opt(mirrors, "--no-cache", action="store_true")
    opt(mirrors, "--config", default=None)
    opt(mirrors, "--no-config", action="store_true")
    mirror_options(mirrors)
    opt(mirrors, "--add", action="append", default=None, metavar="NAME=URL",
        help="help.mirror_add")
    opt(mirrors, "--save", action="store_true",
        help="help.mirror_save")
    mirrors.epilog = (
        "examples:\n"
        "  plaingh mirrors owner/repo                                   # test the built-ins\n"
        "  plaingh mirrors owner/repo --add 'mine=https://host/{path}'  # test a new one\n"
        "  plaingh mirrors owner/repo --add 'mine=https://host/{path}' --save   # and keep it\n")
    mirrors.set_defaults(func=cmd_mirrors)

    doctor = subs.add_parser("doctor", help="check python, git, API, mirrors and disk")
    opt(doctor, "repo", nargs="?", help="owner/repo to test the network with")
    opt(doctor, "--ref", default="HEAD")
    opt(doctor, "--timeout", type=float, default=None)
    opt(doctor, "--token", default=None)
    opt(doctor, "--api-mirror", default=None)
    opt(doctor, "--mirror", "--mirrors", dest="mirror", action="append", default=None)
    opt(doctor, "--pin", default=None)
    opt(doctor, "--mirror-strategy", default=None)
    opt(doctor, "--json", action="store_true", help="help.json")
    doctor.set_defaults(func=cmd_doctor, cache_dir=None, no_cache=True)

    attach = subs.add_parser("attach", help="add .git to a tree downloaded by plaingh")
    common(attach)
    opt(attach, "-d", "--dest", default=None,
        help="directory holding the downloaded tree (default: ./<repo>)")
    opt(attach, "--remote", default=None,
        help="help.remote")
    opt(attach, "--force", action="store_true", help="help.force")
    opt(attach, "--yes", action="store_true", help="help.yes")
    opt(attach, "--quiet", action="store_true")
    attach.set_defaults(func=cmd_attach, mirror=None)

    status = subs.add_parser("status", help="show what a directory already contains")
    opt(status, "-d", "--dest", default=".", metavar="DIR", help="directory to inspect")
    opt(status, "--json", action="store_true", help="help.json")
    status.set_defaults(func=cmd_status, mirror=None)

    resume = subs.add_parser("resume", help="continue the last download in a directory")
    opt(resume, "-d", "--dest", default=".", metavar="DIR", help="directory to resume")
    opt(resume, "--json", action="store_true", help="help.json")
    opt(resume, "--ask", action="store_true", help="ask before starting")
    opt(resume, "--dry-run", "-n", action="store_true", help="help.dry_run")
    opt(resume, "--no-probe", action="store_true", help="help.no_probe")
    opt(resume, "--quiet", "-q", action="store_true", help="help.quiet")
    opt(resume, "--log", "-l", default=None, metavar="FILE", help="help.log")
    resume.set_defaults(func=cmd_resume, mirror=None)

    sync = subs.add_parser(
        "sync",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="download only new or changed files")
    common(sync)
    mirror_options(sync)
    opt(sync, "-o", "-d", "--dest", default=None, metavar="DIR", help="help.dest")
    opt(sync, "--check", choices=("size", "sha1"), default=None, help="help.sync_check")
    opt(sync, "--delete", action="store_true", help="help.sync_delete")
    opt(sync, "--threads", "-j", default=None, help="help.threads")
    opt(sync, "--yes", "-y", action="store_true", help="help.yes")
    opt(sync, "--dry-run", "-n", action="store_true", help="help.dry_run")
    opt(sync, "--no-probe", action="store_true", help="help.no_probe")
    opt(sync, "--min-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.min_size")
    opt(sync, "--max-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.max_size")
    opt(sync, "--quiet", "-q", action="store_true", help="help.quiet")
    opt(sync, "--json", action="store_true", help="help.json")
    sync.epilog = (
        "examples:\n"
        "  plaingh sync owner/repo -d D:\\mirror        # fetch what changed\n"
        "  plaingh sync owner/repo -d D:\\mirror -n     # show the plan only\n"
        "  plaingh sync owner/repo -d D:\\mirror --delete   # also drop removed files\n")
    sync.set_defaults(func=cmd_sync)

    clean = subs.add_parser("clean", help="remove .part leftovers and stale state")
    opt(clean, "-d", "--dest", default=".", metavar="DIR", help="directory to clean")
    opt(clean, "--state", action="store_true",
        help="also delete .plaingh/run.json, manifest, failed/renamed lists")
    opt(clean, "--cache", action="store_true", help="also clear the tree cache")
    opt(clean, "--yes", "-y", action="store_true", help="do not ask")
    opt(clean, "--json", action="store_true", help="help.json")
    clean.set_defaults(func=cmd_clean, mirror=None)

    repos = subs.add_parser("repos", help="list the repositories of a user or org")
    opt(repos, "owner", help="GitHub user or organisation")
    opt(repos, "--limit", type=int, default=30, help="how many to list (default: 30)")
    opt(repos, "--sort", choices=("updated", "pushed", "full_name", "created"), default="updated",
        help="sort order (default: updated)")
    opt(repos, "--json", action="store_true", help="help.json")
    opt(repos, "--token", "-T", default=None, help="GitHub token (or GITHUB_TOKEN)")
    opt(repos, "--api-mirror", default=None, help="help.api_mirror")
    opt(repos, "--timeout", type=float, default=None, help="help.timeout")
    repos.set_defaults(func=cmd_repos, mirror=None)

    cfg = subs.add_parser("config", help="show or edit plaingh.toml")
    opt(cfg, "action", choices=("show", "get", "set", "unset", "path"),
        help="show | get KEY | set KEY VALUE | unset KEY | path")
    opt(cfg, "key", nargs="?", help="configuration key")
    opt(cfg, "value", nargs="?", help="new value")
    opt(cfg, "--file", default=None, metavar="PATH", help="config file to edit")
    opt(cfg, "--json", action="store_true", help="help.json")
    cfg.set_defaults(func=cmd_config, mirror=None)

    manifest = subs.add_parser("manifest", help="write or compare a file manifest")
    common(manifest)
    opt(manifest, "-o", "-d", "--dest", default=None, metavar="DIR", help="help.dest")
    opt(manifest, "--output", default=None, metavar="FILE",
        help="write the manifest here instead of DEST/.plaingh/manifest.json")
    opt(manifest, "--check", action="store_true",
        help="compare the remote tree with the stored manifest")
    opt(manifest, "--json", action="store_true", help="help.json")
    manifest.set_defaults(func=cmd_manifest, mirror=None)

    init = subs.add_parser("init", help="write a starter plaingh.toml")
    opt(init, "path", nargs="?", default=config_mod.FILENAME)
    opt(init, "--force", action="store_true")
    init.set_defaults(func=cmd_init, mirror=None)

    parser._plaingh_subs = [get, listing, verify, mirrors, doctor, attach, init,
                         status, resume, sync, clean, repos, cfg, manifest]
    return parser


def main(argv: list[str] | None = None) -> int:
    global _LANG
    force_utf8_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(CARD)
        return 0
    if "--help-all" in argv:
        build_parser(advanced=True).print_help()
        for sub in getattr(build_parser(advanced=True), "_plaingh_subs", []):
            print("\n" + "=" * 78)
            sub.print_help()
        return 0

    preset = _prescan_lang(argv)
    if preset in messages.LANGS:
        _LANG = preset
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "func", None) is None:
        parser.print_help()
        return 0

    try:
        config_mod.apply(args)
    except config_mod.ConfigError as exc:
        print(m("err.config", err=exc), file=sys.stderr)
        print(m("err.config_hint"), file=sys.stderr)
        return 2

    if args.lang and args.lang != _LANG:
        _LANG = args.lang
        parser = build_parser()          # rebuild so help/errors use the chosen language
        args = parser.parse_args(argv)
        config_mod.apply(args)

    if getattr(args, "repo", None):
        args.owner, args.repo, ref_from_url = parse_repo(args.repo)
        if ref_from_url and args.ref == "HEAD":
            args.ref = ref_from_url
    if getattr(args, "timeout", None) is None:
        args.timeout = 60.0

    try:
        return args.func(args)
    except api_mod.ApiError as exc:
        print(m("err.api", err=exc), file=sys.stderr)
        print(m("err.api_hint"), file=sys.stderr)
        return 2
    except gitmeta.AttachError as exc:
        print(m("err.attach", err=exc), file=sys.stderr)
        print(m("err.attach_hint"), file=sys.stderr)
        return 2
    except mirrors_mod.MirrorSpecError as exc:
        print(m("err.mirror", err=exc), file=sys.stderr)
        print(m("err.mirror_hint"), file=sys.stderr)
        return 2
    except config_mod.ConfigError as exc:
        print(m("err.config", err=exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + m("interrupted"), file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
