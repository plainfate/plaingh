"""Config file parsing, validation and precedence."""

import argparse
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import config


class ValidateTest(unittest.TestCase):
    def test_defaults(self):
        settings = config.validate({})
        self.assertEqual(settings["threads"], "auto")
        self.assertEqual(settings["verify"], "size")
        self.assertEqual(settings["mirrors"], [])

    def test_unknown_key_is_an_error(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"thread": 4})

    def test_enum_checked(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"verify": "checksum"})

    def test_threads_accepts_number_or_auto(self):
        self.assertEqual(config.validate({"threads": 12})["threads"], 12)
        self.assertEqual(config.validate({"threads": "8"})["threads"], 8)
        with self.assertRaises(config.ConfigError):
            config.validate({"threads": "many"})

    def test_mirrors_may_be_a_single_string(self):
        self.assertEqual(config.validate({"mirrors": "gh-proxy.org"})["mirrors"],
                         ["gh-proxy.org"])

    def test_negative_numbers_rejected(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"retries": -1})


class ParseTest(unittest.TestCase):
    SAMPLE = """
# comment
mirrors = ["gh-proxy.org", "gh-proxy.com"]
mirror_strategy = "rotate"
threads = "auto"
timeout = 30.5
retries = 3
chunk_size = 8388608
"""

    def test_parse_matches_expected(self):
        data = config.parse(self.SAMPLE)
        self.assertEqual(data["mirrors"], ["gh-proxy.org", "gh-proxy.com"])
        self.assertEqual(data["mirror_strategy"], "rotate")
        self.assertEqual(data["timeout"], 30.5)

    def test_mini_parser_agrees_with_tomllib(self):
        data = config._mini_toml(self.SAMPLE)
        self.assertEqual(data["mirrors"], ["gh-proxy.org", "gh-proxy.com"])
        self.assertEqual(data["chunk_size"], 8388608)
        self.assertEqual(data["timeout"], 30.5)

    def test_mini_parser_handles_multiline_arrays(self):
        # The starter template spreads `mirrors` over several lines; Python 3.10
        # has no tomllib, so this fallback must cope (it used to raise).
        data = config._mini_toml(config.TEMPLATE)
        self.assertEqual(data["mirrors"], ["gh-proxy.org", "gh-proxy.com"])
        self.assertEqual(data["mirror_strategy"], "failover")
        self.assertEqual(data["timeout"], 60.0)

    def test_mini_parser_ignores_inline_comments(self):
        data = config._mini_toml('retries = 3  # keep trying\nname = "a # b"\n')
        self.assertEqual(data["retries"], 3)
        self.assertEqual(data["name"], "a # b")

    def test_mini_parser_handles_bools_and_quotes(self):
        data = config._mini_toml('a = true\nb = "x = y"\n')
        self.assertIs(data["a"], True)
        self.assertEqual(data["b"], "x = y")

    def test_mini_parser_rejects_garbage(self):
        with self.assertRaises(config.ConfigError):
            config._mini_toml("this is not toml")


class FileTest(unittest.TestCase):
    def test_roundtrip_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = config.write_template(os.path.join(tmp, "plaingh.toml"))
            settings, source = config.load(str(path))
            self.assertEqual(str(source), str(path))
            self.assertEqual(settings["mirror_strategy"], "failover")
            self.assertEqual(settings["mirrors"], ["gh-proxy.org", "gh-proxy.com"])

    def test_missing_explicit_config_is_an_error(self):
        with self.assertRaises(config.ConfigError):
            config.load(os.path.join(tempfile.gettempdir(), "definitely-not-here.toml"))

    def test_broken_toml_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("mirrors = [unterminated\n")
            with self.assertRaises(config.ConfigError):
                config.load(path)


