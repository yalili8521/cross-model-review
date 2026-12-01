"""The committed r2 artifacts are internally consistent and the README repeats them exactly.

Nothing here calls a model or a judge. It reads runs/r2/findings and runs/r2/scoring, the same files the README
cites, and fails if a number in the README, a judge output and the findings behind it stop agreeing.
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORING = ROOT / "runs" / "r2" / "scoring"
FINDINGS = ROOT / "runs" / "r2" / "findings"
HYDROGEN = ".agy-gemini-4-hydrogen.r1"
ARMS = {
    "Codex alone": "codex",
    "Codex, then Claude adds": "codex+claude-add",
    "Codex, then Claude adds and vetoes": "codex+claude-filter",
    "Claude alone": "claude",
    "Claude, then Codex adds": "claude+codex-add",
    "Claude, then Codex adds and vetoes": "claude+codex-filter",
}
COUNTS = ["candidate_count", "golden_tp_count", "matched_count", "matched_tp_count", "unmatched_count",
          "unmatched_tp_count", "unmatched_fp_count", "golden_covered_count", "novel_tp_count"]
PR_COUNT, GOLDEN = 25, 342


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def score(arm, judge=""):
    return read(SCORING / f"{arm}{judge}.json")


def details(arm, judge=""):
    return read(SCORING / f"{arm}{judge}.details.json")


def findings(arm):
    return {p.name: read(p)["findings"] for p in sorted((FINDINGS / arm).glob("*.json"))}


def bare(items):
    return [{k: f[k] for k in ("file", "start_line", "end_line", "message")} for f in items]


def pct(x):
    return f"{100 * x:.1f}%"


def false_positives(m):
    return m["unmatched_fp_count"] + m["matched_count"] - m["matched_tp_count"]


def agreement(arm):
    """Findings on which both judges gave the same status and the same golden match."""
    sonnet = {d["pr_key"]: d["candidate_findings"] for d in details(arm)}
    hydrogen = {d["pr_key"]: d["candidate_findings"] for d in details(arm, HYDROGEN)}
    n = agree = 0
    for key, items in sonnet.items():
        for a, b in zip(items, hydrogen[key]):
            n += 1
            agree += a["status"] == b["status"] and a.get("matched_golden_index") == b.get("matched_golden_index")
    return agree, n


class JudgeOutputs(unittest.TestCase):
    def test_every_arm_is_scored_on_all_25_prs_against_the_same_golden_set_by_both_judges(self):
        for judge in ("", HYDROGEN):
            for arm in ARMS.values():
                with self.subTest(arm=arm, judge=judge or "sonnet"):
                    s = score(arm, judge)
                    self.assertEqual(s["pr_count"], PR_COUNT)
                    self.assertEqual(len({p["pr_key"] for p in s["per_pr"]}), PR_COUNT)
                    self.assertEqual(s["micro"]["overall"]["golden_tp_count"], GOLDEN)

    def test_pooled_counts_are_the_sum_of_the_per_pr_counts_and_rates_follow_from_them(self):
        for judge in ("", HYDROGEN):
            for arm in ARMS.values():
                with self.subTest(arm=arm, judge=judge or "sonnet"):
                    s = score(arm, judge)
                    micro = s["micro"]["overall"]
                    for c in COUNTS:
                        self.assertEqual(micro[c], sum(p["metrics"]["overall"][c] for p in s["per_pr"]), c)
                    self.assertAlmostEqual(micro["grounded_recall"], micro["golden_covered_count"] / micro["golden_tp_count"])
                    self.assertAlmostEqual(micro["grounded_precision"], micro["matched_tp_count"] / micro["matched_count"])
                    self.assertEqual(micro["matched_count"] + micro["unmatched_count"], micro["candidate_count"])

    def test_the_judges_scored_exactly_the_findings_that_are_committed(self):
        for arm in ARMS.values():
            committed = findings(arm)
            total = sum(len(v) for v in committed.values())
            for judge in ("", HYDROGEN):
                with self.subTest(arm=arm, judge=judge or "sonnet"):
                    self.assertEqual(score(arm, judge)["micro"]["overall"]["candidate_count"], total)
                    self.assertEqual(sum(len(d["candidate_findings"]) for d in details(arm, judge)), total)


class Arms(unittest.TestCase):
    def test_second_opinion_arms_are_built_from_the_first_reviewers_findings(self):
        for first, second in (("codex", "claude"), ("claude", "codex")):
            with self.subTest(first=first, second=second):
                one, add, fil = findings(first), findings(f"{first}+{second}-add"), findings(f"{first}+{second}-filter")
                self.assertEqual(set(one), set(add))
                self.assertEqual(set(one), set(fil))
                for key in one:
                    self.assertEqual(bare(add[key])[:len(one[key])], bare(one[key]), f"{key}: -add must start with every first finding")
                    self.assertTrue(all(f in bare(add[key]) for f in bare(fil[key])), f"{key}: -filter must be a subset of -add")

    def test_claude_vetoed_nothing_so_the_two_codex_then_claude_arms_are_the_same_input(self):
        add, fil = findings("codex+claude-add"), findings("codex+claude-filter")
        self.assertEqual({k: bare(v) for k, v in add.items()}, {k: bare(v) for k, v in fil.items()})

    def test_codex_vetoed_35_of_claudes_findings(self):
        add, fil = findings("claude+codex-add"), findings("claude+codex-filter")
        self.assertEqual(sum(len(add[k]) - len(fil[k]) for k in add), 35)


class Readme(unittest.TestCase):
    """Every row of the two result tables is recomputed from the judge outputs."""

    @classmethod
    def setUpClass(cls):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.text = text
        rows = {}
        for line in text.splitlines():
            cells = [c.strip().replace("**", "") for c in line.strip().strip("|").split("|")]
            if cells and cells[0] in ARMS:
                rows.setdefault(cells[0], []).append(cells)
        cls.rows = rows

    def test_both_tables_list_all_six_arms(self):
        for label in ARMS:
            self.assertEqual(len(self.rows.get(label, [])), 2, label)

    def test_result_table_matches_the_sonnet_judge_output(self):
        for label, arm in ARMS.items():
            with self.subTest(arm=arm):
                _, n, recall, precision, fp, _time = self.rows[label][0]
                m = score(arm)["micro"]["overall"]
                self.assertEqual(int(n), m["candidate_count"])
                self.assertEqual(recall, pct(m["grounded_recall"]))
                self.assertEqual(precision, pct(m["grounded_precision"]))
                self.assertEqual(int(fp), false_positives(m))

    def test_judge_table_matches_both_judges_and_their_agreement(self):
        total_agree = total_n = 0
        for label, arm in ARMS.items():
            with self.subTest(arm=arm):
                _, n, agree_cell, recalls, precisions = self.rows[label][1]
                s, h = score(arm)["micro"]["overall"], score(arm, HYDROGEN)["micro"]["overall"]
                agree, counted = agreement(arm)
                total_agree += agree
                total_n += counted
                self.assertEqual(int(n), counted)
                self.assertEqual(agree_cell, f"{agree} ({pct(agree / counted)})")
                self.assertEqual(recalls, f"{pct(s['grounded_recall'])} / {pct(h['grounded_recall'])}")
                self.assertEqual(precisions, f"{pct(s['grounded_precision'])} / {pct(h['grounded_precision'])}")
        self.assertIn(f"{total_agree:,} of {total_n:,} findings ({pct(total_agree / total_n)})", self.text)

    def test_headline_recall_numbers_in_the_first_paragraph(self):
        r = lambda arm: pct(score(arm)["micro"]["overall"]["grounded_recall"])
        self.assertIn(f"({r('codex')} → {r('codex+claude-add')})", self.text)
        self.assertIn(f"({r('claude')} → {r('claude+codex-add')})", self.text)


class Scripts(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)

    def test_compare_pools_all_25_prs_for_the_six_arms(self):
        out = self.run_script("compare.py", "--run", "r2", "--arms", *ARMS.values())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("25 PRs scored by every arm", out.stdout)
        claude = next(line for line in out.stdout.splitlines() if line.startswith("claude "))
        self.assertIn("193/342", claude.replace(" ", ""))

    def test_summarize_runs_on_the_committed_run(self):
        out = self.run_script("summarize.py", "--run", "r2")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("codex+claude-add", out.stdout)

    def test_command_line_entry_points_parse(self):
        for script in ("cross_model_review.py", "drive.py", "run_steps.py"):
            with self.subTest(script=script):
                self.assertEqual(self.run_script(script, "--help").returncode, 0)


if __name__ == "__main__":
    unittest.main()
