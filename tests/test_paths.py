"""Unit tests for path handling (the part that silently corrupts trees)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plaingh import paths


class SanitizeTest(unittest.TestCase):
    def test_illegal_chars_become_fullwidth(self):
        self.assertEqual(paths.sanitize_segment("* report.txt"), "\uff0a report.txt")
        self.assertEqual(paths.sanitize_segment("a:b.txt"), "a\uff1ab.txt")
        self.assertEqual(paths.sanitize_segment('q?"x"'), "q\uff1f\uff02x\uff02")

    def test_trailing_space_and_dot_are_stripped(self):
        self.assertEqual(paths.sanitize_segment("编写组编 "), "编写组编")
        self.assertEqual(paths.sanitize_segment("file."), "file")

    def test_reserved_device_names(self):
        self.assertEqual(paths.sanitize_segment("CON"), "_CON")
        self.assertEqual(paths.sanitize_segment("com1.txt"), "_com1.txt")

    def test_long_segment_is_truncated_keeping_extension(self):
        name = "x" * 400 + ".pdf"
        fixed = paths.sanitize_segment(name)
        self.assertLessEqual(len(fixed), paths.MAX_SEGMENT)
        self.assertTrue(fixed.endswith(".pdf"))

    def test_keep_policy_is_verbatim(self):
        self.assertEqual(paths.sanitize_segment("* a?b:c", "keep"), "* a?b:c")
        self.assertEqual(paths.sanitize_segment("", "keep"), "_")

    def test_policies(self):
        self.assertEqual(paths.sanitize_segment("a*b", "skip"), "ab")
        with self.assertRaises(paths.IllegalName):
            paths.sanitize_segment("a*b", "raise")

    def test_is_clean(self):
        self.assertTrue(paths.is_clean("A 正常/文件.txt"))
        self.assertFalse(paths.is_clean("A dir with space at end /f.txt"))
        self.assertFalse(paths.is_clean("A/*star.txt"))


class VersionTest(unittest.TestCase):
    """The version must live outside __init__ so a shadowed package still works.

    When a checkout directory is named ``plaingh`` and the current working
    directory is its parent, Python resolves ``plaingh`` as a *namespace* package:
    ``__init__.py`` is skipped but submodules load.  Reading the version from
    ``plaingh._version`` is what keeps ``python -m plaingh`` alive there.
    """

    def test_version_is_importable_without_package_init(self):
        import importlib

        module = importlib.import_module("plaingh._version")
        self.assertTrue(module.__version__)
        self.assertRegex(module.__version__, r"^\d+\.\d+\.\d+$")

    def test_package_reexports_the_same_version(self):
        import plaingh
        import plaingh._version

        self.assertEqual(plaingh.__version__, plaingh._version.__version__)


class PathTest(unittest.TestCase):
    def test_http_path_encodes_each_segment(self):
        self.assertEqual(paths.http_path("A 卷/第1卷 索引.pdf"),
                         "A%20%E5%8D%B7/%E7%AC%AC1%E5%8D%B7%20%E7%B4%A2%E5%BC%95.pdf")
        self.assertEqual(paths.http_path("plain.txt"), "plain.txt")

    def test_safe_relpath_blocks_traversal(self):
        self.assertEqual(paths.safe_relpath("./a/b"), "a/b")
        for bad in ("../etc/passwd", "a/../../b", ""):
            with self.assertRaises(ValueError):
                paths.safe_relpath(bad)

    def test_long_path_prefix(self):
        deep = "D:\\" + "\\".join(["d" * 50] * 6) + "\\f.txt"
        result = paths.long_path(deep)
        if sys.platform == "win32":
            self.assertTrue(result.startswith("\\\\?\\"))
        else:
            self.assertEqual(result, os.path.abspath(deep))

    def test_human_bytes(self):
        self.assertEqual(paths.human_bytes(512), "512 B")
        self.assertEqual(paths.human_bytes(1536), "1.5 KiB")
        self.assertEqual(paths.human_bytes(19 * 1024**3), "19.0 GiB")


if __name__ == "__main__":
    unittest.main()