class BomTest(unittest.TestCase):
    """PowerShell's Out-File/Set-Content prepend a UTF-8 BOM; TOML forbids it."""

    def test_parse_strips_bom(self):
        data = config.parse("\ufeffmirrors = [\"a\"]\nthreads = 4\n")
        self.assertEqual(data["mirrors"], ["a"])
        self.assertEqual(data["threads"], 4)

    def test_load_reads_a_file_written_by_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            with open(path, "wb") as handle:
                handle.write(b"\xef\xbb\xbf" + b'mirrors = ["gh-proxy.org"]\nthreads = 8\n')
            settings, source = config.load(path)
            self.assertEqual(settings["mirrors"], ["gh-proxy.org"])
            self.assertEqual(settings["threads"], 8)

    def test_mini_parser_strips_bom(self):
        data = config._mini_toml("\ufeffthreads = 8\n")
        self.assertEqual(data["threads"], 8)


class DumpTest(unittest.TestCase):
    """The writer must produce TOML that reads back unchanged."""

    def test_roundtrip_with_awkward_values(self):
        values = ['a"b', "c\\d", "中文/镜像", "x={path}", "tab\there"]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            settings = config.validate({"mirrors": values, "threads": 8,
                                        "timeout": 12.5, "disable_defaults": True})
            config.write_settings(path, settings)
            back = config.load(path)[0]
            self.assertEqual(back["mirrors"], values)
            self.assertEqual(back["threads"], 8)
            self.assertEqual(back["timeout"], 12.5)
            self.assertTrue(back["disable_defaults"])

    def test_dump_roundtrips_through_the_fallback_parser(self):
        """Python 3.10 has no tomllib, so the mini parser must read what we write."""
        values = ['a"b', "c\\d", "中文/镜像", "x={path}"]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            config.write_settings(path, config.validate({"mirrors": values}))
            with open(path, encoding="utf-8") as handle:
                data = config._mini_toml(handle.read())
            self.assertEqual(data["mirrors"], values)

    def test_written_file_has_no_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            config.write_settings(path, config.validate({}))
            with open(path, "rb") as handle:
                self.assertNotEqual(handle.read(3), b"\xef\xbb\xbf")


class AddMirrorSpecTest(unittest.TestCase):
    def test_creates_and_appends(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            target, mirrors = config.add_mirror_spec("mine=https://x/{path}", path)
            self.assertTrue(os.path.exists(str(target)))
            self.assertEqual(mirrors, ["mine=https://x/{path}"])
            _, mirrors = config.add_mirror_spec("other=https://y/{path}", path)
            self.assertEqual(mirrors, ["mine=https://x/{path}", "other=https://y/{path}"])

    def test_does_not_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            config.add_mirror_spec("mine=https://x/{path}", path)
            _, mirrors = config.add_mirror_spec("mine=https://x/{path}", path)
            self.assertEqual(mirrors, ["mine=https://x/{path}"])

    def test_rejects_bad_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            with self.assertRaises(config.ConfigError):
                config.add_mirror_spec("broken=https://x/no-placeholder", path)


class ApplyTest(unittest.TestCase):
    def _args(self, **kwargs):
        base = dict(mirror=None, mirror_strategy=None, pin=None, threads=None, verify=None,
                    order=None, name_policy=None, chunk_size=None, chunk_threads=None,
                    timeout=None, retries=None, rotate_every=None,
                    config=None, no_config=False)
        base.update(kwargs)
        return argparse.Namespace(**base)

    def test_config_fills_unset_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('mirrors = ["mine=https://x/{path}"]\nthreads = 9\nverify = "sha1"\n')
            args = self._args(config=path)
            used = config.apply(args)
            self.assertEqual(args.mirror, ["mine=https://x/{path}"])
            self.assertEqual(args.threads, 9)
            self.assertEqual(args.verify, "sha1")
            self.assertIn("threads", used)

    def test_cli_wins_over_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("threads = 9\n")
            args = self._args(config=path, threads=3)
            config.apply(args)
            self.assertEqual(args.threads, 3)

    def test_no_config_ignores_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plaingh.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("threads = 9\n")
            args = self._args(config=path, no_config=True)
            config.apply(args)
            self.assertEqual(args.threads, "auto")


if __name__ == "__main__":
    unittest.main()
