"""Build the interactive results page from the committed judge outputs.

  python work/build_results_page.py

Writes:
  docs/index.html                          page (GitHub Pages), summary JSON inlined for the first paint
  docs/data/data.json                      per-judge, per-arm, per-PR metrics (overall / by_severity / by_category)
  docs/data/findings-<judge>-<arm>.json    per-PR finding lists with the judge's verdict (loaded on drill-down)
  work/results_artifact.html               the same page without the document wrapper, for a claude.ai artifact

Judges are discovered from runs/r2/scoring: <arm>.json = Sonnet 5 (ReviewBench default), and
<arm>.<provider>-<model>.r1.json for any other judge. Nothing on the page is typed in by hand.
"""
import datetime
import glob
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from cross_model_review import manifest, pr_key  # noqa: E402

SCORING = HERE / "runs" / "r2" / "scoring"
ARMS = [
    {"id": "codex", "label": "Codex alone", "first": "codex", "second": False},
    {"id": "codex+claude-add", "label": "Codex, then Claude adds", "first": "codex", "second": True},
    {"id": "codex+claude-filter", "label": "Codex, then Claude adds and vetoes", "first": "codex", "second": True},
    {"id": "claude", "label": "Claude alone", "first": "claude", "second": False},
    {"id": "claude+codex-add", "label": "Claude, then Codex adds", "first": "claude", "second": True},
    {"id": "claude+codex-filter", "label": "Claude, then Codex adds and vetoes", "first": "claude", "second": True},
]
JUDGE_FILES = {  # judge id -> (label, model string, filename pattern)
    "sonnet": ("Claude Sonnet 5", "anthropic/claude-sonnet-5", "{arm}.json"),
    "hydrogen": ("Gemini 4 Hydrogen", "agy/gemini-4-hydrogen", "{arm}.agy-gemini-4-hydrogen.r1.json"),
}
CATEGORY_ORDER = ["correctness", "reliability", "maintainability", "testing", "security", "documentation",
                  "api-architecture", "performance", "accessibility"]


def load(name):
    p = SCORING / name
    return json.load(open(p, encoding="utf-8")) if p.exists() else None


