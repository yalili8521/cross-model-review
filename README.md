# cross-model-review

**In one sentence:** a second-opinion code review from another provider pays off only when the second model is the stronger reviewer. Claude reviewing after Codex more than doubled golden recall (18.7% → 41.8%); Codex reviewing after Claude added nothing measurable (56.4% → 57.9%), and letting it veto made things worse. In practice: if you run `codex review`, add Claude Code as a second pass and do not let Codex veto; if you already run Claude Code review, a Codex second pass is not worth the time. One pair of models (`gpt-6-astra` at reasoning effort high, `claude-fable-5-2`), on these dates, with these prompts: the direction is the result, not a ranking of two vendors.

Does a second AI model from a different provider catch bugs the first reviewer missed?
Measured on [ReviewBench](https://github.com/review-bench/ReviewBench), GitHub's open benchmark of
real pull requests with human-reviewed golden findings. 25 PRs, 13 languages, 342 golden issues.

Results page: https://yalili8521.github.io/cross-model-review/ (built from the same files by `work/build_results_page.py`).

Every number below comes from a judge output committed under [`runs/r2/scoring/`](runs/r2/scoring/).
The design was [pre-registered](PLAN.md) before any score was seen; every change since is a dated
amendment in the same file.

## Result

Two reviewers, Claude Code (`claude-fable-5-2`) and Codex CLI (`gpt-6-astra`, reasoning effort high),
each reviewed the 25 PRs alone and as the second opinion on the other's findings. ReviewBench's own
judge scored each arm. Grounded recall = share of the 342 golden issues a reviewer reported; grounded
precision = share of a reviewer's findings that matched a real golden issue rather than a golden false
positive. Judge: `claude-sonnet-5`, the ReviewBench leaderboard judge.

| Arm | Findings | Golden recall | Grounded precision | False positives | Median time / PR |
|---|---:|---:|---:|---:|---:|
| Codex alone | 105 | 18.7% | 94.7% | 7 | 87 s |
| Codex, then Claude adds | 253 | **41.8%** | 88.5% | 21 | +73 s |
| Codex, then Claude adds and vetoes | 253 | 42.7% | 88.0% | 22 | +73 s |
| Claude alone | 312 | 56.4% | 80.2% | 41 | 60 s |
| Claude, then Codex adds | 357 | 57.9% | 81.3% | 44 | +114 s |
| Claude, then Codex adds and vetoes | 322 | 52.3% | 83.1% | 32 | +114 s |

Golden recall counts golden issues covered (193 of 342 for Claude alone); "findings matched" counts findings
(150): one finding can cover several golden issues and several findings can hit the same one. Median time
for second-opinion arms is the extra time of the second pass.

Three things the table says:

1. **The weaker reviewer gains a lot from the stronger second opinion.** Claude added 148 findings to
   Codex's 105. The judge accepted 134 of them (69 matched golden issues, 65 were valid issues outside
   the golden set) and rejected 14. Recall went from 18.7% to 41.8%, 2.2x, for 6.2 points of precision.
   The pre-registered bar (+5 points recall) was passed by a wide margin.
2. **The stronger reviewer gains nothing measurable from the weaker one.** Codex added 45 findings to
   Claude's 312. The judge accepted 42 of them as real issues: 7 covered golden issues Claude had not
   already found, and the other 35 were valid issues outside the golden set, a verdict from the judge
   alone with no human label behind it. Golden recall moved 1.5 points, inside the judge-to-judge
   disagreement and well inside the run-to-run variance measured below.
3. **Giving the weaker reviewer a veto is a net loss.** Codex vetoed 35 of Claude's findings. Finding
   by finding, the judge had marked 27 of the 35 as real (15 covered golden issues, 12 were valid issues
   outside the golden set) and 8 as false positives; Hydrogen's verdicts on the same 35 are 24 real and
   11 false positives. Against the add-only arm the veto arm covers 19 fewer golden issues (the 15 vetoed
   plus judge re-verdicts on findings that stayed): recall fell 4.1 points for 2.9 points of precision.
   Claude vetoed none of Codex's findings, so the two
   "Codex, then Claude" arms are byte-identical inputs judged twice: their 0.9-point recall gap is
   pure judge noise, a second estimate of the floor.

So the value of a cross-model second pass depends on the direction, not on the number of models:
it pays when the second model is the stronger reviewer, and the second model should add, not overrule.

### Where the added recall comes from

Golden issues by category, share recalled (count of golden issues in parentheses):

