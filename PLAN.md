# Experiment plan (pre-registered 2026-11-24, before any score was seen)

## Question

When one AI coding agent reviews a pull request, how much does handing the result to a
second model from a different provider change what gets caught, and at what cost in
false positives?

Everyone ships the tool (OpenAI's Codex plugin for Claude Code, zen-mcp-server,
codex-mcp-server). Nobody publishes the number.

## Corpus and judge

- ReviewBench test set: 25 real pull requests, 13 languages, with a human-reviewed
  golden set of findings per PR (github.com/review-bench/ReviewBench).
- Judge: ReviewBench's own judging CLI (`npm run judge`), model `claude-sonnet-5`,
  the same model the leaderboard uses. Metrics as defined by ReviewBench: grounded
  precision and recall (against the golden set) and augmented precision and recall
  (also crediting unmatched findings the judge classifies as valid).
- Nothing in this repository changes the judge or the golden set.

## Arms

| Arm | What runs | Represents |
|---|---|---|
| claude | Claude Code `claude -p` with the review prompt in `cross_model_review.py`, read-only tools | "I asked Claude Code to review my PR" |
| codex | Codex CLI `codex exec review --base <sha>`, its built-in review prompt, read-only sandbox | "I ran codex review" |
| claude+codex-add | claude findings handed to Codex; union of claude findings and Codex's additions | second opinion used only to find more |
| claude+codex-filter | same, minus the claude findings Codex rejected | second opinion used to find more and to veto |
| codex+claude-add / -filter | the mirror image, Claude as the second reviewer | tests whether the effect is symmetric |

The two single arms are not prompt-matched on purpose: each tool runs the way its users
run it. The comparison of interest is each single arm against its own second-opinion arm,
not claude against codex.

## Pre-registered reading of the results

- Primary metric: grounded recall. Secondary: grounded precision, augmented recall and
  precision, review time.
- "A second model helps" means: the -add arm's grounded recall exceeds the single arm's
  by at least 5 percentage points on the 25 PRs, and the -filter arm's grounded precision
  is not lower than the single arm's.
- With 25 PRs the result is directional. The report will state counts (findings matched,
  findings added, findings rejected) alongside percentages and will not claim significance.
- Every number in the README comes from a `runs/<run>/scoring/*.json` file committed with it.

## What is fixed before the run

- Codex: default model of the ChatGPT account at the time of the run, reasoning effort
  high. Claude Code: default model of the account at the time of the run. Both recorded
  in `runs/<run>/config.json`.
- One pass per arm. No reruns to pick the better score. A failed PR (CLI error, no
  parseable output) is recorded as failed and reported, not dropped silently.
- Prompts in `cross_model_review.py` are frozen when the first full run starts. Changing them
  starts a new run directory.

## Known limits

- 25 PRs. The full set (219) is a follow-up if the direction is clear.
- Offline judging, not the leaderboard: the portal's network isolation and frozen
  repositories are not reproduced. The reviewers here have network access and could,
  in principle, look up the public PR. The prompts do not ask them to and the raw
  transcripts are kept for audit.
- The judge is an LLM. Its decisions are recorded per finding in `results.details.json`.
- The judge is not deterministic. On PR 0 the same Claude finding (the ReDoS claim is not
  actually mitigated) was matched to a golden true positive in one judge run and to a golden
  false positive in another. Per-finding decisions are kept in `results.details.json`; if the
  arm-to-arm differences are within this noise, the report says so.

## Amendment 2026-11-25 (written before r2 starts; r1 is kept as recorded)

What r1 got wrong and what changes:

- **Claude arm model was assumed, not verified.** r1 ran on `claude-opus-4-8[1m]`, the default of
  Claude Code 2.1.207 at the time; nobody checked it before the run. The CLI is now 2.1.332, whose
  default is `claude-fable-5-2`. r2 pins the Claude arm model explicitly via `CROSS_MODEL_REVIEW_CLAUDE_MODEL`
  and `python cross_model_review.py preflight --run r2 --expect-claude <id>` must pass before the first
  review. The resolved models of all three roles are written to `runs/r2/preflight.json`.
  r1's Codex single-arm findings (model `gpt-6-astra`, unchanged) are reused in r2 unchanged;
  every arm that involves Claude is rerun.
