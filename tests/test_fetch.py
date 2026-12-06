"""Transfer-layer tests: chunked downloads, failures and cleanup."""

import http.server
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import fetch

BODY = bytes(range(100))


class RangeHandler(http.server.BaseHTTPRequestHandler):
    """Serves BODY with Range support; one range always fails."""

    def do_GET(self):  # noqa: N802 - http.server API
        spec = self.headers.get("Range", "")
        if "bytes=60-79" in spec:
            self.send_response(500)
            self.end_headers()
            return
        try:
            first, last = (int(part) for part in spec.split("=", 1)[1].split("-"))
        except Exception:                     # noqa: BLE001 - no Range header
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)
            return
        chunk = BODY[first:last + 1]
        self.send_response(206)
        self.send_header("Content-Range", "bytes %d-%d/%d" % (first, last, len(BODY)))
        self.send_header("Content-Length", str(len(chunk)))
        self.end_headers()
        self.wfile.write(chunk)

    def log_message(self, *args):
        pass


class ChunkedTest(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/file.bin" % self.server.server_address[1]
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _leftovers(self):
        return sorted(name for name in os.listdir(self.tmp.name))

    def test_failed_chunk_raises_fetch_error_and_leaves_nothing(self):
        dest = os.path.join(self.tmp.name, "file.bin")
        with self.assertRaises(fetch.FetchError) as ctx:
            fetch.download(self.url, dest, len(BODY), retries=1, timeout=5,
                           chunk_size=20, chunk_threads=2)
        # A raw FileNotFoundError used to escape here while assembling the parts.
        self.assertIsInstance(ctx.exception, fetch.FetchError)
        self.assertEqual(self._leftovers(), [], "chunk temp files leaked")
        self.assertFalse(os.path.exists(dest))

    def test_all_chunks_are_assembled(self):
        dest = os.path.join(self.tmp.name, "ok.bin")

        class OkHandler(RangeHandler):
            def do_GET(self):                 # noqa: N802
                spec = self.headers.get("Range", "")
                first, last = (int(part) for part in spec.split("=", 1)[1].split("-"))
                chunk = BODY[first:last + 1]
                self.send_response(206)
                self.send_header("Content-Range",
                                 "bytes %d-%d/%d" % (first, last, len(BODY)))
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), OkHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/ok.bin" % server.server_address[1]
            fetch.download(url, dest, len(BODY), retries=1, timeout=5,
                           chunk_size=20, chunk_threads=3)
        finally:
            server.shutdown()
            server.server_close()
        with open(dest, "rb") as handle:
            self.assertEqual(handle.read(), BODY)
        self.assertEqual(self._leftovers(), ["ok.bin"])


class PlainDownloadTest(unittest.TestCase):
    def test_size_mismatch_is_reported_and_partial_removed(self):
        class ShortHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):                 # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", "3")
                self.end_headers()
                self.wfile.write(b"abc")

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ShortHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/short.bin" % server.server_address[1]
            with tempfile.TemporaryDirectory() as tmp:
                dest = os.path.join(tmp, "short.bin")
                with self.assertRaises(fetch.FetchError) as ctx:
                    fetch.download(url, dest, 10, retries=1, timeout=5)
                self.assertEqual(ctx.exception.kind, fetch.SIZE)
                self.assertEqual(os.listdir(tmp), [])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
