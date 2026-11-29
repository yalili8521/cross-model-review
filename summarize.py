"""Print the arm-by-arm table from a run's judge outputs.

  python summarize.py --run r1 [--markdown]

Reads runs/<run>/scoring/<arm>.json (ReviewBench judge output) and
runs/<run>/findings/<arm>/ (finding counts, review time, failed PRs).
Standard library only. Numbers are printed as the judge wrote them; nothing is recomputed.
"""
import argparse
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def arm_rows(run):
    rundir = HERE / "runs" / run
    rows = []
    for score in sorted((rundir / "scoring").glob("*.json")):
        if score.name.endswith(".details.json") or score.name.endswith(".checkpoint.json"):
            continue
        arm = score.stem
        agg = json.loads(score.read_text(encoding="utf-8"))
        mi = agg["micro"]["overall"]
        ma = agg["macro"]["overall"]
        files = list((rundir / "findings" / arm).glob("*.json"))
        docs = [json.loads(f.read_text(encoding="utf-8")) for f in files]
        times = [d.get("usage", {}).get("time_in_ms") for d in docs]
        times = [t / 1000 for t in times if t]
        failed = len(list((rundir / "failed" / arm).glob("*.txt"))) if (rundir / "failed" / arm).exists() else 0
        rows.append({
            "arm": arm,
            "prs_scored": agg.get("pr_count"),
            "failed": failed,
            "findings": mi.get("candidate_count"),
            "matched_tp": mi.get("matched_tp_count"),
            "golden_tp": mi.get("golden_tp_count"),
            "grounded_recall_micro": mi.get("grounded_recall"),
            "grounded_precision_micro": mi.get("grounded_precision"),
            "grounded_recall_macro": ma.get("grounded_recall"),
            "grounded_precision_macro": ma.get("grounded_precision"),
            "augmented_recall_micro": mi.get("augmented_recall"),
            "augmented_precision_micro": mi.get("augmented_precision"),
            "novel_tp": mi.get("novel_tp_count"),
            "median_review_s": round(statistics.median(times)) if times else None,
            "judge": (agg.get("eval_config") or {}).get("matcher_model"),
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r1")
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args()
    rows = arm_rows(a.run)
    if not rows:
        print(f"no scoring files under runs/{a.run}/scoring/")
        return
    cols = [("arm", "Arm"), ("prs_scored", "PRs"), ("failed", "Failed"), ("findings", "Findings"),
            ("matched_tp", "Matched TP"), ("golden_tp", "Golden TP"),
            ("grounded_recall_micro", "G-Recall"), ("grounded_precision_micro", "G-Precision"),
            ("augmented_recall_micro", "A-Recall"), ("augmented_precision_micro", "A-Precision"),
            ("novel_tp", "Novel TP"), ("median_review_s", "Median s")]
    fmt = {k: pct for k in ("grounded_recall_micro", "grounded_precision_micro",
                            "augmented_recall_micro", "augmented_precision_micro")}
    table = [[fmt.get(k, lambda v: "-" if v is None else str(v))(r[k]) for k, _ in cols] for r in rows]
    header = [h for _, h in cols]
    if a.markdown:
        print("| " + " | ".join(header) + " |")
        print("|" + "|".join("---" for _ in header) + "|")
        for t in table:
            print("| " + " | ".join(t) + " |")
    else:
        widths = [max(len(h), *(len(t[i]) for t in table)) for i, h in enumerate(header)]
        print("  ".join(h.ljust(w) for h, w in zip(header, widths)))
        for t in table:
            print("  ".join(c.ljust(w) for c, w in zip(t, widths)))
    judges = {r["judge"] for r in rows}
    print(f"\nmicro = pooled over all findings; judge model(s): {', '.join(str(j) for j in judges)}")
    print("macro (per-PR mean) grounded recall: " + ", ".join(f"{r['arm']} {pct(r['grounded_recall_macro'])}" for r in rows))


if __name__ == "__main__":
    main()
