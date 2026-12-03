"""Confidence-floor sweep for the veto arm (runs/r2-veto-conf).

  python work/veto_confidence_sweep.py [--run r2-veto-conf] [--judge sonnet|hydrogen]

The second pass in r2-veto-conf is Codex re-reviewing the ORIGINAL r2 Claude findings (312, copied
unchanged) with one change to the output format: every reject carries a confidence in [0, 1]. The
review instructions are byte-identical to r2. Because the rejected findings are exactly the r2 Claude
findings, the chosen judge's verdict on each one already exists in runs/r2/scoring/claude*.details.json,
so a veto floor can be evaluated without any new judging: at floor t, drop a Claude finding only if
Codex rejected it with confidence >= t, then recount golden issues covered and false positives among the
findings that remain. (Codex's new additions are ignored here; this sweep is about vetoes only.)

Prints, per floor: findings dropped, dropped findings that covered golden issues, golden issues lost,
false positives removed, golden recall of what remains, and a per-reject table.
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from cross_model_review import manifest, pr_key  # noqa: E402

JUDGE = {"sonnet": "claude.details.json", "hydrogen": "claude.agy-gemini-4-hydrogen.r1.details.json"}
JUDGE_SCORE = {"sonnet": "claude.json", "hydrogen": "claude.agy-gemini-4-hydrogen.r1.json"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r2-veto-conf")
    ap.add_argument("--judge", default="sonnet", choices=list(JUDGE))
    a = ap.parse_args()
    det = {d["pr_key"]: d["candidate_findings"] for d in
           json.load(open(HERE / "runs" / "r2" / "scoring" / JUDGE[a.judge], encoding="utf-8"))}
    score = {r["pr_key"]: r["metrics"]["overall"] for r in
             json.load(open(HERE / "runs" / "r2" / "scoring" / JUDGE_SCORE[a.judge], encoding="utf-8"))["per_pr"]}
    golden_total = sum(m["golden_tp_count"] for m in score.values())
    base_cov = sum(m["golden_covered_count"] for m in score.values())

    # rejects with confidence, per PR, from the extra files the second pass wrote
    rejects = []   # (pr_key, index, confidence, status, covered golden indices)
    prs_done = 0
    for p in manifest("test"):
        k = pr_key(p)
        ex = HERE / "runs" / a.run / "raw" / "claude+codex-add" / f"{k}.extra.json"
        if not ex.exists():
            continue
        prs_done += 1
        e = json.load(open(ex, encoding="utf-8"))
        conf = {int(i): float(c) for i, c in (e.get("reject_confidence") or {}).items()}
        first = json.load(open(HERE / "runs" / "r2" / "findings" / "claude" / f"{k}.json", encoding="utf-8"))["findings"]
        verdicts = det.get(k, [])
        for i in e.get("reject", []):
            v = verdicts[i] if i < len(verdicts) else None
            st = v["status"] if v else "?"
            cov = (v.get("covered_golden_indices") or ([v["matched_golden_index"]] if v.get("matched_golden_index") is not None else [])) if v else []
            rejects.append((k, i, conf.get(i), st, cov, first[i]["file"] if i < len(first) else "?"))
    print(f"{a.run}: {prs_done}/25 PRs have a second pass; {len(rejects)} rejects; judge = {a.judge}")
    if not rejects:
        return
    n_conf = sum(1 for r in rejects if r[2] is not None)
    print(f"rejects with a confidence value: {n_conf}/{len(rejects)}")
    from collections import Counter
    print("reject verdicts:", dict(Counter(r[3] for r in rejects)))

    # golden coverage lost at a floor: golden indices covered ONLY by dropped findings
    def covered_by_remaining(k, dropped):
        s = set()
        for j, v in enumerate(det.get(k, [])):
            if j in dropped or v["status"] != "matched_tp":
                continue
            s.update(v.get("covered_golden_indices") or [v["matched_golden_index"]])
        return s

    def covered_all(k):
        return covered_by_remaining(k, set())

    print(f"\n{'floor':>5} {'dropped':>7} {'drop_fp':>7} {'drop_tp':>7} {'golden_lost':>11} {'recall':>7}  (baseline recall {100*base_cov/golden_total:.1f}%, {base_cov}/{golden_total})")
    for t in [0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.01]:
        dropped = [r for r in rejects if r[2] is not None and r[2] >= t]
        lost = 0
        by_pr = {}
        for r in dropped:
            by_pr.setdefault(r[0], set()).add(r[1])
        cov_now = 0
        for k in score:
            d = by_pr.get(k, set())
            cov_now += len(covered_by_remaining(k, d)) if d else len(covered_all(k))
        fp = sum(1 for r in dropped if r[3] in ("matched_fp", "novel_fp"))
        tp = sum(1 for r in dropped if r[3] in ("matched_tp", "novel_tp"))
        lost = sum(len(covered_all(k)) for k in score) - cov_now
        label = "none" if t > 1 else f"{t:.2f}"
        print(f"{label:>5} {len(dropped):7} {fp:7} {tp:7} {lost:11} {100*cov_now/golden_total:6.1f}%")

    print("\nper reject (confidence, judge status, file):")
    for r in sorted(rejects, key=lambda r: -(r[2] if r[2] is not None else -1)):
        print(f"  {r[2] if r[2] is not None else '  -  '}  {r[3]:11} {r[0][:28]:28} #{r[1]:<3} {r[5]}")



if __name__ == "__main__":
    main()
