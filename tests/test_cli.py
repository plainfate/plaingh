"""End-to-end CLI tests (subprocess, no network).

These catch the class of bug that only shows up in a packaged/real process:
wrong entry point, broken help rendering, and — most importantly — a console
whose encoding cannot represent Chinese.
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(args, encoding=None, extra_env=None):
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT
    env.pop("PYTHONIOENCODING", None)
    if encoding:
        env["PYTHONIOENCODING"] = encoding
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, "-m", "plaingh", *args], cwd=ROOT, env=env,
                          capture_output=True, timeout=120)


class CliSmokeTest(unittest.TestCase):
    def test_version(self):
        result = run(["--version"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"plaingh 2.", result.stdout)

    def test_no_arguments_prints_quick_start(self):
        result = run([])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"plaingh", result.stdout)

    def test_help_lists_the_common_flags(self):
        result = run(["get", "--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in (b"--mirror", b"--threads", b"--dest", b"--retry-failed"):
            self.assertIn(flag, result.stdout)

    def test_help_all_covers_advanced_flags(self):
        result = run(["--help-all"])
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in (b"--chunk-size", b"--name-policy", b"--control-file"):
            self.assertIn(flag, result.stdout)

    def test_chinese_output_survives_a_non_utf8_console(self):
        """Windows redirects stdout with the locale encoding (cp1252, GBK…).

        Printing the Chinese help there used to raise UnicodeEncodeError and
        abort with exit code 1 — this is the regression that broke CI.
        """
        result = run(["--help-all"], encoding="cp1252")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"UnicodeEncodeError", result.stderr)

    def test_english_switch(self):
        result = run(["--lang", "en", "--help-all"], encoding="cp1252")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))

    def test_init_writes_a_loadable_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "plaingh.toml")
            result = run(["init", target])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.path.exists(target))

            from plaingh import config

            with open(target, encoding="utf-8") as handle:
                text = handle.read()
            # The fallback parser must read back what the template writes,
            # including its multi-line arrays (Python 3.10 has no tomllib).
            data = config.validate(config._mini_toml(text))
            self.assertEqual(data["mirrors"], ["gh-proxy.org", "gh-proxy.com"])
            self.assertEqual(data["mirror_strategy"], "failover")


class OfflineCommandTest(unittest.TestCase):
    """status / resume / clean / config / manifest touch only local state."""

    def _run(self, args, cwd=None):
        env = dict(os.environ)
        env["PYTHONPATH"] = ROOT
        return subprocess.run([sys.executable, "-m", "plaingh", *args], cwd=cwd or ROOT,
                              env=env, capture_output=True, timeout=120)

    def test_status_reports_a_prepared_directory(self):
        from plaingh import state

        with tempfile.TemporaryDirectory() as tmp:
            state.write_run(tmp, {"repo": "o/r", "ref": "main", "updated": "2026-01-01"})
            state.write_selected(tmp, ["a.txt"])
            with open(os.path.join(tmp, "a.txt"), "w", encoding="utf-8") as handle:
                handle.write("x")
            result = self._run(["status", "-d", tmp])
            self.assertEqual(result.returncode, 0, result.stderr)
            text = result.stdout.decode("utf-8", "replace")
            self.assertIn("o/r", text)
            self.assertIn("1", text)

    def test_status_without_state_fails_helpfully(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._run(["status", "-d", tmp])
            self.assertEqual(result.returncode, 2)
            self.assertIn("下一步", result.stderr.decode("utf-8", "replace"))

    def test_status_json(self):
        from plaingh import state

        with tempfile.TemporaryDirectory() as tmp:
            state.write_run(tmp, {"repo": "o/r", "ref": "main"})
            state.write_selected(tmp, ["a.txt"])
            result = self._run(["status", "-d", tmp, "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            import json as _json

            data = _json.loads(result.stdout.decode("utf-8"))
            self.assertEqual(data["repo"], "o/r")
            self.assertEqual(data["files"], 1)
            self.assertEqual(data["missing"], 1)

    def test_resume_json_reads_run_state(self):
        from plaingh import state

        with tempfile.TemporaryDirectory() as tmp:
            state.write_run(tmp, {"repo": "o/r", "ref": "main", "threads": 8})
            result = self._run(["resume", "-d", tmp, "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"o/r", result.stdout)

    def test_resume_without_state_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._run(["resume", "-d", tmp])
            self.assertEqual(result.returncode, 2)

    def test_clean_removes_part_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            leftover = os.path.join(tmp, "x.bin.part")
            with open(leftover, "wb") as handle:
                handle.write(b"junk")
            result = self._run(["clean", "-d", tmp, "-y"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(os.path.exists(leftover))

    def test_clean_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "y.bin.part"), "wb") as handle:
                handle.write(b"junk")
            result = self._run(["clean", "-d", tmp, "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"part_files", result.stdout)

    def test_config_set_and_get(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            result = self._run(["config", "set", "threads", "16", "--file", path])
            self.assertEqual(result.returncode, 0, result.stderr)
            result = self._run(["config", "get", "threads", "--file", path])
            self.assertEqual(result.stdout.strip(), b"16")
            result = self._run(["config", "show", "--file", path, "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'"threads": 16', result.stdout)

    def test_config_rejects_unknown_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            result = self._run(["config", "set", "nope", "1", "--file", path])
            self.assertEqual(result.returncode, 2)

    def test_config_path(self):
        result = self._run(["config", "path"])
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
