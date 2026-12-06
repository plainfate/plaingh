"""Single-file HTTP transfer: retries, atomic replace, optional chunking.

Two facts drive this module:

* a proxy may accept the connection and then dribble or stall, so every read
  has a timeout and the whole attempt has a retry budget;
* without ``Range`` support a partial file is worthless, therefore downloads
  land in ``*.part`` and are only renamed once the byte count matches exactly.
"""

from __future__ import annotations

import os
import socket
import threading
import time
import urllib.error
import urllib.request

from .paths import long_path, mkdirs_for

from ._version import __version__

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) plaingh/" + __version__
CHUNK = 256 * 1024

BLOCKED = "blocked"    # 403/404: proxy refuses this path
HTTP = "http"          # other non-2xx
NETWORK = "network"    # timeout, reset, DNS
SIZE = "size"          # byte count mismatch
OTHER = "other"


class FetchError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int = 0):
        super().__init__(message)
        self.kind = kind
        self.status = status


def _open(url: str, timeout: float, extra: dict | None = None):
    headers = {"User-Agent": UA, "Accept-Encoding": "identity"}
    if extra:
        headers.update(extra)
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def _stream(response, handle, limit: int | None = None,
            stop: threading.Event | None = None) -> int:
    total = 0
    while True:
        if stop is not None and stop.is_set():
            raise FetchError(OTHER, "cancelled")
        if limit is not None and total >= limit:
            break
        size = CHUNK if limit is None else min(CHUNK, limit - total)
        if size <= 0:
            break
        chunk = response.read(size)
        if not chunk:
            break
        handle.write(chunk)
        total += len(chunk)
    return total


def download(url: str, dest: str, size: int, retries: int = 6, timeout: float = 60.0,
             chunk_size: int = 0, chunk_threads: int = 4, stop: threading.Event | None = None) -> int:
    """Fetch ``url`` into ``dest``; return bytes written. Raises :class:`FetchError`."""
    dest = long_path(dest)
    mkdirs_for(dest)
    if chunk_size and size > chunk_size * 2:
        return _download_chunked(url, dest, size, chunk_size, chunk_threads, retries, timeout, stop)

    tmp = dest + ".part"
    last: FetchError | None = None
    for attempt in range(retries):
        if stop is not None and stop.is_set():
            raise FetchError(OTHER, "cancelled")
        try:
            with _open(url, timeout) as response, open(tmp, "wb") as handle:
                got = _stream(response, handle, stop=stop)
            if got != size:
                raise FetchError(SIZE, "expected %d bytes, got %d" % (size, got))
            os.replace(tmp, dest)
            return got
        except FetchError as exc:
            last = exc
        except urllib.error.HTTPError as exc:
            kind = BLOCKED if exc.code in (401, 403, 404) else HTTP
            last = FetchError(kind, "HTTP %d" % exc.code, exc.code)
            if kind == BLOCKED:
                raise last          # retrying will not help
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (ConnectionRefusedError, socket.gaierror)):
                # Firewall/blocked host: another mirror is the answer, not a retry.
                raise FetchError(NETWORK, repr(reason)[:120]) from exc
            last = FetchError(NETWORK, repr(exc)[:120])
        except Exception as exc:
            last = FetchError(NETWORK, repr(exc)[:120])
        time.sleep(min(15.0, 1.5 * (attempt + 1)))
    try:
        os.remove(tmp)
    except OSError:
        pass
    raise last or FetchError(OTHER, "unknown failure")


def _download_chunked(url: str, dest: str, size: int, chunk_size: int, threads: int,
                      retries: int, timeout: float, stop: threading.Event | None) -> int:
    """Split one file across connections (only when the mirror honours Range)."""
    ranges = []
    start = 0
    while start < size:
        end = min(start + chunk_size, size) - 1
        ranges.append((start, end))
        start = end + 1

    parts = ["%s.part%d" % (dest, i) for i in range(len(ranges))]
    errors: list[Exception] = []
    lock = threading.Lock()

    def grab(index: int, first: int, last: int) -> None:
        part = parts[index]
        want = last - first + 1
        for attempt in range(retries):
            if stop is not None and stop.is_set():
                return
            try:
                with _open(url, timeout, {"Range": "bytes=%d-%d" % (first, last)}) as response:
                    with open(part, "wb") as handle:
                        got = _stream(response, handle, want, stop=stop)
                if got != want:
                    raise FetchError(SIZE, "chunk %d: %d/%d" % (index, got, want))
                return
            except Exception as exc:  # noqa: BLE001 - recorded and retried
                with lock:
                    errors.append(exc)
                time.sleep(1.5 * (attempt + 1))
        with lock:
            errors.append(FetchError(OTHER, "chunk %d gave up" % index))

    def cleanup() -> None:
        for path in parts + [dest + ".part"]:
            try:
                os.remove(path)
            except OSError:
                pass

    workers = []
    for index, (first, last) in enumerate(ranges):
        worker = threading.Thread(target=grab, args=(index, first, last), daemon=True)
        worker.start()
        workers.append(worker)
        if len(workers) >= threads:
            for done in workers:
                done.join()
            workers = []
    for done in workers:
        done.join()

    # A failed chunk leaves its .partN behind; never let assembly trip over a
    # missing file or report a bare FileNotFoundError to the caller.
    if errors:
        cleanup()
        first_error = errors[0]
        kind = getattr(first_error, "kind", OTHER)
        raise FetchError(kind, "chunk failed: %s" % (first_error,))
    missing = [part for part in parts if not os.path.exists(part)]
    if missing:
        cleanup()
        raise FetchError(SIZE, "chunk output missing (%d of %d)" % (len(missing), len(parts)))

    tmp = dest + ".part"
    try:
        with open(tmp, "wb") as out:
            for part in parts:
                with open(part, "rb") as handle:
                    while True:
                        block = handle.read(1 << 20)
                        if not block:
                            break
                        out.write(block)
                os.remove(part)
        if os.path.getsize(tmp) != size:
            raise FetchError(SIZE, "assembled size mismatch")
        os.replace(tmp, dest)
    except Exception:
        cleanup()
        raise
    return size
