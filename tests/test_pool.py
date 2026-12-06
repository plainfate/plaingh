"""Integration test: the pool against a local HTTP server (no network needed)."""

import http.server
import os
import sys
import tempfile
import threading
import unittest
from functools import partial

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import fetch, mirrors, pool
from plaingh.api import Entry
from plaingh.verify import blob_sha1


class ThrottleTest(unittest.TestCase):
    def test_target_is_clamped_and_active_counts(self):
        throttle = pool.Throttle(2, lo=1, hi=4)
        self.assertTrue(throttle.acquire())
        self.assertTrue(throttle.acquire())
        self.assertEqual(throttle.active, 2)
        throttle.set_target(99)
        self.assertEqual(throttle.target, 4)
        throttle.set_target(0)
        self.assertEqual(throttle.target, 1)
        throttle.release()
        throttle.release()
        self.assertEqual(throttle.active, 0)


class Server:
    def __init__(self, root):
        handler = partial(http.server.SimpleHTTPRequestHandler, directory=root)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _FixedHandler(http.server.BaseHTTPRequestHandler):
    payload = b""

    def do_GET(self):  # noqa: N802 - http.server API
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)

    def log_message(self, *args):  # silence the test output
        pass


class FixedServer:
    """Answers every GET with the same bytes, so illegal names can be tested."""

    def __init__(self, payload):
        handler = type("H", (_FixedHandler,), {"payload": payload})
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ControlTest(unittest.TestCase):
    def _downloader(self, tmp):
        mirror_set = mirrors.MirrorSet("o", "r", "main", specs=["a=http://a.example/{path}"],
                                          include_defaults=False)
        downloader = pool.Downloader([], tmp, mirror_set, threads="auto", quiet=True)
        return downloader

    def test_set_workers_clamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            self.assertEqual(downloader.set_workers(12), 12)
            self.assertEqual(downloader.set_workers(0), 1)
            self.assertEqual(downloader.set_workers(999), downloader.worker_count)

    def test_control_file_changes_threads(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            control = os.path.join(tmp, "ctl")
            with open(control, "w", encoding="utf-8") as handle:
                handle.write("threads 12\n")
            message = downloader.mirrors.apply_control(control, extra=downloader._control)
            self.assertIn("threads set to 12", message)
            self.assertEqual(downloader.throttle.target, 12)

    def test_control_file_pauses(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            control = os.path.join(tmp, "ctl")
            with open(control, "w", encoding="utf-8") as handle:
                handle.write("pause\n")
            downloader.mirrors.apply_control(control, extra=downloader._control)
            self.assertTrue(downloader.paused.is_set())


class LfsTest(unittest.TestCase):
    POINTER = (b"version https://git-lfs.github.com/spec/v1\n"
               b"oid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\n"
               b"size 12345\n")

    def _downloader(self, tmp):
        mirror_set = mirrors.MirrorSet("o", "r", "main", specs=["a=http://a/{path}"],
                                       include_defaults=False)
        return pool.Downloader([], tmp, mirror_set, threads=1, quiet=True)

    def test_pointer_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            path = os.path.join(tmp, "big.bin")
            with open(path, "wb") as handle:
                handle.write(self.POINTER)
            downloader._check_lfs(path, Entry("big.bin", len(self.POINTER), "0" * 40))
            self.assertEqual(downloader.stats.lfs, ["big.bin"])

    def test_real_file_is_not_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            path = os.path.join(tmp, "small.txt")
            with open(path, "wb") as handle:
                handle.write(b"just a normal file\n")
            downloader._check_lfs(path, Entry("small.txt", 19, "0" * 40))
            self.assertEqual(downloader.stats.lfs, [])

    def test_big_files_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            path = os.path.join(tmp, "huge.bin")
            with open(path, "wb") as handle:
                handle.write(b"x" * 4096)
            downloader._check_lfs(path, Entry("huge.bin", 4096, "0" * 40))
            self.assertEqual(downloader.stats.lfs, [])

    def test_lfs_list_is_written_and_read(self):
        from plaingh import state

        with tempfile.TemporaryDirectory() as tmp:
            downloader = self._downloader(tmp)
            downloader.files = [Entry("a.bin", 1, "0" * 40)]
            downloader.stats.lfs = ["a.bin", "b/c.bin"]
            downloader._write_reports()
            self.assertEqual(state.read_lfs(tmp), ["a.bin", "b/c.bin"])


class DownloaderTest(unittest.TestCase):
    def setUp(self):
        self.src = tempfile.TemporaryDirectory()
        self.dst = tempfile.TemporaryDirectory()
        payloads = {
            "docs/a.txt": b"alpha\n",
            "docs/sub/b.bin": b"beta" * 5000,
            "docs/sub/c.txt": b"gamma\n",
        }
        for rel, data in payloads.items():
            path = os.path.join(self.src.name, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(data)
        self.payloads = payloads
        self.server = Server(self.src.name)
        self.spec = "local=http://127.0.0.1:%d/{path}" % self.server.port

    def tearDown(self):
        self.server.close()
        self.src.cleanup()
        self.dst.cleanup()

    def _entries(self, extra=False):
        entries = [Entry(rel, len(data), blob_sha1(data)) for rel, data in self.payloads.items()]
        if extra:
            entries.append(Entry("docs/missing.txt", 10, "0" * 40))
        return entries

    def test_downloads_everything_and_resumes(self):
        mirror_set = mirrors.MirrorSet("o", "r", "main", specs=[self.spec],
                                        include_defaults=False).probe("docs/a.txt")
        self.assertTrue(mirror_set.healthy, mirror_set.describe())

        stats = pool.Downloader(self._entries(), self.dst.name, mirror_set, threads=3,
                                verify="sha1", quiet=True).run()
        self.assertEqual(stats.files_failed, 0)
        self.assertEqual(stats.files_done, 3)
        for rel, data in self.payloads.items():
            with open(os.path.join(self.dst.name, *rel.split("/")), "rb") as handle:
                self.assertEqual(handle.read(), data)

        # Second run must skip everything (resume by size/sha).
        again = pool.Downloader(self._entries(), self.dst.name, mirror_set, threads=2,
                                verify="sha1", quiet=True).run()
        self.assertEqual(again.files_skipped, 3)
        self.assertEqual(again.files_done, 0)

    def test_missing_file_is_reported_not_fatal(self):
        mirror_set = mirrors.MirrorSet("o", "r", "main", specs=[self.spec],
                                        include_defaults=False).probe("docs/a.txt")
        stats = pool.Downloader(self._entries(extra=True), self.dst.name, mirror_set,
                                threads=3, verify="size", quiet=True).run()
        self.assertEqual(stats.files_failed, 1)
        self.assertEqual(stats.files_done, 3)
        report = os.path.join(self.dst.name, pool.STATE_DIR, pool.FAILED_FILE)
        self.assertTrue(os.path.exists(report))
        with open(report, encoding="utf-8") as handle:
            self.assertIn("docs/missing.txt", handle.read())

    def test_illegal_names_are_renamed_and_mapped(self):
        # A name Windows cannot store: the server answers any path with fixed bytes.
        entry = Entry("docs/bad *name*.txt", 4, blob_sha1(b"abcd"))
        server = FixedServer(b"abcd")
        try:
            spec = "local=http://127.0.0.1:%d/{path}" % server.port
            mirror_set = mirrors.MirrorSet("o", "r", "main", specs=[spec], include_defaults=False).probe("docs/x.txt")
            stats = pool.Downloader([entry], self.dst.name, mirror_set, threads=1,
                                    verify="size", quiet=True).run()
        finally:
            server.close()
        self.assertEqual(stats.files_done, 1)
        self.assertTrue(os.path.exists(os.path.join(self.dst.name, "docs", "bad \uff0aname\uff0a.txt")))
        mapping = os.path.join(self.dst.name, pool.STATE_DIR, pool.RENAMED_FILE)
        self.assertTrue(os.path.exists(mapping))


class FetchTest(unittest.TestCase):
    def test_blocked_path_raises_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(fetch.FetchError) as ctx:
                fetch.download("http://127.0.0.1:1/nope", os.path.join(tmp, "x"), 5, retries=1,
                               timeout=2)
            self.assertIn(ctx.exception.kind, (fetch.NETWORK, fetch.HTTP, fetch.BLOCKED))


if __name__ == "__main__":
    unittest.main()
