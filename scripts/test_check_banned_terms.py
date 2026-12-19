"""Tests for check_banned_terms.py. Run: python -m unittest discover -s scripts

Every word used here is made up for the tests and is not on the real list.
Dashes are written as escapes, so this file holds no literal dash characters.
"""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_banned_terms as cbt  # noqa: E402

EM = "\u2014"
EN = "\u2013"


def stdin_of(text, encoding="utf-8"):
    """Standard input that carries TEXT as UTF-8 bytes, read through a text layer in ENCODING."""
    return io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding=encoding)


class ScanTextTests(unittest.TestCase):
    def scan(self, text, terms=("plumotter",)):
        findings = []
        cbt.scan_text("notes.md", text, list(terms), findings)
        return findings

    def test_finds_a_word_in_any_case_and_names_only_the_place(self):
        findings = self.scan("first line\nwe met PlumOtter today\n")
        self.assertEqual(findings, ["notes.md:2: banned word"])
        self.assertNotIn("plumotter", " ".join(findings).lower())

    def test_finds_a_word_inside_a_longer_word(self):
        self.assertEqual(self.scan("the plumotters team"), ["notes.md:1: banned word"])

    def test_finds_em_and_en_dashes(self):
        findings = self.scan(f"a {EM} b\nc\npages 3{EN}5\n")
        self.assertEqual(findings, ["notes.md:1: em dash", "notes.md:3: en dash"])

    def test_clean_text_passes(self):
        self.assertEqual(self.scan("plain words, a hyphen-ated word, 5-10\n"), [])


class FileNameTests(unittest.TestCase):
    def test_a_banned_word_in_a_file_name_hides_the_name(self):
        findings = []
        files = {"docs/ok.md": b"fine\n", "docs/plumotter-notes.md": b"also fine\nbut plumotter here\n"}
        cbt.scan_files(list(files), files.__getitem__, "staged file", ["plumotter"], findings)
        self.assertEqual(
            findings,
            [
                "staged file 2 of 2 (name hidden): banned word in the file name",
                "staged file 2 of 2 (name hidden):2: banned word",
            ],
        )

    def test_binary_files_are_skipped(self):
        findings = []
        files = {"logo.png": b"\x89PNG\0\0plumotter"}
        cbt.scan_files(list(files), files.__getitem__, "staged file", ["plumotter"], findings)
        self.assertEqual(findings, [])


class MessageTests(unittest.TestCase):
    def test_comment_lines_and_the_verbose_diff_are_ignored(self):
        raw = "\n".join(
            [
                "Add the chart tool",
                "# plumotter in a comment line is ignored",
                "Body line with plumotter",
                cbt.SCISSORS,
                "+ plumotter in the diff is ignored",
            ]
        )
        findings = []
        cbt.scan_text("commit message", cbt.message_text(raw), ["plumotter"], findings)
        self.assertEqual(findings, ["commit message:3: banned word"])


class LoadTermsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.missing = os.path.join(self.tmp.name, "missing.txt")

    def test_reads_the_variable_and_the_file_and_drops_short_entries(self):
        path = Path(self.tmp.name, "terms.txt")
        path.write_text("# a comment line\nQuillfern\n\nab\n", encoding="utf-8")
        env = {"BANNED_TERMS": "plumotter, Marrowkite\n", "BANNED_TERMS_FILE": str(path)}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(cbt.load_terms(), ["marrowkite", "plumotter", "quillfern"])
        self.assertIn("Ignoring 1", err.getvalue())

    def test_no_words_configured_fails_closed(self):
        env = {"BANNED_TERMS": "", "BANNED_TERMS_FILE": self.missing}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cbt.main(["--stdin", "test"]), 2)

    def test_stdin_mode_returns_1_on_a_finding_and_0_when_clean(self):
        env = {"BANNED_TERMS": "plumotter", "BANNED_TERMS_FILE": self.missing}
        for text, expected in (("a plumotter title", 1), ("a clean title", 0)):
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", stdin_of(text)), \
                    mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cbt.main(["--stdin", "pull request"]), expected)

    def test_stdin_is_read_as_utf8_whatever_the_console_encoding(self):
        # On Windows, Python reads piped standard input in the ANSI code page
        # (often cp1252), which turns a UTF-8 dash into other characters.
        env = {"BANNED_TERMS": "plumotter", "BANNED_TERMS_FILE": self.missing}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", stdin_of(f"pages 3{EN}5", "cp1252")), \
                mock.patch("sys.stdout", io.StringIO()) as out, mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cbt.main(["--stdin", "pull request"]), 1)
        self.assertIn("en dash", out.getvalue())


if __name__ == "__main__":
    unittest.main()