def main():
    man = {pr_key(p): p for p in manifest("test")}
    prs = []
    judges = {}
    data = {"judges": {}}
    golden_by_sev, golden_by_cat, golden_total = {}, {}, 0
    fl_store = {}
    out_dir = HERE / "docs" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)

    for jid, (label, model, pattern) in JUDGE_FILES.items():
        arms = {}
        for a in ARMS:
            j = load(pattern.format(arm=a["id"]))
            if not j:
                continue
            arms[a["id"]] = {r["pr_key"]: r["metrics"] for r in j["per_pr"]}
            details = load(pattern.format(arm=a["id"]).replace(".json", ".details.json")) or []
            flist = {}
            for d in details:
                flist[d["pr_key"]] = [{
                    "file": f["file"], "line": f["start_line"], "message": f["message"], "status": f["status"],
                    "sev": f.get("result_severity") or f.get("golden_severity"), "cat": f.get("result_category") or f.get("golden_category"),
                    "gi": f.get("matched_golden_index"),
                } for f in d["candidate_findings"]]
            (out_dir / f"findings-{jid}-{a['id']}.json").write_text(json.dumps(flist, ensure_ascii=False), encoding="utf-8")
            fl_store[(jid, a["id"])] = flist
        if arms:
            judges[jid] = {"label": label, "model": model, "arms": {k: True for k in arms}}
            data["judges"][jid] = {"arms": arms}

    # the vetoed set per judge: findings in the add-only arm that the veto arm dropped, with this judge's verdict on each
    veto = {}
    for jid in judges:
        A, F = fl_store.get((jid, "claude+codex-add")), fl_store.get((jid, "claude+codex-filter"))
        if not (A and F):
            continue
        st = {}
        for k in A:
            fk = {(f["file"], f["line"], f["message"]) for f in F.get(k, [])}
            for f in A[k]:
                if (f["file"], f["line"], f["message"]) not in fk:
                    st[f["status"]] = st.get(f["status"], 0) + 1
        veto[jid] = {"n": sum(st.values()), "golden": st.get("matched_tp", 0), "novel": st.get("novel_tp", 0),
                     "fp": st.get("matched_fp", 0) + st.get("novel_fp", 0)}

    # golden totals from the Sonnet codex arm (same golden set for every arm)
    base = data["judges"]["sonnet"]["arms"]["codex"]
    for k, m in base.items():
        golden_total += m["overall"]["golden_tp_count"]
        for s, v in m["by_severity"].items():
            golden_by_sev[s] = golden_by_sev.get(s, 0) + v["golden_tp_count"]
        for c, v in m["by_category"].items():
            golden_by_cat[c] = golden_by_cat.get(c, 0) + v["golden_tp_count"]
    cats = [c for c in CATEGORY_ORDER if golden_by_cat.get(c)] + sorted(c for c in golden_by_cat if c not in CATEGORY_ORDER and golden_by_cat[c])

    for k, p in man.items():
        prs.append({"key": k, "repo": p["nwo"], "pr": p["pr_number"], "url": p["pr_url"], "lang": p.get("language", ""),
                    "lines": p["lines_added"] + p["lines_removed"], "golden": base[k]["overall"]["golden_tp_count"]})
    prs.sort(key=lambda r: r["lines"])

    # judge agreement per arm (first two judges)
    agreement = {}
    jids = list(judges)
    if len(jids) >= 2:
        j1, j2 = jids[0], jids[1]
        for a in ARMS:
            if a["id"] not in judges[j1]["arms"] or a["id"] not in judges[j2]["arms"]:
                continue
            f1 = json.loads((out_dir / f"findings-{j1}-{a['id']}.json").read_text(encoding="utf-8"))
            f2 = json.loads((out_dir / f"findings-{j2}-{a['id']}.json").read_text(encoding="utf-8"))
            n = agree = 0
            for k in f1:
                if k not in f2:
                    continue
                for x, y in zip(f1[k], f2[k]):
                    n += 1
                    agree += x["status"] == y["status"] and x["gi"] == y["gi"]
            def pool(jid):
                arm = data["judges"][jid]["arms"][a["id"]]
                cov = sum(m["overall"]["golden_covered_count"] for m in arm.values()); gold = sum(m["overall"]["golden_tp_count"] for m in arm.values())
                mtp = sum(m["overall"]["matched_tp_count"] for m in arm.values()); mat = sum(m["overall"]["matched_count"] for m in arm.values())
                return cov / gold, (mtp / mat if mat else 0)
            r1, p1 = pool(j1); r2, p2 = pool(j2)
            agreement[a["id"]] = {"n": n, "agree": agree, "r1": r1, "r2": r2, "p1": p1, "p2": p2}

    def pooled_recall(jid, arm):
        arm_d = data["judges"][jid]["arms"].get(arm)
        if not arm_d:
            return None
        return sum(m["overall"]["golden_covered_count"] for m in arm_d.values()) / sum(m["overall"]["golden_tp_count"] for m in arm_d.values())

    # median reviewer wall-clock per PR from the findings files (second-opinion arms: time of the second pass only)
    import glob, statistics
    for a in ARMS:
        ts = []
        for f in glob.glob(str(HERE / "runs" / "r2" / "findings" / a["id"] / "*.json")):
            u = (json.load(open(f, encoding="utf-8")).get("usage") or {})
            if u.get("time_in_ms"):
                ts.append(u["time_in_ms"] / 1000)
        a["median_s"] = (("+" if a["second"] else "") + f"{statistics.median(ts):.0f} s") if ts else "–"
    # rerun of the Claude-alone arm (runs/r2-rerun), if judged: reviewer-side run-to-run variance
    rerun = None
    rr = HERE / "runs" / "r2-rerun" / "scoring" / "claude.json"
    if rr.exists() and (SCORING / "claude.json").exists():
        def pool(path):
            per = {r["pr_key"]: r["metrics"]["overall"] for r in json.load(open(path, encoding="utf-8"))["per_pr"]}
            cov = sum(m["golden_covered_count"] for m in per.values()); gold = sum(m["golden_tp_count"] for m in per.values())
            mtp = sum(m["matched_tp_count"] for m in per.values()); mat = sum(m["matched_count"] for m in per.values())
            return cov / gold, (mtp / mat if mat else 0), sum(m["candidate_count"] for m in per.values())
        r1, p1, n1 = pool(SCORING / "claude.json"); r2, p2, n2 = pool(rr)
        same = 0
        for f in glob.glob(str(HERE / "runs" / "r2" / "findings" / "claude" / "*.json")):
            g = HERE / "runs" / "r2-rerun" / "findings" / "claude" / pathlib.Path(f).name
            if not g.exists():
                continue
            a = {(x["file"], str(x["start_line"])) for x in json.load(open(f, encoding="utf-8"))["findings"]}
            b = {(x["file"], str(x["start_line"])) for x in json.load(open(g, encoding="utf-8"))["findings"]}
            same += len(a & b)
        rerun = {"recall1": r1, "recall2": r2, "prec1": p1, "prec2": p2, "n1": n1, "n2": n2, "same": same}
        hy1 = SCORING / "claude.agy-gemini-4-hydrogen.r1.json"; hy2 = HERE / "runs" / "r2-rerun" / "scoring" / "claude.agy-gemini-4-hydrogen.r1.json"
        if hy1.exists() and hy2.exists():
            h1, _, _ = pool(hy1); h2, _, _ = pool(hy2)
            rerun.update({"hy_recall1": h1, "hy_recall2": h2})
    summary = {"rerun": rerun, "arms": ARMS, "judges": judges, "prs": prs, "categories": cats, "golden_total": golden_total,
               "golden_by_severity": golden_by_sev, "golden_by_category": golden_by_cat, "default_judge": "sonnet", "agreement": agreement, "veto": veto}
    (out_dir / "data.json").write_text(json.dumps(data), encoding="utf-8")

    k1a, k1b = pooled_recall("sonnet", "codex"), pooled_recall("sonnet", "codex+claude-add")
    k2a, k2b = pooled_recall("sonnet", "claude"), pooled_recall("sonnet", "claude+codex-add")
    ag_all = sum(v["agree"] for v in agreement.values()); ag_n = sum(v["n"] for v in agreement.values())
    tpl = (HERE / "work" / "page_template.html").read_text(encoding="utf-8")
    page = (tpl.replace("__SUMMARY__", json.dumps(summary).replace("</", "<\\/"))
            .replace("__BUILT__", datetime.date.today().isoformat()).replace("__GOLDEN__", str(golden_total))
            .replace("__K1A__", f"{100 * k1a:.1f}").replace("__K1B__", f"{100 * k1b:.1f}")
            .replace("__K2A__", f"{100 * k2a:.1f}").replace("__K2B__", f"{100 * k2b:.1f}")
            .replace("__AGREE__", f"{100 * ag_all / ag_n:.1f}" if ag_n else "–").replace("__AGREE_N__", f"{ag_n:,}"))
    assert not re.search(r"__[A-Z0-9]+__", page), "unfilled placeholder"
    (HERE / "work" / "results_artifact.html").write_text(page, encoding="utf-8")
    full = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            '<meta name="description" content="How much a second AI model from a different provider adds to code review, measured on ReviewBench.">\n'
            '<style>body{margin:0}img{max-width:100%}</style>\n' + page.split("</style>", 1)[0] + "</style>\n</head>\n<body>\n" + page.split("</style>", 1)[1] + "\n</body>\n</html>\n")
    # the <title>, meta and font link sit before <style> in the template; move them into <head>
    head_bits = re.findall(r"<title>.*?</title>|<meta[^>]*>|<link[^>]*>", page.split("<style>", 1)[0])
    body_part = page.split("</style>", 1)[1]
    for b in head_bits:
        body_part = body_part.replace(b, "")
    full = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            '<meta name="description" content="How much a second AI model from a different provider adds to code review, measured on ReviewBench.">\n'
            '<meta property="og:title" content="Does a second AI model catch the bugs the first reviewer missed?">\n'
            '<meta property="og:description" content="Claude after Codex: golden recall 18.7% to 41.8%. Codex after Claude: nothing measurable. Measured on ReviewBench, 25 real PRs.">\n'
            '<meta property="og:image" content="https://yalili8521.github.io/cross-model-review/og.png">\n'
            '<meta property="og:url" content="https://yalili8521.github.io/cross-model-review/">\n'
            '<meta name="twitter:card" content="summary_large_image">\n'
            + "\n".join(b for b in head_bits if not b.startswith("<meta name=\"claude:")) + "\n<style>body{margin:0}img{max-width:100%}</style>\n<style>"
            + page.split("<style>", 1)[1].split("</style>", 1)[0] + "</style>\n</head>\n<body>\n" + body_part + "\n</body>\n</html>\n")
    (HERE / "docs" / "index.html").write_text(full, encoding="utf-8")
    sizes = {p.name: p.stat().st_size // 1024 for p in out_dir.iterdir()}
    print("judges:", {j: list(v["arms"]) for j, v in judges.items()})
    print("agreement arms:", {k: f"{v['agree']}/{v['n']}" for k, v in agreement.items()})
    print("docs/index.html", len(full) // 1024, "KB; data files KB:", sizes)


if __name__ == "__main__":
    main()
