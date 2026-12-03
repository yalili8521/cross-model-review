"""Reviewer-side noise: compare the Claude single arm in two runs on the same 25 PRs.

  python work/compare_rerun.py [--a r2] [--b r2-rerun] [--arm claude]

Finding sets: per PR, how many findings each run produced and how many are shared (same file and
start line; message text is free-form, so a location match is the stable key). If both runs have a
Sonnet scoring file (runs/<run>/scoring/<arm>.json), it also prints golden recall, grounded precision
and per-PR golden coverage for each, and the golden issues covered by only one run.
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def findings(run, arm):
    out = {}
    for p in sorted((HERE / "runs" / run / "findings" / arm).glob("*.json")):
        d = json.load(open(p, encoding="utf-8"))
        out[p.stem] = d["findings"]
    return out


def scoring(run, arm):
    p = HERE / "runs" / run / "scoring" / f"{arm}.json"
    if not p.exists():
        return None
    j = json.load(open(p, encoding="utf-8"))
    return {r["pr_key"]: r["metrics"]["overall"] for r in j["per_pr"]}


def details(run, arm):
    p = HERE / "runs" / run / "scoring" / f"{arm}.details.json"
    if not p.exists():
        return None
    return {d["pr_key"]: d["candidate_findings"] for d in json.load(open(p, encoding="utf-8"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="r2")
    ap.add_argument("--b", default="r2-rerun")
    ap.add_argument("--arm", default="claude")
    a = ap.parse_args()
    A, B = findings(a.a, a.arm), findings(a.b, a.arm)
    keys = sorted(set(A) & set(B))
    print(f"{a.arm}: {a.a} has {len(A)} PRs, {a.b} has {len(B)} PRs, {len(keys)} in common")
    tot_a = tot_b = shared = 0
    print(f"{'PR':44} {a.a:>6} {a.b:>6} shared")
    for k in keys:
        la = {(f["file"], str(f["start_line"])) for f in A[k]}
        lb = {(f["file"], str(f["start_line"])) for f in B[k]}
        s = len(la & lb)
        tot_a += len(A[k]); tot_b += len(B[k]); shared += s
        print(f"{k[:44]:44} {len(A[k]):6} {len(B[k]):6} {s:6}")
    print(f"{'TOTAL':44} {tot_a:6} {tot_b:6} {shared:6}")
    print(f"location overlap: {shared}/{tot_a} of {a.a} ({100*shared/tot_a:.1f}%), {shared}/{tot_b} of {a.b} ({100*shared/tot_b:.1f}%)")

    SA, SB = scoring(a.a, a.arm), scoring(a.b, a.arm)
    if not (SA and SB):
        print("\n(no Sonnet scoring for both runs yet; judge the rerun with judge.ps1 -Run", a.b, "-Arm", a.arm, "to get recall)")
        return
    def pooled(S):
        gold = sum(m["golden_tp_count"] for m in S.values()); cov = sum(m["golden_covered_count"] for m in S.values())
        mt = sum(m["matched_tp_count"] for m in S.values()); ma = sum(m["matched_count"] for m in S.values())
        return cov, gold, 100 * cov / gold, 100 * mt / ma if ma else 0
    ca, ga, ra, pa = pooled(SA); cb, gb, rb, pb = pooled(SB)
    print(f"\ngolden recall: {a.a} {ca}/{ga} = {ra:.1f}%   {a.b} {cb}/{gb} = {rb:.1f}%   gap {rb-ra:+.1f} pts")
    print(f"grounded precision: {a.a} {pa:.1f}%   {a.b} {pb:.1f}%   gap {pb-pa:+.1f} pts")
    DA, DB = details(a.a, a.arm), details(a.b, a.arm)
    if DA and DB:
        only_a = only_b = both = 0
        for k in keys:
            ga_ = {i for f in DA.get(k, []) if f["status"] == "matched_tp" for i in (f.get("covered_golden_indices") or [f["matched_golden_index"]])}
            gb_ = {i for f in DB.get(k, []) if f["status"] == "matched_tp" for i in (f.get("covered_golden_indices") or [f["matched_golden_index"]])}
            only_a += len(ga_ - gb_); only_b += len(gb_ - ga_); both += len(ga_ & gb_)
        print(f"golden issues covered: both runs {both}, only {a.a} {only_a}, only {a.b} {only_b}")


if __name__ == "__main__":
    main()
