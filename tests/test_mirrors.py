"""Mirror spec parsing, selection strategies and live control."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import mirrors


def make_set(specs=("a=http://a.example/{path}", "b=http://b.example/{path}"), **kwargs):
    kwargs.setdefault("include_defaults", False)   # keep the tests offline
    return mirrors.MirrorSet("o", "r", "main", specs=list(specs), **kwargs)


def mark(mirror_set, rates):
    for mirror in mirror_set.mirrors:
        mirror.ok = mirror.name in rates
        mirror.rate = rates.get(mirror.name, 0.0)


class ParseSpecTest(unittest.TestCase):
    def test_builtin_name(self):
        name, template = mirrors.parse_spec("gh-proxy.org")
        self.assertEqual(name, "gh-proxy.org")
        self.assertIn("{path}", template)

    def test_name_equals_url(self):
        name, template = mirrors.parse_spec("mine=https://x.example/{owner}/{repo}/{ref}/{path}")
        self.assertEqual(name, "mine")
        self.assertTrue(template.startswith("https://x.example"))

    def test_bare_url(self):
        name, template = mirrors.parse_spec("https://x.example/{path}", index=3)
        self.assertEqual(name, "custom-3")
        self.assertEqual(template, "https://x.example/{path}")

    def test_rejects_bad_specs(self):
        for bad in ("", "gh-proxy.org=", "https://x.example/no-placeholder", "nope"):
            with self.assertRaises(mirrors.MirrorSpecError):
                mirrors.parse_spec(bad)

    def test_duplicate_names_are_disambiguated(self):
        mirror_set = make_set(["a=http://one/{path}", "a=http://two/{path}"])
        self.assertEqual([m.name for m in mirror_set.mirrors], ["a", "a#1"])


class StrategyTest(unittest.TestCase):
    def test_failover_prefers_fastest(self):
        mirror_set = make_set()
        mark(mirror_set, {"a": 1000, "b": 5000})
        self.assertEqual(mirror_set.pick(10).name, "b")

    def test_rotate_cycles_in_order(self):
        mirror_set = make_set(strategy="rotate")
        mark(mirror_set, {"a": 1, "b": 1})
        names = [mirror_set.pick(10).name for _ in range(4)]
        self.assertEqual(names, ["a", "b", "a", "b"])

    def test_advance_forces_next_mirror(self):
        mirror_set = make_set(strategy="rotate")
        mark(mirror_set, {"a": 1, "b": 1})
        self.assertEqual(mirror_set.pick(10).name, "a")
        mirror_set.advance()
        self.assertEqual(mirror_set.pick(10).name, "b")

    def test_pin_uses_only_that_mirror(self):
        mirror_set = make_set(pin="b")
        mark(mirror_set, {"a": 9000, "b": 1})
        self.assertEqual(mirror_set.strategy, "pin")
        self.assertEqual(mirror_set.pick(10).name, "b")
        self.assertIsNone(mirror_set.pick(10, exclude={"b"}))

    def test_pin_unknown_raises(self):
        with self.assertRaises(mirrors.MirrorSpecError):
            make_set(pin="nope")

    def test_size_limit_and_exclusion(self):
        mirror_set = make_set(specs=["jsdelivr", "a=http://a.example/{path}"])
        mark(mirror_set, {"jsdelivr": 9, "a": 1})
        self.assertEqual(mirror_set.pick(1).name, "jsdelivr")
        self.assertEqual(mirror_set.pick(50 * 1024 * 1024).name, "a")  # jsDelivr caps at 20 MiB
        self.assertIsNone(mirror_set.pick(50 * 1024 * 1024, exclude={"a"}))

    def test_penalize_disables_after_three_errors(self):
        mirror_set = make_set()
        mark(mirror_set, {"a": 1, "b": 2})
        target = mirror_set.by_name("b")
        for _ in range(3):
            mirror_set.penalize(target)
        self.assertFalse(target.ok)
        self.assertEqual(mirror_set.pick(10).name, "a")


class ControlFileTest(unittest.TestCase):
    def test_switch_and_strategy(self):
        mirror_set = make_set()
        mark(mirror_set, {"a": 5, "b": 1})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ctl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("switch b\n")
            self.assertIn("pinned b", mirror_set.apply_control(path))
            self.assertEqual(mirror_set.strategy, "pin")
            self.assertEqual(mirror_set.pick(10).name, "b")
            # the file is consumed, so the command is not applied twice
            self.assertIsNone(mirror_set.apply_control(path))

            with open(path, "w", encoding="utf-8") as handle:
                handle.write("strategy rotate\n")
            self.assertIn("strategy rotate", mirror_set.apply_control(path))
            self.assertEqual(mirror_set.strategy, "rotate")

    def test_bad_control_lines_are_reported(self):
        mirror_set = make_set()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ctl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("switch nope\n")
            message = mirror_set.apply_control(path)
            self.assertIn("error", message)

    def test_missing_file_is_silent(self):
        self.assertIsNone(make_set().apply_control(os.path.join(tempfile.gettempdir(), "no-such")))


class AddTest(unittest.TestCase):
    def test_add_requires_path_placeholder(self):
        mirror_set = make_set()
        with self.assertRaises(mirrors.MirrorSpecError):
            mirror_set.add("mine", "https://x.example/no-placeholder")

    def test_add_rejects_duplicates(self):
        mirror_set = make_set()
        with self.assertRaises(mirrors.MirrorSpecError):
            mirror_set.add("a", "https://x.example/{path}")

    def test_add_appends_and_names(self):
        mirror_set = make_set()
        mirror = mirror_set.add("", "https://x.example/{path}")
        self.assertEqual(mirror.name, "custom-3")
        self.assertEqual(len(mirror_set.mirrors), 3)
        self.assertIn(mirror, mirror_set.mirrors)


class CoexistTest(unittest.TestCase):
    """Custom mirrors join the built-ins unless defaults are disabled."""

    def test_custom_mirror_is_added_to_the_builtins(self):
        mirror_set = mirrors.MirrorSet("o", "r", "main",
                                       specs=["mine=https://x/{path}"],
                                       include_defaults=True)
        names = [m.name for m in mirror_set.mirrors]
        self.assertEqual(len(mirror_set.mirrors), len(mirrors.DEFAULT_TEMPLATES) + 1)
        self.assertIn("mine", names)
        for name, _template in mirrors.DEFAULT_TEMPLATES:
            self.assertIn(name, names)

    def test_defaults_can_be_disabled(self):
        mirror_set = mirrors.MirrorSet("o", "r", "main",
                                       specs=["mine=https://x/{path}"],
                                       include_defaults=False)
        self.assertEqual([m.name for m in mirror_set.mirrors], ["mine"])

    def test_no_specs_means_only_defaults(self):
        mirror_set = mirrors.MirrorSet("o", "r", "main")
        self.assertEqual(len(mirror_set.mirrors), len(mirrors.DEFAULT_TEMPLATES))


class SummaryTest(unittest.TestCase):
    def test_usage_table(self):
        mirror_set = make_set()
        mirror_set.mirrors[0].served_files = 2
        mirror_set.mirrors[0].served_bytes = 2 * 1024**2
        text = mirror_set.summary()
        self.assertIn("a", text)
        self.assertIn("2.0 MiB", text)


if __name__ == "__main__":
    unittest.main()
