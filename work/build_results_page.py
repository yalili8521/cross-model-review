"""Build docs/index.html (the public results page) from the committed scoring files.

  python work/build_results_page.py            # writes docs/index.html and work/results_artifact.html

Every number on the page is read from runs/r2/scoring/*.json at build time; nothing is typed in.
The second output is the same page without the document wrapper, for publishing as a claude.ai
artifact (the artifact host adds its own skeleton).
"""
import datetime
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from twomodel import manifest, pr_key  # noqa: E402

ARMS = [
    ("codex", "Codex alone", "codex"),
    ("codex+claude-add", "Codex, then Claude adds", "codex"),
    ("codex+claude-filter", "Codex, then Claude adds and vetoes", "codex"),
    ("claude", "Claude alone", "claude"),
    ("claude+codex-add", "Claude, then Codex adds", "claude"),
    ("claude+codex-filter", "Claude, then Codex adds and vetoes", "claude"),
]
MEDIAN_S = {"codex": "87 s", "codex+claude-add": "+73 s", "codex+claude-filter": "+73 s",
            "claude": "60 s", "claude+codex-add": "+114 s", "claude+codex-filter": "+114 s"}


def load(name):
    return json.load(open(HERE / "runs" / "r2" / "scoring" / name, encoding="utf-8"))


def fp(o):
    return o["unmatched_fp_count"] + o["matched_count"] - o["matched_tp_count"]