| Category | Codex alone | Codex + Claude adds | Claude alone |
|---|---:|---:|---:|
| correctness (127) | 34% | 56% | 66% |
| reliability (56) | 18% | 41% | 48% |
| maintainability (43) | 0% | 16% | 44% |
| testing (35) | 6% | 43% | 51% |
| security (27) | 26% | 48% | 67% |
| documentation (21) | 0% | 19% | 24% |
| api-architecture (12) | 0% | 25% | 58% |
| performance (11) | 0% | 36% | 73% |
| accessibility (10) | 20% | 30% | 70% |

By severity, Codex alone recalled 46% of high, 34% of medium and 3% of low-severity golden issues;
with Claude's additions, 49% / 63% / 25%. Codex's built-in review is tuned for a short list of
high-confidence bugs. Most of what it misses is medium and low severity: test gaps, maintainability,
documentation, API design.

### Does the result depend on the judge?

ReviewBench's judge is an LLM and is not deterministic. A second judge from a different provider,
Gemini 4 Hydrogen (through Google's Antigravity CLI), scored the same findings for all six arms:

| Arm | Findings | Judges agree | Recall Sonnet / Hydrogen | Precision Sonnet / Hydrogen |
|---|---:|---:|---:|---:|
| Codex alone | 105 | 94 (89.5%) | 18.7% / 17.0% | 94.7% / 96.3% |
| Codex, then Claude adds | 253 | 234 (92.5%) | 41.8% / 40.6% | 88.5% / 87.5% |
| Codex, then Claude adds and vetoes | 253 | 232 (91.7%) | 42.7% / 40.6% | 88.0% / 86.9% |
| Claude alone | 312 | 290 (92.9%) | 56.4% / 54.7% | 80.2% / 83.4% |
| Claude, then Codex adds | 357 | 335 (93.8%) | 57.9% / 56.7% | 81.3% / 83.2% |
| Claude, then Codex adds and vetoes | 322 | 308 (95.7%) | 52.3% / 51.5% | 83.1% / 85.8% |

The two judges agreed on the status and golden match of 1,493 of 1,602 findings (93.2%). Hydrogen reads
every arm 1 to 2 points lower on recall than Sonnet; that gap is the noise floor used above. The three
findings hold under either judge:

| Comparison | Sonnet | Hydrogen |
|---|---:|---:|
| Claude after Codex, recall change | +23.1 pts | +23.7 pts |
| Codex after Claude, recall change | +1.5 pts | +2.0 pts |
| Codex vetoes Claude, recall change | −4.1 pts | −3.2 pts |
| The two byte-identical "Codex, then Claude" arms, recall gap | 0.9 pts | 0.0 pts |

Under both judges, Codex's additions move recall by less than the judge-to-judge gap on the same arm,
and the veto costs more than it saves.

### How much does a rerun move?

Added 2026-12-02 after a reviewer on r/ClaudeAI pointed out that one pass per arm cannot separate a
1.5-point move from the same arm landing somewhere else on a rerun. The Claude-alone arm was run a
second time on the same 25 PRs with the same CLI (2.1.332), the same pinned model (`claude-fable-5-2`,
preflight-verified), the same prompt and tools, and judged by both judges (`runs/r2-rerun/`):

| | First run | Rerun | Gap |
|---|---:|---:|---:|
| Findings | 312 | 284 | |
| Findings at the same file and line in both runs | 150 | 150 | 48% / 53% |
| Golden recall, Sonnet judge | 56.4% | 52.9% | −3.5 pts |
| Golden recall, Hydrogen judge | 54.7% | 51.2% | −3.5 pts |
| Grounded precision, Sonnet / Hydrogen | 80.2% / 83.4% | 77.9% / 82.4% | −2.3 / −1.0 pts |
| Golden issues covered by both runs / only the first / only the rerun (Sonnet) | 163 / 30 / 26 | | |

So the reviewer's own run-to-run variance (3.5 points of recall on this set, the same under either judge)
is larger than the judge-to-judge gap (1 to 2 points), and only about half of the findings land in the
same place twice.
What this does and does not change: the three comparisons above are paired, each second-opinion arm
starts from the same first-reviewer findings, so run-to-run variance does not enter them directly; but
it says what size of effect would survive a rerun. +23 points does. +1.5 is a fifth of the rerun gap.
The veto's −4.1 is about the same size as the rerun gap, so its generalization rests on the mechanism
(15 of the 35 vetoed findings covered golden issues, by the judge's own verdicts) rather than on the
point estimate. One rerun is one sample of the variance; `work/compare_rerun.py` prints the comparison.

### Are the "valid but unlabeled" findings real?

Finding 2 rests on 35 findings that the judge accepted but the golden set never labeled. A reviewer on
r/ClaudeAI asked whether those are real bugs or judge-friendly noise. On 2026-12-02 I drew 10 of the 32
such findings at random (`work/human_sample_10.md`, seed recorded) and judged 6 of them by hand, reading
the code at each location and asking one question: would I ask the author to change this before merging?
Result: 5 REAL, 1 ARGUABLE (true, but not worth blocking), 0 WRONG. The REAL ones include a numerical
test that passes an all-NaN result, a CI-mode command that exits 0 after every check fails, a workspace
switch that silently discards unsaved edits, and an S3 sync that can never pull another machine's
workspace. Six hand verdicts is a small sample from one person; the other 4 of the 10 were not
hand-checked and are left blank in the file.

### Does a confidence floor fix the veto?

Two reviewers suggested that the veto's loss could be recovered by letting the second model attach a
confidence to each veto and dropping a finding only above a floor. The second pass's output has no such
number, so on 2026-12-02 Codex re-reviewed the same 312 Claude findings with one change to the output
format (each reject carries a confidence from 0 to 1; the review instructions are byte-identical) and the
floor was swept against the Sonnet verdicts already on file (`runs/r2-veto-conf/`,
`work/veto_confidence_sweep.py`, no new judging):

| Floor | Findings dropped | Of which false positives | Of which real | Golden issues lost | Recall after |
|---|---:|---:|---:|---:|---:|
| none (add only) | 0 | 0 | 0 | 0 | 56.4% |
| 0.90 and below | 35 | 13 | 22 | 15 | 52.0% |
| 0.95 | 24 | 9 | 15 | 11 | 53.2% |

Codex vetoed 35 findings again (28 of them the same findings as in r2) and put every confidence between
0.91 and 0.99: median 0.96 when the veto was right, 0.965 when it was wrong. The self-reported confidence
does not separate good vetoes from bad ones, so no floor recovers the loss; the curve is flat until it
starts removing the right vetoes along with the wrong ones. This supports the add-only and
escalate-to-a-person patterns over any automatic veto. One run, 35 vetoes, a verbalized score rather
than a probability; Hydrogen's verdicts give the same shape.

## Method

- **Corpus.** The ReviewBench `test` set: 25 real PRs from 25 repositories (TypeScript, Python, Go,
  C#, Rust, Java, Kotlin, Ruby, PHP, Swift, Shell, JavaScript, Jupyter), 3 to 14,642 changed lines,
  each with a golden set of findings labeled true/false positive by senior engineers.
- **Arms.** `claude`: Claude Code `claude -p` with the review prompt in `cross_model_review.py`, read-only tools
  (Read, Grep, Glob, `git diff/log/show`). `codex`: Codex CLI `codex exec review --base <sha>`, its
  built-in review prompt, read-only sandbox. Second-opinion arms hand the first reviewer's findings
  (as JSON) to the other model with a prompt that asks for two lists, `additional` and `reject`;
  `-add` is the union, `-filter` is the union minus rejected findings. The two single arms are
  deliberately not prompt-matched: each tool runs the way its users run it. The comparison of
  interest is each single arm against its own second-opinion arm.
- **Models.** Codex: `gpt-6-astra`, reasoning effort high, Codex CLI 0.172.0, ChatGPT account.
  Claude: `claude-fable-5-2`, Claude Code 2.1.332, pinned via `CROSS_MODEL_REVIEW_CLAUDE_MODEL` and verified
  per call from the CLI's `modelUsage` envelope. Both recorded in `runs/r2/config.json`.
- **Judge.** ReviewBench's `npm run judge` with its matcher and classifier prompts unchanged, judge
  model `anthropic/claude-sonnet-5` once per arm. Second judge `gemini-4-hydrogen` through a local
  adapter (`ReviewBench/scripts/lib/agy-session.ts`, provider `agy`); the transport differences are
  listed in [PLAN.md](PLAN.md#amendment-2026-11-28). Per-finding judge decisions are in
  `runs/r2/scoring/*.details.json`.
- **One pass per arm, failed PRs reported.** No reruns to pick a better score (the 2026-12-02 rerun of
  the Claude-alone arm is reported separately above and does not replace the original). The 14.6k-line
  `simnaut/emdash` PR exhausted a ChatGPT Plus usage window three times under Codex; it completed on
  2026-11-28 after the account moved to ChatGPT Pro, and its Sonnet judgments were merged into the
  arm files with `ReviewBench/scripts/eval/merge-pr.ts` (24-PR originals kept in
  `runs/r2/scoring/pre-emdash-24pr/`).
- **Pre-registration.** [PLAN.md](PLAN.md), written 2026-11-24. The primary metric, the +5-point bar
  and the one-pass rule are unchanged. Amendments: the first run's Claude model had not been verified
  (it ran on the CLI default, `claude-opus-4-8`) and was discarded; the second judge was planned as
  three Gemini runs with majority vote and became one run plus judge-to-judge agreement after the
  quota cost of the first arm was measured; the interim 2026-11-28 report mislabeled augmented
  precision as grounded precision, corrected the same day.

## Cost

Review time per PR (median): Codex 87 s, Claude 60 s, Claude as second reviewer 73 s, Codex as second
reviewer 114 s. The whole Codex single arm took 48 minutes of CLI time; Claude's 34 minutes. Judging one
arm with Sonnet took 20 to 80 minutes; with Hydrogen on Antigravity, 20 to 33 minutes of wall clock but
most of a five-hour quota window per arm. The full six-arm Hydrogen pass ran from 2026-11-28 14:00 to
2026-11-29 05:20 PT across four quota windows and used about three quarters of one weekly Antigravity quota.

## Limits

- 25 PRs. Counts are reported next to percentages; nothing here is a significance claim. The full
  219-PR set is the natural follow-up.
- Claude's single-arm number partly reflects the review prompt in this repository, which was written
  from ReviewBench's judging-input rules and methodology and never tuned on scores. A different prompt
  would move it. Codex's number reflects its built-in `codex review` as shipped.
- Offline judging, not the leaderboard: reviewers had network access and the repositories were not
  frozen by the portal. Raw transcripts are kept locally for audit (`runs/r2/raw/`, not committed).
- The judge is an LLM; a second judge bounds but does not remove its noise.
- The reviewers are not deterministic either: one rerun of the Claude-alone arm moved recall 3.5 points.
  No arm was rerun more than once, so that is a single sample of the variance, not an estimate of it.

## Reproduce

Requirements: git, the `claude` and `codex` CLIs logged in, Node 20+ for the judge, Python 3.10+
(standard library only). `python cross_model_review.py preflight --run r3 --expect-claude <model>` records and
checks the models before a run.

```
python cross_model_review.py review --run r3 --arm codex                      # Codex CLI, built-in review
python cross_model_review.py review --run r3 --arm claude                     # Claude Code, review prompt
python cross_model_review.py second --run r3 --first codex --second claude    # Claude as second reviewer
python cross_model_review.py second --run r3 --first claude --second codex    # Codex as second reviewer
.\judge.ps1 -Run r3 -Arm codex                                      # ReviewBench judge, Sonnet 5
python compare.py --run r3 --arms codex codex+claude-add codex+claude-filter claude claude+codex-add claude+codex-filter
```

`drive.py` runs the Codex-dependent arms across usage-limit windows; `work/judge_all.py` runs the
judge over all arms.

The project was renamed from `twomodel` on 2026-11-30. `runs/r2/config.json` and the failure notes under
`runs/` keep the names they were recorded with (`twomodel.py`, `TWOMODEL_*` environment variables); the
variables are now `CROSS_MODEL_REVIEW_CLAUDE_MODEL`, `CROSS_MODEL_REVIEW_CODEX_MODEL`, `CROSS_MODEL_REVIEW_CODEX_EFFORT`
and `CROSS_MODEL_REVIEW_TIMEOUT`.

## Tests

```
python -m unittest discover -s tests -t .
```

Standard library only, no model or judge calls, about a second. 30 tests in three files:

- `tests/test_parsing.py`: turning raw reviewer output into findings (last JSON block that parses, path and line
  normalisation, the Codex review format), plus a hash check that the two prompts are still the ones r2 ran with.
- `tests/test_second_opinion.py`: how a second reviewer's reply becomes the `-add` and `-filter` arms.
- `tests/test_committed_results.py`: the committed artifacts agree with each other and with this README. Pooled counts
  equal the per-PR sums, both judges scored exactly the committed findings, each second-opinion arm starts with every
  first-reviewer finding, and every cell of the two result tables above is recomputed from `runs/r2/scoring/`.

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the tests on Linux and Windows with Python 3.10 and 3.13,
then rebuilds the results-page data from the judge outputs and fails if `docs/data` differs from what is committed.

## Layout

- `cross_model_review.py`: fetch, review arms, second-opinion arm, preflight
- `judge.ps1`, `compare.py`, `summarize.py`: judging and tables
- `runs/<run>/findings/<arm>/<pr_key>.json`: reviewer output in ReviewBench's judging input format
- `runs/<run>/scoring/`: judge output, committed with the README that cites it
- `runs/<run>/failed/<arm>/`: failure notes for PRs a reviewer could not complete
- `tests/`: unit tests and consistency checks over the committed results
- `PLAN.md`: pre-registered design and dated amendments

## License

MIT
