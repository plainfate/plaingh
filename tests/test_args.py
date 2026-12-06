"""Argument-parsing tests: aliases, repeatable globs, human-readable sizes."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import arghelp
from plaingh.cli import build_parser


def parse(argv):
    return build_parser().parse_args(argv)


class SizeTest(unittest.TestCase):
    def test_plain_bytes(self):
        self.assertEqual(arghelp.parse_size("1024"), 1024)

    def test_suffixes(self):
        self.assertEqual(arghelp.parse_size("10K"), 10 * 1024)
        self.assertEqual(arghelp.parse_size("10M"), 10 * 1024**2)
        self.assertEqual(arghelp.parse_size("1.5G"), int(1.5 * 1024**3))
        self.assertEqual(arghelp.parse_size("2GiB"), 2 * 1024**3)
        self.assertEqual(arghelp.parse_size("500 kb"), 500 * 1024)

    def test_rejects_junk(self):
        for bad in ("", "abc", "10X", "-5M"):
            with self.assertRaises(Exception):
                arghelp.parse_size(bad)


class GlobTest(unittest.TestCase):
    def test_repeated_values_are_merged(self):
        self.assertEqual(arghelp.join_globs(["*.pdf", "*.md"]), "*.pdf,*.md")

    def test_comma_lists_still_work(self):
        self.assertEqual(arghelp.join_globs(["*.pdf,*.md"]), "*.pdf,*.md")

    def test_empty(self):
        self.assertIsNone(arghelp.join_globs(None))
        self.assertIsNone(arghelp.join_globs([]))


class ParserTest(unittest.TestCase):
    def test_short_aliases(self):
        args = parse(["get", "o/r", "-j", "32", "-y", "-n", "-q", "-l", "x.log",
                      "-o", "DEST"])
        self.assertEqual(args.threads, "32")
        self.assertTrue(args.yes)
        self.assertTrue(args.dry_run)
        self.assertTrue(args.quiet)
        self.assertEqual(args.log, "x.log")
        self.assertEqual(args.dest, "DEST")

    def test_dest_accepts_dash_d(self):
        self.assertEqual(parse(["get", "o/r", "-d", "DEST"]).dest, "DEST")

    def test_repeatable_globs(self):
        args = parse(["get", "o/r", "--include", "*.pdf", "--include", "*.md",
                      "--exclude", "*.zip"])
        self.assertEqual(args.include, ["*.pdf", "*.md"])
        self.assertEqual(arghelp.join_globs(args.include), "*.pdf,*.md")
        self.assertEqual(arghelp.join_globs(args.exclude), "*.zip")

    def test_sizes_accept_units(self):
        args = parse(["get", "o/r", "--min-size", "1M", "--max-size", "2G"])
        self.assertEqual(args.min_size, 1024**2)
        self.assertEqual(args.max_size, 2 * 1024**3)

    def test_verify_check_mode(self):
        self.assertEqual(parse(["verify", "o/r", "--check", "sha1"]).check, "sha1")
        self.assertEqual(parse(["verify", "o/r", "--mode", "size"]).check, "size")

    def test_verify_legacy_flag_still_works(self):
        self.assertEqual(parse(["verify", "o/r", "--verify", "sha1"]).check, "sha1")

    def test_token_and_api_mirror_visible_on_get(self):
        args = parse(["get", "o/r", "-T", "abc", "--api-mirror", "https://x"])
        self.assertEqual(args.token, "abc")
        self.assertEqual(args.api_mirror, "https://x")

    def test_no_default_mirrors_flag(self):
        args = parse(["get", "o/r", "--mirror", "m=https://x/{path}",
                      "--no-default-mirrors"])
        self.assertTrue(args.disable_defaults)

    def test_doctor_has_json(self):
        self.assertTrue(parse(["doctor", "--json"]).json)

    def test_mirrors_add_flag(self):
        args = parse(["mirrors", "o/r", "--add", "mine=https://x/{path}"])
        self.assertEqual(args.add, ["mine=https://x/{path}"])
        self.assertTrue(args.save is False)

    def test_mirrors_add_and_save(self):
        args = parse(["mirrors", "o/r", "--add", "a=https://x/{path}", "--save"])
        self.assertTrue(args.save)

    def test_get_help_has_examples(self):
        text = build_parser()._subparsers._group_actions[0].choices["get"].epilog
        self.assertIn("examples", text)
        self.assertIn("--retry-failed", text)


if __name__ == "__main__":
    unittest.main()
