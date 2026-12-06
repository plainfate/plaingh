"""Thin GitHub REST client (stdlib only).

Only three calls are needed to mirror a working tree: resolve a ref, list the
tree recursively (falling back to a BFS when GitHub truncates the response),
and read a blob by sha (used when a proxy refuses a path, e.g. ``*.bak``).
"""

from __future__ import annotations

import base64
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple

UA = "plaingh/1.0 (+https://github.com)"
Entry = namedtuple("Entry", "path size sha")

# Candidate API bases, tried in order. Direct first, then known-working mirrors.
API_BASES = [
    "https://api.github.com",
    "https://gh-proxy.org/https://api.github.com",
    "https://gh-proxy.com/https://api.github.com",
]


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class GitHubApi:
    def __init__(self, base: str = "https://api.github.com", token: str | None = None,
                 timeout: float = 30.0, retries: int = 4):
        self.base = base.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.retries = retries

    # -- plumbing ---------------------------------------------------------
    def _headers(self) -> dict:
        headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        return headers

    def _raw(self, url: str) -> bytes:
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                request = urllib.request.Request(url, headers=self._headers())
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                body = exc.read()[:300].decode("utf-8", "replace")
                if exc.code in (403, 429) and "rate limit" in body.lower():
                    raise ApiError("GitHub API rate limit hit; pass --token or wait. %s" % body,
                                   exc.code) from exc
                if exc.code < 500:
                    raise ApiError("HTTP %d from %s: %s" % (exc.code, url, body), exc.code) from exc
                last = exc
            except Exception as exc:  # timeouts, DNS, TLS, resets
                last = exc
            time.sleep(1.5 * (attempt + 1))
        raise ApiError("request failed after %d tries: %r" % (self.retries, last))

    def _json(self, path: str) -> dict:
        return json.loads(self._raw(self.base + path))

    def _json_slow(self, path: str) -> dict:
        """Same as :meth:`_json` but patient: tree payloads reach megabytes."""
        saved, self.timeout = self.timeout, self.timeout * 3
        try:
            return json.loads(self._raw(self.base + path))
        finally:
            self.timeout = saved

    # -- public -----------------------------------------------------------
    def commit(self, owner: str, repo: str, ref: str) -> str:
        data = self._json("/repos/%s/%s/commits/%s" % (owner, repo, urllib.parse.quote(ref)))
        return data["sha"]

    def tree(self, owner: str, repo: str, ref: str, cache_dir: str | None = None) -> list[Entry]:
        """All blobs reachable from ``ref`` (recursive, BFS fallback, optional cache)."""
        cache_path = None
        if cache_dir:
            try:
                os.makedirs(cache_dir, exist_ok=True)
                cache_path = os.path.join(cache_dir, "%s_%s_%s.json" % (owner, repo, ref))
                if time.time() - os.path.getmtime(cache_path) < 24 * 3600:
                    with open(cache_path, encoding="utf-8") as handle:
                        cached = json.load(handle)
                    return [Entry(e["path"], e["size"], e["sha"]) for e in cached]
            except (OSError, ValueError, KeyError):
                cache_path = cache_path if cache_dir else None

        root = self._json_slow("/repos/%s/%s/git/trees/%s?recursive=1"
                               % (owner, repo, urllib.parse.quote(ref)))
        if not root.get("truncated"):
            entries = [Entry(e["path"], e.get("size", 0), e["sha"])
                       for e in root["tree"] if e["type"] == "blob"]
            self._store_cache(cache_path, entries)
            return entries

        # Truncated: walk the tree level by level instead.
        entries: list[Entry] = []
        queue: list[tuple[str, str]] = [("", root["sha"])]
        while queue:
            prefix, sha = queue.pop()
            node = self._json_slow("/repos/%s/%s/git/trees/%s" % (owner, repo, sha))
            for item in node["tree"]:
                path = (prefix + "/" + item["path"]) if prefix else item["path"]
                if item["type"] == "tree":
                    queue.append((path, item["sha"]))
                elif item["type"] == "blob":
                    entries.append(Entry(path, item.get("size", 0), item["sha"]))
        self._store_cache(cache_path, entries)
        return entries

    @staticmethod
    def _store_cache(cache_path: str | None, entries: list[Entry]) -> None:
        if not cache_path:
            return
        try:
            with open(cache_path, "w", encoding="utf-8") as handle:
                json.dump([{"path": e.path, "size": e.size, "sha": e.sha} for e in entries], handle)
        except OSError:
            pass

    def blob(self, owner: str, repo: str, sha: str) -> bytes:
        data = self._json("/repos/%s/%s/git/blobs/%s" % (owner, repo, sha))
        return base64.b64decode(data["content"])


    def list_repos(self, owner: str, limit: int = 100, sort: str = "updated") -> list[dict]:
        """Repositories of a user or organisation (paged)."""
        rows: list[dict] = []
        for kind in ("users", "orgs"):
            page = 1
            try:
                while len(rows) < limit:
                    batch = self._json("/%s/%s/repos?per_page=100&page=%d&sort=%s"
                                       % (kind, urllib.parse.quote(owner), page, sort))
                    if not isinstance(batch, list) or not batch:
                        break
                    for item in batch:
                        rows.append({
                            "name": item.get("name", ""),
                            "full_name": item.get("full_name", ""),
                            "size_kb": item.get("size", 0),
                            "default_branch": item.get("default_branch") or "main",
                            "updated": (item.get("pushed_at") or item.get("updated_at") or "")[:10],
                            "private": bool(item.get("private")),
                            "fork": bool(item.get("fork")),
                            "description": (item.get("description") or "").strip(),
                        })
                        if len(rows) >= limit:
                            break
                    page += 1
                return rows
            except ApiError as exc:
                if exc.status in (404, 403):
                    continue
                raise
        return rows


