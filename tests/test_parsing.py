"""Parsing and normalisation of reviewer output: the code between a CLI's raw text and a findings file."""
import hashlib
import unittest
from pathlib import Path

import cross_model_review as cmr

REPO = Path("/work/repos/acme_widgets")


class LastJsonBlock(unittest.TestCase):
    def test_takes_the_last_fenced_block_that_parses(self):
        text = 'Draft:\n```json\n{"findings": [1]}\n```\nFinal:\n```json\n{"findings": [2]}\n```\n'
        self.assertEqual(cmr.last_json_block(text), {"findings": [2]})

    def test_skips_a_broken_last_block(self):
        text = '```json\n{"ok": true}\n```\n```json\n{"broken": \n```\n'
        self.assertEqual(cmr.last_json_block(text), {"ok": True})

    def test_accepts_bare_json_and_json_inside_prose(self):
        self.assertEqual(cmr.last_json_block('  [{"file": "a.py"}]  '), [{"file": "a.py"}])
        self.assertEqual(cmr.last_json_block('Here you go: {"additional": [], "reject": [0]} thanks'),
                         {"additional": [], "reject": [0]})

    def test_returns_none_when_nothing_parses(self):
        self.assertIsNone(cmr.last_json_block("I found no issues."))


class CleanFindings(unittest.TestCase):
    def test_normalises_paths_and_line_ranges(self):
        items = [
            {"file": str(REPO / "src" / "a.py"), "start_line": "10", "end_line": 12, "message": " leak "},
            {"file": "./src\\b.py", "start_line": 7, "message": "off by one"},
            {"file": "/src/c.py", "start_line": 9, "end_line": 3, "message": "end before start"},
        ]
        self.assertEqual(cmr.clean_findings(items, "claude", REPO), [
            {"producer": "claude", "file": "src/a.py", "start_line": 10, "end_line": 12, "message": "leak"},
            {"producer": "claude", "file": "src/b.py", "start_line": 7, "end_line": 7, "message": "off by one"},
            {"producer": "claude", "file": "src/c.py", "start_line": 9, "end_line": 9, "message": "end before start"},
        ])

    def test_drops_items_the_judge_could_not_place(self):
        items = [
            "not a dict",
            {"file": "a.py", "start_line": "abc", "message": "no line"},
            {"file": "a.py", "start_line": 0, "message": "line zero"},
            {"file": "", "start_line": 3, "message": "no file"},
            {"file": "a.py", "start_line": 3, "message": "   "},
            {"file": "a.py", "message": "start_line missing"},
        ]
        self.assertEqual(cmr.clean_findings(items, "codex", REPO), [])
        self.assertEqual(cmr.clean_findings(None, "codex", REPO), [])


class ParseCodexReview(unittest.TestCase):
    RAW = "\n".join([
        "Review comment:",
        "",
        "- [P1] Token is logged in plain text — src/auth/login.ts:42-48",
        "  The access token is written to the request log.",
        "  Redact it before logging.",
        "",
        "- [P2] Missing null check - lib/util.py:7",
        "- not a finding line",
    ])

    def test_parses_title_location_and_body(self):
        self.assertEqual(cmr.parse_codex_review(self.RAW, "codex", REPO), [
            {"producer": "codex", "file": "src/auth/login.ts", "start_line": 42, "end_line": 48,
             "message": "Token is logged in plain text: The access token is written to the request log. Redact it before logging."},
            {"producer": "codex", "file": "lib/util.py", "start_line": 7, "end_line": 7,
             "message": "Missing null check: - not a finding line"},
        ])

    def test_no_findings_in_plain_prose(self):
        self.assertEqual(cmr.parse_codex_review("The patch looks correct. No issues found.", "codex", REPO), [])


class Keys(unittest.TestCase):
    ENTRY = {"nwo": "acme/widgets", "pr_number": 12, "head": "0123456789abcdef", "base": "fedcba9876543210",
             "title": 'Fix the "retry" loop'}

    def test_pr_key_matches_the_findings_file_names(self):
        self.assertEqual(cmr.pr_key(self.ENTRY), "acme_widgets_12-01234567")

    def test_fmt_fills_every_placeholder_and_neutralises_quotes_in_the_title(self):
        out = cmr.fmt(cmr.REVIEW_PROMPT, self.ENTRY, Path("/work/pr/acme_widgets_12-01234567"))
        self.assertIn("pull request #12 of acme/widgets: \"Fix the 'retry' loop\"", out)
        for placeholder in ("{pr_number}", "{nwo}", "{title}", "{head}", "{base}", "{diff_path}"):
            self.assertNotIn(placeholder, out)


class FrozenPrompts(unittest.TestCase):
    """PLAN.md: the prompts are frozen once the first full run starts. r2 ran with exactly these."""

    def test_prompts_are_the_ones_r2_ran_with(self):
        digest = lambda s: hashlib.sha256(s.encode("utf-8")).hexdigest()
        self.assertEqual(digest(cmr.REVIEW_PROMPT), "bdeea6de912cfd72faf21cdc2d50a7213870e5540e2adfeb8abc0011dfc22881")
        self.assertEqual(digest(cmr.SECOND_PROMPT), "b58de7cadc5d44ecdbeaecd4af98afe43080c5707a88412e1e351d9ec6284251")


if __name__ == "__main__":
    unittest.main()
