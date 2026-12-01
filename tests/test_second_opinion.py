"""How a second reviewer's reply turns into the -add and -filter arms."""
import unittest
from pathlib import Path

import cross_model_review as cmr

REPO = Path("/work/repos/acme_widgets")
FIRST = [
    {"producer": "codex", "file": "a.py", "start_line": 1, "end_line": 1, "message": "first-0"},
    {"producer": "codex", "file": "b.py", "start_line": 2, "end_line": 4, "message": "first-1"},
    {"producer": "codex", "file": "c.py", "start_line": 9, "end_line": 9, "message": "first-2"},
]
EXTRA = {"file": "d.py", "start_line": 5, "end_line": 6, "message": "added by the second reviewer"}


def messages(findings):
    return [f["message"] for f in findings]


class MergeSecond(unittest.TestCase):
    def test_add_keeps_every_first_finding_and_filter_drops_the_rejected_ones(self):
        union, filtered, reject, additional = cmr.merge_second(FIRST, {"additional": [EXTRA], "reject": [1]}, "codex+claude", REPO)
        self.assertEqual(messages(union), ["first-0", "first-1", "first-2", "added by the second reviewer"])
        self.assertEqual(messages(filtered), ["first-0", "first-2", "added by the second reviewer"])
        self.assertEqual(reject, {1})
        self.assertEqual(len(additional), 1)

    def test_every_finding_is_relabelled_with_the_pair_as_producer(self):
        union, filtered, _, _ = cmr.merge_second(FIRST, {"additional": [EXTRA], "reject": []}, "codex+claude", REPO)
        self.assertEqual({f["producer"] for f in union + filtered}, {"codex+claude"})
        self.assertEqual(FIRST[0]["producer"], "codex")  # the first reviewer's own list is not mutated

    def test_no_reject_means_both_arms_are_identical(self):
        union, filtered, reject, _ = cmr.merge_second(FIRST, {"additional": [EXTRA], "reject": []}, "codex+claude", REPO)
        self.assertEqual(union, filtered)
        self.assertEqual(reject, set())

    def test_a_bare_array_is_read_as_additions_only(self):
        union, filtered, reject, additional = cmr.merge_second(FIRST, [EXTRA], "claude+codex", REPO)
        self.assertEqual(len(union), 4)
        self.assertEqual(union, filtered)
        self.assertEqual(reject, set())
        self.assertEqual(len(additional), 1)

    def test_reject_tolerates_strings_and_ignores_junk_and_out_of_range_indexes(self):
        _, filtered, reject, _ = cmr.merge_second(FIRST, {"additional": [], "reject": ["0", 2, "x", None, 99, -1, 1.5]}, "claude+codex", REPO)
        self.assertEqual(reject, {0, 2, 99, -1})
        self.assertEqual(messages(filtered), ["first-1"])

    def test_malformed_additions_are_dropped_not_fatal(self):
        union, _, _, additional = cmr.merge_second(FIRST, {"additional": [{"file": "x.py"}, "nope", EXTRA]}, "claude+codex", REPO)
        self.assertEqual(len(additional), 1)
        self.assertEqual(len(union), 4)


if __name__ == "__main__":
    unittest.main()