- **Judge.** ReviewBench's leaderboard judge is `claude-sonnet-5` (its README, line "ReviewBench
  currently uses Claude Sonnet 5 to judge official leaderboard results"). Two problems measured in
  r1: it is non-deterministic (same input judged twice: 0.7pp recall, 2pp precision apart; one
  finding judged TP once and FP twice), and it shares a model family with one reviewer arm.
  r2 therefore uses a **third-family primary judge, `google/gemini-3.1-pro-preview`** (exact id
  confirmed at run time via `npx pi --list-models` with `GEMINI_API_KEY` set), **run three times
  per arm with majority vote**; the three-way disagreement rate is reported as the measured noise
  floor. `anthropic/claude-sonnet-5` is run once per arm as the **control** for leaderboard
  comparability, and judge-to-judge agreement is reported. Arm-to-arm differences smaller than the
  measured noise floor are reported as "within noise", not as findings.
- Primary metric, pass bar (+5pp grounded recall for the -add arm, no precision loss for -filter),
  one pass per arm, and "failed PRs reported, not dropped" are unchanged.

## Amendment 2026-11-28 (written after r2 judging started; the 11-25 plan is kept as recorded)

What changed and why, in the order it happened:

- **Primary judge model.** The 11-25 amendment named `google/gemini-3.1-pro-preview`. When judging began,
  Gemini 4 Hydrogen was available and is used instead: same family, newer model.
- **How Gemini is reached.** Two routes failed on 11-28: the Google API free tier allows 20 requests per
  model per day (HTTP 429 `RESOURCE_EXHAUSTED`, quota `GenerateRequestsPerDayPerProjectPerModel-FreeTier`),
  and GitHub Copilot's Gemini 4 Hydrogen returned `finish_reason: error` on 36 of 52 classifier sessions
  while being metered by tokens. An interim decision to judge with Claude Opus 5.5 instead (13:00) was
  withdrawn at 14:20 ("删除opus"): the pi harness can no longer draw on a Claude subscription (Anthropic
  bills third-party harnesses to extra usage since 2026-04-04), and a same-family judge was never the
  design. **Final: `agy/gemini-4-hydrogen`, three runs per arm, majority vote per finding, three-way
  disagreement rate = measured noise floor; `anthropic/claude-sonnet-5` once per arm as the
  leaderboard-comparable control (run 11-28 00:04-05:43 through pi), with judge-to-judge agreement
  reported.** `agy` is Google's Antigravity CLI on the Google account's own quota.
- **Judge transport differs from upstream ReviewBench and must be disclosed.** ReviewBench calls the
  judge through the pi SDK; this run calls Gemini through `scripts/lib/agy-session.ts` (local addition,
  provider `agy`). Known differences: (1) the judge's system prompt is delivered as an Antigravity custom
  agent file rather than a pi system prompt, and Antigravity adds roughly 4k tokens of its own harness
  text per call; (2) the classifier's pi tools read/grep/find/ls become Antigravity's `read_file` plus
  `run_command` restricted to read-only PowerShell cmdlets (Get-ChildItem, Select-String, Get-Content,
  findstr, git); (3) thinking levels low/medium map to the `-low`/`-medium` model slugs; (4) the judge
  runs from a neutral directory and is told the checkout's absolute path, because Antigravity auto-loads
  AGENTS.md/GEMINI.md from its working directory (6 of 23 judged repositories carry one; a planted
  AGENTS.md was shown to steer the model). One-PR check (TechDebtMCP, 12 findings, 4 through the
  tool-using classifier): verdicts identical to the Sonnet-via-pi run on all 12.
- **One Hydrogen pass, not three (iii, 11-28 15:00).** The first Hydrogen arm (claude, 25 PRs, 312 findings)
  consumed 86% of a five-hour Antigravity window and 21% of the weekly quota; three passes over six arms
  would have taken about four weeks. The noise floor is instead the disagreement between the two judges on
  the same arm: on the claude arm Sonnet 5 (pi) and Gemini 4 Hydrogen (Antigravity) gave identical
  status-and-match verdicts on 290 of 312 findings (92.9%), grounded recall 56.4% vs 54.7%. Arm-to-arm
  differences smaller than the judge-to-judge gap on that comparison are reported as "within noise".
  Majority voting is dropped; each arm gets one Hydrogen judging and one Sonnet judging, both reported.