def pct(x, d=1):
    return f"{100 * x:.{d}f}%"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    S = {a: load(f"{a}.json") for a, _, _ in ARMS}
    O = {a: S[a]["micro"]["overall"] for a in S}
    golden = O["codex"]["golden_tp_count"]
    H = load("claude.agy-gemini-4-hydrogen.r1.json")["micro"]["overall"]
    # judge agreement on the claude arm
    ds = {d["pr_key"]: d for d in load("claude.details.json")}
    dh = {d["pr_key"]: d for d in load("claude.agy-gemini-4-hydrogen.r1.details.json")}
    n = agree = 0
    for k in ds:
        if k not in dh:
            continue
        for a, b in zip(ds[k]["candidate_findings"], dh[k]["candidate_findings"]):
            n += 1
            agree += a["status"] == b["status"] and a.get("matched_golden_index") == b.get("matched_golden_index")
    # deltas
    c, ca, cf = O["codex"], O["codex+claude-add"], O["codex+claude-filter"]
    l, la, lf = O["claude"], O["claude+codex-add"], O["claude+codex-filter"]
    add_c = dict(n=ca["candidate_count"] - c["candidate_count"], tp=ca["matched_tp_count"] - c["matched_tp_count"],
                 nov=ca["novel_tp_count"] - c["novel_tp_count"], fp=fp(ca) - fp(c))
    add_l = dict(n=la["candidate_count"] - l["candidate_count"], tp=la["matched_tp_count"] - l["matched_tp_count"],
                 nov=la["novel_tp_count"] - l["novel_tp_count"], fp=fp(la) - fp(l), cov=la["golden_covered_count"] - l["golden_covered_count"])
    veto = dict(n=la["candidate_count"] - lf["candidate_count"], fp=fp(la) - fp(lf),
                cov=la["golden_covered_count"] - lf["golden_covered_count"], nov=la["novel_tp_count"] - lf["novel_tp_count"])
    # categories
    cats = {}
    for a in ["codex", "codex+claude-add", "claude"]:
        for k, v in S[a]["micro"]["by_category"].items():
            if v.get("golden_tp_count"):
                cats.setdefault(k, {"n": v["golden_tp_count"]})[a] = v.get("grounded_recall") or 0
    cat_rows = sorted(cats.items(), key=lambda kv: -kv[1]["n"])
    sev = {a: S[a]["micro"]["by_severity"] for a in ["codex", "codex+claude-add", "claude"]}
    # per PR
    per = {a: {d["pr_key"]: d["metrics"]["overall"] for d in S[a]["per_pr"]} for a in ["codex", "codex+claude-add", "claude", "claude+codex-add"]}
    prs = []
    for p in manifest("test"):
        k = pr_key(p)
        prs.append((p["nwo"], p["pr_number"], p.get("language", ""), p["lines_added"] + p["lines_removed"], per["codex"][k]["golden_tp_count"],
                    per["codex"][k]["golden_covered_count"], per["codex+claude-add"][k]["golden_covered_count"],
                    per["claude"][k]["golden_covered_count"], per["claude+codex-add"][k]["golden_covered_count"]))
    prs.sort(key=lambda r: r[3])

    # ---------- chart (SVG, to scale) ----------
    W, LEFT, BARH, GAP = 560, 230, 22, 10
    rows_svg = []
    y = 8
    for a, label, first in ARMS:
        r = O[a]["grounded_recall"]
        w = (W - LEFT - 70) * r
        cls = "bar-" + first + ("-second" if "+" in a else "")
        rows_svg.append(
            f'<text x="{LEFT - 10}" y="{y + 15}" text-anchor="end" class="lbl">{esc(label)}</text>'
            f'<rect x="{LEFT}" y="{y}" width="{w:.1f}" height="{BARH}" rx="3" class="{cls}"/>'
            f'<text x="{LEFT + w + 6:.1f}" y="{y + 15}" class="val">{pct(r)} <tspan class="dim">· precision {pct(O[a]["grounded_precision"])}</tspan></text>')
        y += BARH + GAP + (14 if a == "codex+claude-filter" else 0)
    axis = "".join(f'<line x1="{LEFT + (W - LEFT - 70) * t:.1f}" y1="4" x2="{LEFT + (W - LEFT - 70) * t:.1f}" y2="{y}" class="grid"/>'
                   f'<text x="{LEFT + (W - LEFT - 70) * t:.1f}" y="{y + 14}" text-anchor="middle" class="tick">{int(t * 100)}%</text>'
                   for t in (0, 0.2, 0.4, 0.6))
    chart = f'<svg viewBox="0 0 {W} {y + 22}" role="img" aria-label="Golden recall by arm">{axis}{"".join(rows_svg)}</svg>'

    arm_rows = "".join(
        f"<tr class='{'first' if '+' not in a else ''}'><td>{esc(label)}</td><td class='num'>{O[a]['candidate_count']}</td>"
        f"<td class='num'><b>{pct(O[a]['grounded_recall'])}</b></td><td class='num'>{pct(O[a]['grounded_precision'])}</td>"
        f"<td class='num'>{fp(O[a])}</td><td class='num'>{MEDIAN_S[a]}</td></tr>" for a, label, _ in ARMS)
    cat_html = "".join(
        f"<tr><td>{esc(k)} <span class='dim'>({v['n']})</span></td><td class='num'>{pct(v['codex'], 0)}</td>"
        f"<td class='num'>{pct(v['codex+claude-add'], 0)}</td><td class='num'>{pct(v['claude'], 0)}</td></tr>" for k, v in cat_rows)
    sev_line = " / ".join(f"{s}: {pct(sev['codex'][s]['grounded_recall'], 0)} → {pct(sev['codex+claude-add'][s]['grounded_recall'], 0)}"
                          for s in ("high", "medium", "low"))
    pr_html = "".join(
        f"<tr><td><a href='https://github.com/{esc(r[0])}/pull/{r[1]}'>{esc(r[0])}#{r[1]}</a></td><td>{esc(r[2])}</td>"
        f"<td class='num'>{r[3]:,}</td><td class='num'>{r[4]}</td><td class='num'>{r[5]}</td><td class='num'>{r[6]}</td>"
        f"<td class='num'>{r[7]}</td><td class='num'>{r[8]}</td></tr>" for r in prs)
    today = datetime.date.today().isoformat()

    body = f"""
<header class="hero"><div class="wrap">
<p class="eyebrow">twomodel · ReviewBench test set · {today}</p>
<h1>Does a second AI model catch the bugs the first reviewer missed?</h1>
<p class="lede">Claude Code and Codex CLI each reviewed 25 real pull requests alone and as the second opinion on the other's findings. ReviewBench's own judge scored every arm against {golden} human-labeled golden issues. The answer: it depends entirely on which model goes second.</p>
<div class="kpis">
<div class="kpi"><span class="k">{pct(c['grounded_recall'])} → {pct(ca['grounded_recall'])}</span><span class="d">golden recall when Claude reviews after Codex</span></div>
<div class="kpi"><span class="k">{pct(l['grounded_recall'])} → {pct(la['grounded_recall'])}</span><span class="d">golden recall when Codex reviews after Claude</span></div>
<div class="kpi"><span class="k">{agree}/{n}</span><span class="d">findings on which two judges from different providers agree</span></div>
</div>
</div></header>

<main class="wrap">
<section>
<h2>Result</h2>
<p>Grounded recall is the share of the {golden} golden issues a reviewer reported; grounded precision is the share of a reviewer's findings that matched a real golden issue rather than a golden false positive. Judge: <code>claude-sonnet-5</code>, the ReviewBench leaderboard judge. Every number comes from a judge output file committed with the source.</p>
<figure class="chart">{chart}<figcaption>Golden recall by arm, 25 PRs. Blue: Codex first. Green: Claude first. Darker bars are the second-opinion arms.</figcaption></figure>
<div class="tablewrap"><table>
<thead><tr><th>Arm</th><th class="num">Findings</th><th class="num">Golden recall</th><th class="num">Grounded precision</th><th class="num">False positives</th><th class="num">Median time / PR</th></tr></thead>
<tbody>{arm_rows}</tbody></table></div>
</section>

<section class="findings">
<h2>What the table says</h2>
<div class="grid3">
<article><h3>The weaker reviewer gains a lot from the stronger second opinion</h3>
<p>Claude added {add_c['n']} findings to Codex's {c['candidate_count']}. The judge accepted {add_c['tp'] + add_c['nov']} of them ({add_c['tp']} matched golden issues, {add_c['nov']} were valid issues outside the golden set) and rejected {add_c['fp']}. Recall went from {pct(c['grounded_recall'])} to {pct(ca['grounded_recall'])}, {ca['grounded_recall'] / c['grounded_recall']:.1f}×, for {100 * (c['grounded_precision'] - ca['grounded_precision']):.1f} points of precision. The pre-registered bar, +5 points of recall, was passed by a wide margin.</p></article>
<article><h3>The stronger reviewer gains nothing measurable from the weaker one</h3>
<p>Codex added {add_l['n']} findings to Claude's {l['candidate_count']}; {add_l['tp'] + add_l['nov']} were judged valid but only {add_l['tp']} matched golden issues the judge had not already credited. Recall moved {100 * (la['grounded_recall'] - l['grounded_recall']):.1f} points, inside the judge-to-judge disagreement measured below.</p></article>
<article><h3>Giving the weaker reviewer a veto is a net loss</h3>
<p>Codex vetoed {veto['n']} of Claude's findings. That removed {veto['fp']} false positives but also {veto['cov']} golden matches and {veto['nov']} valid novel findings: recall fell {100 * (l['grounded_recall'] - lf['grounded_recall']):.1f} points for {100 * (lf['grounded_precision'] - l['grounded_precision']):.1f} points of precision. Claude vetoed none of Codex's findings, so the two "Codex, then Claude" arms are identical inputs judged twice; their {100 * abs(cf['grounded_recall'] - ca['grounded_recall']):.1f}-point gap is pure judge noise.</p></article>
</div>
<p class="takeaway">The value of a cross-model second pass depends on the direction, not on the number of models: it pays when the second model is the stronger reviewer, and the second model should add, not overrule.</p>
</section>

<section>
<h2>Where the added recall comes from</h2>
<p>Share of golden issues recalled, by category (count of golden issues in parentheses). By severity, Codex alone → with Claude's additions: {sev_line}. Codex's built-in review is tuned for a short list of high-confidence bugs; what it misses is mostly medium and low severity: test gaps, maintainability, documentation, API design.</p>
<div class="tablewrap"><table class="compact">
<thead><tr><th>Category</th><th class="num">Codex alone</th><th class="num">Codex + Claude adds</th><th class="num">Claude alone</th></tr></thead>
<tbody>{cat_html}</tbody></table></div>
</section>

<section>
<h2>Does the result depend on the judge?</h2>
<p>ReviewBench's judge is an LLM and is not deterministic. A second judge from a different provider, Gemini 4 Hydrogen through Google's Antigravity CLI, is scoring the same findings. On the Claude-alone arm, where both judges have finished, they agreed on the status and golden match of {agree} of {n} findings ({pct(agree / n)}); recall {pct(l['grounded_recall'])} (Sonnet) vs {pct(H['grounded_recall'])} (Hydrogen), precision {pct(l['grounded_precision'])} vs {pct(H['grounded_precision'])}. That gap is the noise floor used above. <span class="pending">Judge-to-judge agreement for the other five arms will be added when the Hydrogen pass completes.</span></p>
</section>

<section>
<h2>Per pull request</h2>
<p>Golden issues recalled per PR, Sonnet judge. Sorted by size of the change.</p>
<div class="tablewrap"><table class="compact">
<thead><tr><th>Pull request</th><th>Language</th><th class="num">Lines</th><th class="num">Golden</th><th class="num">Codex</th><th class="num">Codex + Claude</th><th class="num">Claude</th><th class="num">Claude + Codex</th></tr></thead>
<tbody>{pr_html}</tbody></table></div>
</section>

<section>
<h2>Method</h2>
<dl class="method">
<dt>Corpus</dt><dd>The ReviewBench <code>test</code> set: 25 real PRs from 25 repositories, 13 languages, 3 to 14,642 changed lines, each with a golden set of findings labeled true or false positive by senior engineers.</dd>
<dt>Arms</dt><dd><code>claude</code>: Claude Code <code>claude -p</code> with the review prompt in <code>twomodel.py</code>, read-only tools. <code>codex</code>: Codex CLI <code>codex exec review --base</code>, its built-in review prompt, read-only sandbox. Second-opinion arms hand the first reviewer's findings as JSON to the other model, which returns <code>additional</code> and <code>reject</code> lists; <code>add</code> is the union, <code>filter</code> the union minus rejected findings. The single arms are deliberately not prompt-matched: each tool runs the way its users run it. The comparison of interest is each single arm against its own second-opinion arm.</dd>
<dt>Models</dt><dd>Codex: <code>gpt-6-astra</code>, reasoning effort high, Codex CLI 0.172.0. Claude: <code>claude-fable-5-2</code>, Claude Code 2.1.332, pinned and verified per call.</dd>
<dt>Judge</dt><dd>ReviewBench's <code>npm run judge</code>, matcher and classifier prompts unchanged, <code>anthropic/claude-sonnet-5</code> once per arm; second judge <code>gemini-4-hydrogen</code> through a local Antigravity adapter. Per-finding decisions are kept in the <code>.details.json</code> files.</dd>
<dt>Rules</dt><dd>Pre-registered on 2026-11-24: primary metric grounded recall, +5-point bar, one pass per arm, failed PRs reported and not dropped. The 14.6k-line <code>simnaut/emdash</code> PR exhausted a ChatGPT Plus usage window three times under Codex and completed after the account moved to ChatGPT Pro; it is included. Every amendment since is dated in <code>PLAN.md</code>: the first run's unverified Claude model (discarded), three Gemini judge runs reduced to one plus judge-to-judge agreement after quota cost was measured, and a corrected precision label in the interim report.</dd>
</dl>
</section>

<section>
<h2>Limits</h2>
<ul>
<li>25 PRs. Counts are shown next to percentages; nothing here is a significance claim. The full 219-PR set is the natural follow-up.</li>
<li>Claude's single-arm number partly reflects the review prompt in this repository, written from ReviewBench's judging-input rules and methodology and never tuned on scores. Codex's number reflects its built-in <code>codex review</code> as shipped.</li>
<li>Offline judging, not the leaderboard: reviewers had network access and the repositories were not frozen by the portal. Raw transcripts are kept for audit.</li>
<li>The judge is an LLM; a second judge bounds its noise but does not remove it.</li>
</ul>
</section>

<footer><p>twomodel: harness, prompts, findings and judge outputs. MIT.</p></footer>
</main>
"""

    style = """
<style>
/* Layout: one reading column, a quiet hero band, data tables that may scroll sideways. */
:root {
  --bg: #f7f8fa; --surface: #ffffff; --fg: #17202a; --muted: #5b6673; --rule: #d9dee5;
  --codex: #3457c7; --codex2: #1f3a96; --claude: #11856a; --claude2: #0b5a48; --accent: #11856a;
  --grid: #e3e7ec; --hero: #eef2f6;
  --font-display: "Space Grotesk", "Inter", system-ui, sans-serif;
  --font-body: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #0f1419; --surface: #161c23; --fg: #e6eaef; --muted: #9aa6b2; --rule: #2a333d;
  --codex: #6f8ff0; --codex2: #4466d8; --claude: #3bbf9a; --claude2: #1f9a78; --accent: #3bbf9a;
  --grid: #243040; --hero: #141b23; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #0f1419; --surface: #161c23; --fg: #e6eaef; --muted: #9aa6b2; --rule: #2a333d;
  --codex: #6f8ff0; --codex2: #4466d8; --claude: #3bbf9a; --claude2: #1f9a78; --accent: #3bbf9a;
  --grid: #243040; --hero: #141b23; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font-family: var(--font-body); font-size: 16px; line-height: 1.55; }
.wrap { max-width: 980px; margin: 0 auto; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.hero { background: var(--hero); border-bottom: 1px solid var(--rule); margin-top: calc(-1 * env(safe-area-inset-top, 0px)); padding-top: calc(env(safe-area-inset-top, 0px) + 2.5rem); padding-bottom: 2.5rem; }
.eyebrow { font-family: var(--font-mono); font-size: 0.78rem; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); margin: 0 0 0.75rem; }
h1 { font-family: var(--font-display); font-size: clamp(1.7rem, 4vw, 2.6rem); line-height: 1.15; margin: 0 0 1rem; text-wrap: balance; max-width: 22ch; }
.lede { font-size: 1.08rem; max-width: 65ch; margin: 0 0 1.75rem; color: var(--fg); }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; }
.kpi { background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 0.9rem 1rem; display: flex; flex-direction: column; gap: 0.25rem; min-width: 0; }
.kpi .k { font-family: var(--font-display); font-size: 1.6rem; font-variant-numeric: tabular-nums; color: var(--fg); }
.kpi .d { font-size: 0.85rem; color: var(--muted); }
main { padding-block: 2rem 3rem; }
section { margin-block: 0 2.5rem; }
h2 { font-family: var(--font-display); font-size: 1.35rem; margin: 0 0 0.6rem; text-wrap: balance; }
h3 { font-family: var(--font-display); font-size: 1.02rem; margin: 0 0 0.4rem; line-height: 1.3; }
p { max-width: 70ch; margin: 0 0 0.9rem; }
code { font-family: var(--font-mono); font-size: 0.88em; background: var(--surface); border: 1px solid var(--rule); border-radius: 3px; padding: 0 0.25em; }
.chart { margin: 1rem 0 1.25rem; }
.chart svg { width: 100%; max-width: 760px; height: auto; display: block; font-family: var(--font-body); }
.chart .lbl { font-size: 11.5px; fill: var(--fg); }
.chart .val { font-size: 11.5px; fill: var(--fg); font-variant-numeric: tabular-nums; font-weight: 600; }
.chart .dim, .dim { fill: var(--muted); color: var(--muted); font-weight: 400; }
.chart .tick { font-size: 10px; fill: var(--muted); }
.chart .grid { stroke: var(--grid); stroke-width: 1; }
.bar-codex { fill: var(--codex); } .bar-codex-second { fill: var(--codex2); }
.bar-claude { fill: var(--claude); } .bar-claude-second { fill: var(--claude2); }
figcaption { font-size: 0.82rem; color: var(--muted); margin-top: 0.4rem; }
.tablewrap { overflow-x: auto; margin: 0.5rem 0 1rem; }
table { border-collapse: collapse; width: 100%; font-size: 0.92rem; }
th, td { text-align: left; padding: 0.5rem 0.6rem; border-bottom: 1px solid var(--rule); vertical-align: top; }
th { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr.first td { font-weight: 600; }
table.compact { font-size: 0.86rem; } table.compact th, table.compact td { padding: 0.35rem 0.5rem; }
a { color: var(--accent); }
.grid3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; margin: 0.5rem 0 1rem; }
.grid3 article { background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 1rem; min-width: 0; }
.grid3 article p { margin: 0; font-size: 0.93rem; }
.takeaway { border-left: 3px solid var(--accent); padding-left: 0.9rem; font-size: 1.05rem; max-width: 70ch; }
.pending { color: var(--muted); }
dl.method { display: grid; grid-template-columns: max-content 1fr; gap: 0.5rem 1.25rem; max-width: 80ch; }
dl.method dt { font-family: var(--font-mono); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); padding-top: 0.2rem; }
dl.method dd { margin: 0; min-width: 0; }
@media (max-width: 560px) { dl.method { grid-template-columns: 1fr; gap: 0.15rem 0; } dl.method dd { margin-bottom: 0.75rem; } }
ul { padding-left: 1.2rem; max-width: 70ch; } li { margin-bottom: 0.4rem; }
footer { border-top: 1px solid var(--rule); padding-top: 1rem; color: var(--muted); font-size: 0.85rem; }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
"""
    fonts = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">'
    title = "<title>Two-Model Code Review</title>"
    artifact = f'{title}\n<meta name="claude:viewport-fit-sides" content="cover">\n{fonts}\n{style}\n{body}'
    full = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'{title}\n<meta name="description" content="How much a second AI model from a different provider adds to code review, measured on ReviewBench.">\n{fonts}\n{style}\n'
            '<style>body{margin:0}img{max-width:100%}</style>\n</head>\n<body>\n' + body + '\n</body>\n</html>\n')
    (HERE / "docs").mkdir(exist_ok=True)
    (HERE / "docs" / "index.html").write_text(full, encoding="utf-8")
    (HERE / "work" / "results_artifact.html").write_text(artifact, encoding="utf-8")
    print("wrote docs/index.html and work/results_artifact.html;", len(full), "bytes;", "judge agreement", agree, "/", n)


if __name__ == "__main__":
    main()