def connect_owner(owner: str, bases: list[str] | None = None,
                  token: str | None = None, timeout: float = 30.0) -> GitHubApi:
    """Return an API client that can list ``owner``'s repositories."""
    last: Exception | None = None
    for base in (bases or API_BASES):
        api = GitHubApi(base, token=token, timeout=timeout, retries=1)
        try:
            api._json("/users/%s" % urllib.parse.quote(owner))
            return api
        except ApiError as exc:
            last = exc
            try:
                api._json("/orgs/%s" % urllib.parse.quote(owner))
                return api
            except ApiError:
                continue
    raise ApiError("cannot look up %r (last error: %r)" % (owner, last))


def connect(owner: str, repo: str, ref: str, bases: list[str] | None = None,
            token: str | None = None, timeout: float = 30.0) -> tuple[GitHubApi, str]:
    """Return ``(api, commit_sha)`` using the first API base that answers."""
    last: Exception | None = None
    for base in (bases or API_BASES):
        api = GitHubApi(base, token=token, timeout=timeout)
        try:
            return api, api.commit(owner, repo, ref)
        except ApiError as exc:
            last = exc
            continue
    raise ApiError("no GitHub API endpoint reachable (last error: %r)" % (last,))


def connect_tree(owner: str, repo: str, ref: str, bases: list[str] | None = None,
                 token: str | None = None, timeout: float = 30.0,
                 cache_dir: str | None = None) -> tuple[GitHubApi, str, list[Entry]]:
    """Find a working API base fast, then fetch the tree with failover.

    The tree payload is megabytes and is the call most likely to time out, so the
    base that serves the *tree* wins.  Resolving the ref is raced across bases
    with a short timeout: waiting 60 s on a blocked endpoint before falling back
    is the difference between "starts instantly" and "looks hung".
    """
    candidates = list(bases or API_BASES)
    winner: str | None = None
    sha: str | None = None
    last: Exception | None = None

    executor = ThreadPoolExecutor(max_workers=max(1, len(candidates)))
    try:
        futures = {}
        for base in candidates:
            client = GitHubApi(base, token=token, timeout=min(timeout, 8.0), retries=1)
            futures[executor.submit(client.commit, owner, repo, ref)] = base
        for future in as_completed(futures):
            try:
                sha = future.result()
            except Exception as exc:      # noqa: BLE001 - try the next base
                last = exc
                continue
            winner = futures[future]
            break
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    if winner is None or sha is None:
        # The race is only an optimisation: fall back to a patient sequential pass
        # so a momentary burst limit cannot fail the whole command.
        for base in candidates:
            client = GitHubApi(base, token=token, timeout=timeout)
            try:
                sha = client.commit(owner, repo, ref)
                winner = base
                break
            except ApiError as exc:
                last = exc
    if winner is None or sha is None:
        hint = ""
        if last is not None and "rate limit" in str(last).lower():
            hint = " — the API is rate limited, pass --token"
        raise ApiError("no GitHub API endpoint answered (last: %r)%s" % (last, hint))

    order = [winner] + [base for base in candidates if base != winner]
    for base in order:
        client = GitHubApi(base, token=token, timeout=timeout)
        try:
            return client, sha, client.tree(owner, repo, sha, cache_dir=cache_dir)
        except ApiError as exc:
            last = exc
    raise ApiError("no GitHub API endpoint could list the tree (last error: %r)" % (last,))