- **Hydrogen pass complete (2026-11-29 05:20 PT).** All six arms scored 25/25 by Hydrogen. Two arms
  (codex+claude-add, claude+codex-filter) hit a five-hour quota wall mid-arm on the first attempt, were
  discarded (`kept=False`) and re-run from the ReviewBench checkpoint in the next window; the kept files
  are single complete judgings. Agreement with Sonnet, all arms: 1,493 of 1,602 findings (93.2%); per arm
  89.5% to 95.7%. Hydrogen recall is 1.2 to 2.1 points below Sonnet on every arm. All three pre-registered
  comparisons have the same sign under both judges (Claude after Codex +23.1 / +23.7; Codex after Claude
  +1.5 / +2.0; Codex veto −4.1 / −3.2). The byte-identical Codex-then-Claude arms differ by 0.9 under
  Sonnet and 0.0 under Hydrogen.
- **Correction to the 11-28 06:10 interim report:** its "precision" column was ReviewBench's augmented
  precision ((matched_tp + novel_tp) / findings), not grounded precision (matched_tp / matched). Grounded
  precision, 24 PRs, Sonnet judge: codex 94.6%, codex+claude-add 88.4%, codex+claude-filter 87.9%,
  claude 80.4%, claude+codex-add 81.6%, claude+codex-filter 83.5%. `compare.py` now prints both.
- **Rerun of the Claude-alone arm (2026-12-02), post hoc.** Prompted by r/ClaudeAI reviewer ianreboot
  (one pass per arm cannot separate a 1.5-point move from rerun variance). Same CLI 2.1.332, same pinned
  model claude-fable-5-2 (preflight in `runs/r2-rerun/preflight.json`), same prompt, same tools, same 25
  PRs; judged once by Sonnet 5 (one PR's matcher returned invalid JSON on the first attempt and was
  re-judged from the checkpoint) and once by Gemini 4 Hydrogen through Antigravity. Result: 284 findings
  vs 312; 150 at the same file and line; golden recall 52.9% vs 56.4% under Sonnet (−3.5 pts) and 51.2%
  vs 54.7% under Hydrogen (−3.5 pts); grounded precision 77.9% vs 80.2% (Sonnet), 82.4% vs 83.4% (Hydrogen); golden issues covered by both
  runs 163, only the first 30, only the rerun 26; per PR the covered count moved by −4 to +2 (10 PRs
  down, 5 up, 10 unchanged). The original r2 arm files are unchanged; the rerun is reported as a
  separate variance sample, not averaged in. Not pre-registered.
- **Confidence-floor sweep for the veto (2026-12-02), post hoc.** Prompted by r/ClaudeAI reviewers
  danlee824 and shetritr. `CROSS_MODEL_REVIEW_VETO_CONFIDENCE=1` changes one line of SECOND_PROMPT (the
  reject output format: objects with index and confidence instead of bare indexes); everything else is
  byte-identical. Codex re-ran the second pass over the r2 Claude findings (copied unchanged) into
  `runs/r2-veto-conf/`; the floor was evaluated against the r2 Sonnet verdicts on those findings, no new
  judging. Result: 35 vetoes (28 shared with r2), 13 false positives and 22 real (12 covering golden
  issues, 10 valid outside the golden set); confidences 0.91 to 0.99, median 0.96 for right vetoes and
  0.965 for wrong ones; recall 52.0% at any floor up to 0.90, 53.2% at 0.95, 56.4% with no veto. The
  confidence carries no information about veto correctness on this set. Not pre-registered; one run.
- Unchanged: primary metric (grounded recall), the +5pp bar for -add arms and no-precision-loss bar for
  -filter arms, one pass per arm, failed PRs reported not dropped (emdash: 24-PR intersection, see
  `runs/r2/compare-sonnet.md`).
