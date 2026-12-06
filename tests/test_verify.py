"""Tests for git-blob verification."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import verify


class BlobShaTest(unittest.TestCase):
    def test_known_git_ids(self):
        # git hash-object of these payloads
        self.assertEqual(verify.blob_sha1(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        self.assertEqual(verify.blob_sha1(b"hello\n"),
                         "ce013625030ba8dba906f756967f9e9ca394464a")

    def test_file_matches_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "f.bin")
            payload = b"x" * 1000
            with open(path, "wb") as handle:
                handle.write(payload)
            self.assertEqual(verify.blob_sha1_file(path), verify.blob_sha1(payload))


class CheckFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "a.txt")
        with open(self.path, "wb") as handle:
            handle.write(b"hello\n")
        self.sha = verify.blob_sha1(b"hello\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_states(self):
        self.assertEqual(verify.check_file(self.path, 6, self.sha, "sha1"), verify.OK)
        self.assertEqual(verify.check_file(self.path, 5, self.sha, "size"), verify.SIZE)
        self.assertEqual(verify.check_file(self.path, 6, "0" * 40, "sha1"), verify.SHA)
        self.assertEqual(verify.check_file(self.path, 6, "0" * 40, "size"), verify.OK)
        self.assertEqual(verify.check_file(self.path + ".nope", 6, self.sha), verify.MISSING)


if __name__ == "__main__":
    unittest.main()
