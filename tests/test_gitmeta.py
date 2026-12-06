"""Tests for `plaingh attach` (needs git; skipped when git is missing)."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import gitmeta


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          errors="replace")


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class AttachTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.origin = os.path.join(self.root, "origin")
        os.makedirs(self.origin)
        git("init", "-q", "-b", "main", cwd=self.origin)
        git("config", "user.email", "t@example.com", cwd=self.origin)
        git("config", "user.name", "t", cwd=self.origin)
        for name, body in (("a.txt", "alpha\n"), ("b.txt", "beta\n"),
                           ("sub/c.txt", "gamma\n")):
            path = os.path.join(self.origin, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(body)
        git("add", "-A", cwd=self.origin)
        git("commit", "-q", "-m", "init", cwd=self.origin)
        self.bare = os.path.join(self.root, "bare.git")
        git("clone", "-q", "--bare", self.origin, self.bare)

        # A tree that looks exactly like what `plaingh get` produces: files, no .git.
        self.work = os.path.join(self.root, "work")
        # plaingh writes raw repository bytes (LF); clone the same way so the
        # fixture matches what a real download looks like.
        git("clone", "-q", "-c", "core.autocrlf=false", self.bare, self.work)
        gitmeta._rmtree(os.path.join(self.work, ".git"))
        os.makedirs(os.path.join(self.work, ".plaingh"), exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_attach_makes_status_clean(self):
        counts = gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        self.assertEqual(counts["files"], 3)
        self.assertEqual(counts["modified"], 0)
        self.assertEqual(counts["deleted"], 0)
        status = git("status", "--short", cwd=self.work).stdout.strip()
        self.assertEqual(status, "")

    def test_attach_refuses_existing_git(self):
        gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        with self.assertRaises(gitmeta.AttachError):
            gitmeta.attach(self.work, self.bare, log=lambda *_: None)

    def test_attach_force_replaces(self):
        gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        counts = gitmeta.attach(self.work, self.bare, force=True, log=lambda *_: None)
        self.assertEqual(counts["files"], 3)

    def test_modified_file_is_detected(self):
        gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        with open(os.path.join(self.work, "a.txt"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("changed\n")
        counts = gitmeta.attach(self.work, self.bare, force=True, log=lambda *_: None)
        self.assertEqual(counts["modified"], 1)

    def test_crlf_tree_is_flagged(self):
        # A tree checked out with autocrlf=true differs from the blobs byte-wise;
        # attach must report that loudly instead of silently "fixing" it.
        work2 = os.path.join(self.root, "work-crlf")
        git("clone", "-q", "-c", "core.autocrlf=true", self.bare, work2)
        gitmeta._rmtree(os.path.join(work2, ".git"))
        counts = gitmeta.attach(work2, self.bare, log=lambda *_: None)
        self.assertGreater(counts["modified"], 0)
        self.assertIn("warning", gitmeta.describe(counts))

    def test_renamed_names_are_reported(self):
        with open(os.path.join(self.work, ".plaingh", "renamed.txt"), "w", encoding="utf-8") as handle:
            handle.write("# original\tstored-as\na*b.txt\ta\uff0ab.txt\n")
        counts = gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        self.assertEqual(counts["renamed"], 1)
        self.assertIn("sanitized", gitmeta.describe(counts))

    def test_state_dir_is_ignored(self):
        gitmeta.attach(self.work, self.bare, log=lambda *_: None)
        with open(os.path.join(self.work, ".plaingh", "failed.txt"), "w", encoding="utf-8") as handle:
            handle.write("x\n")
        status = git("status", "--short", cwd=self.work).stdout.strip()
        self.assertEqual(status, "")


if __name__ == "__main__":
    unittest.main()
