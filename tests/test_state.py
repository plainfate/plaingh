"""State files: run.json, selected.txt, manifest.json, scanning and orphans."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import api, state


def entry(path, size, sha="0" * 40):
    return api.Entry(path, size, sha)


class RunStateTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(state.read_run(tmp))
            self.assertTrue(state.write_run(tmp, {"repo": "o/r", "ref": "main"}))
            info = state.read_run(tmp)
            self.assertEqual(info["repo"], "o/r")
            self.assertIn("updated", info)

    def test_find_run_walks_upwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            state.write_run(tmp, {"repo": "o/r"})
            deep = os.path.join(tmp, "a", "b")
            os.makedirs(deep)
            found = state.find_run(deep)
            self.assertIsNotNone(found)
            self.assertEqual(os.path.abspath(found[0]), os.path.abspath(tmp))

    def test_find_run_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(state.find_run(tmp))

    def test_selected_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state.write_selected(tmp, ["a.txt", "b/c.txt"])
            self.assertEqual(state.read_selected(tmp), ["a.txt", "b/c.txt"])


class ManifestTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            entries = [entry("a.txt", 3), entry("b.txt", 4)]
            self.assertTrue(state.write_manifest(tmp, "o/r", "main", "abc", entries))
            data = state.read_manifest(tmp)
            self.assertEqual(data["repo"], "o/r")
            self.assertEqual(len(data["files"]), 2)
            self.assertEqual(data["files"][0]["path"], "a.txt")


class ScanTest(unittest.TestCase):
    def test_classifies_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "ok.txt"), "wb") as handle:
                handle.write(b"abc")
            with open(os.path.join(tmp, "short.txt"), "wb") as handle:
                handle.write(b"a")
            entries = [entry("ok.txt", 3), entry("short.txt", 5), entry("gone.txt", 1)]
            result = state.scan(tmp, entries, "size")
            self.assertEqual([e.path for e in result["ok"]], ["ok.txt"])
            self.assertEqual([e.path for e in result["changed"]], ["short.txt"])
            self.assertEqual([e.path for e in result["missing"]], ["gone.txt"])
            self.assertEqual(result["bytes_ok"], 3)
            self.assertEqual(result["bytes_missing"], 6)

    def test_sha1_mode_detects_content_change(self):
        from plaingh.verify import blob_sha1

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.txt"), "wb") as handle:
                handle.write(b"other")
            entries = [entry("a.txt", 5, blob_sha1(b"abcde"))]
            self.assertEqual(len(state.scan(tmp, entries, "size")["ok"]), 1)
            self.assertEqual(len(state.scan(tmp, entries, "sha1")["changed"]), 1)


class OrphanTest(unittest.TestCase):
    def test_ignores_state_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".plaingh"))
            with open(os.path.join(tmp, ".plaingh", "run.json"), "w", encoding="utf-8") as handle:
                handle.write("{}")
            os.makedirs(os.path.join(tmp, "keep"))
            with open(os.path.join(tmp, "keep", "a.txt"), "w", encoding="utf-8") as handle:
                handle.write("x")
            with open(os.path.join(tmp, "extra.txt"), "w", encoding="utf-8") as handle:
                handle.write("x")
            self.assertEqual(state.orphans(tmp, [entry("keep/a.txt", 1)]), ["extra.txt"])


class DiskUsageTest(unittest.TestCase):
    def test_skips_state_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".plaingh"))
            with open(os.path.join(tmp, ".plaingh", "big.json"), "wb") as handle:
                handle.write(b"x" * 100)
            with open(os.path.join(tmp, "a.bin"), "wb") as handle:
                handle.write(b"x" * 10)
            total, count = state.disk_usage(tmp)
            self.assertEqual(total, 10)
            self.assertEqual(count, 1)


class FailureListTest(unittest.TestCase):
    def test_parses_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".plaingh"))
            with open(os.path.join(tmp, ".plaingh", "failed.txt"), "w", encoding="utf-8") as handle:
                handle.write("a.txt\ttimeout\nb.txt\tHTTP 403\n")
            rows = state.read_failures(tmp)
            self.assertEqual(rows, [("a.txt", "timeout"), ("b.txt", "HTTP 403")])


if __name__ == "__main__":
    unittest.main()
