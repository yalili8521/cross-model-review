# Local changes to ReviewBench used by this experiment

cross-model-review judges with ReviewBench's own `npm run judge` (commit 86b8fd6, 2026-11-23). Two things
were added locally and are published here so the runs can be reproduced; they are not upstream.

- `agy-session.ts` → `scripts/lib/agy-session.ts`: a judge session backed by Google's Antigravity CLI
  (`agy`) instead of pi, selected with `--provider agy`. Used for the Gemini 4 Hydrogen judge. The
  file header documents what differs from the pi transport.
- `merge-pr.ts` → `scripts/eval/merge-pr.ts`: folds single-PR judge outputs into an existing arm
  output and recomputes everything eval.ts derives from the per-PR list. Used once, to add the
  `simnaut/emdash` PR to the five Sonnet-judged Codex arms after Codex completed it.
- `local-changes.patch`: the `--provider agy` branches in `scripts/eval/matcher.ts` and
  `scripts/classifier/classify.ts` (`git apply` on the ReviewBench checkout).

The judge prompts, matcher, classifier, scorer and golden set are untouched; the prompt hashes in
every `runs/r2/scoring/*.json` `eval_config` are ReviewBench's own.
