"""Compare arms on the PRs they have in common.

  python compare.py --run r1 --arms codex codex+claude-add codex+claude-filter claude

Pools the judge's per-PR counts over the intersection of PRs that every listed arm
scored, so a complete arm and a partial arm are compared on the same PRs.
Numbers come from runs/<run>/scoring/<arm>.json; nothing is re-judged.
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(run, arm):
    agg = json.loads((HERE / "runs" / run / "scoring" / f"{arm}.json").read_text(encoding="utf-8"))
    return {p["pr_key"]: p["metrics"]["overall"] for p in agg["per_pr"]}


def fp_count(m):
    return m["unmatched_fp_count"] + m["matched_count"] - m["matched_tp_count"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r1")
    ap.add_argument("--arms", nargs="+", required=True)
    ap.add_argument("--per-pr", action="store_true")
    a = ap.parse_args()
    per = {arm: load(a.run, arm) for arm in a.arms}
    common = set.intersection(*(set(p) for p in per.values()))
    print(f"{len(common)} PRs scored by every arm\n")
    # G-precision = ReviewBench grounded precision (matched_tp / matched, scorer.ts); A-precision = augmented
    # precision ((matched_tp + novel_tp) / findings). Before 2026-11-28 13:00 the single "precision" column
    # here was the augmented one, which the 11-28 06:10 report mislabelled as grounded.
    print(f"{'arm':24s} {'findings':>8s} {'matchedTP':>9s} {'novelTP':>7s} {'FP':>3s} {'covered':>9s} {'G-recall':>8s} {'G-prec':>7s} {'A-prec':>7s}")
    for arm in a.arms:
        ms = [per[arm][k] for k in common]
        cand = sum(m["candidate_count"] for m in ms)
        tp = sum(m["matched_tp_count"] for m in ms)
        nov = sum(m["novel_tp_count"] for m in ms)
        fp = sum(fp_count(m) for m in ms)
        cov = sum(m["golden_covered_count"] for m in ms)
        g = sum(m["golden_tp_count"] for m in ms)
        matched = sum(m["matched_count"] for m in ms)
        gprec = f"{100 * tp / matched:.1f}%" if matched else "-"
        aprec = f"{100 * (tp + nov) / cand:.1f}%" if cand else "-"
        print(f"{arm:24s} {cand:8d} {tp:9d} {nov:7d} {fp:3d} {cov:5d}/{g:<3d} {100 * cov / g:7.1f}% {gprec:>7s} {aprec:>7s}")
    if a.per_pr:
        print("\nper PR: covered/golden (fp)  for " + " | ".join(a.arms))
        for k in sorted(common):
            cells = [f"{per[arm][k]['golden_covered_count']}/{per[arm][k]['golden_tp_count']} ({fp_count(per[arm][k])})" for arm in a.arms]
            print(f"{k[:48]:48s} " + " | ".join(f"{c:>10s}" for c in cells))


if __name__ == "__main__":
    main()
