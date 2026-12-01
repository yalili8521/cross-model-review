/**
 * Merge single-PR judge outputs into an existing full-arm output.
 *
 * Local cross-model-review addition (2026-11-28). eval.ts deletes its checkpoint after a successful run, so a
 * PR judged later (emdash: Codex only finished it after the ChatGPT Pro upgrade) cannot be resumed into
 * the arm's file. This script takes the arm's output, adds or replaces the per-PR results from one or
 * more single-PR outputs produced by the same judge, and recomputes everything eval.ts derives from the
 * per-PR list: macro/micro aggregates (scorer.ts aggregate), pr_count, corpus_stats, eval_config's
 * golden_hash / evaluated_prs_hash, and the .details.json sidecar. candidate_usage is recomputed from
 * the candidate findings' usage blocks the same way eval.ts does.
 *
 *   npx tsx scripts/eval/merge-pr.ts --base <arm.json> --add <single.json> [--add ...] \
 *       --candidate <findings dir of the arm> [--golden golden/] [--manifest corpus/test/test.json] [--out <path>]
 */
import { createHash } from "crypto";
import { existsSync, readFileSync, writeFileSync } from "fs";
import { basename, dirname, join, resolve } from "path";

import { aggregate, type PRScoreResult } from "./scorer.js";
import { aggregateCandidateUsage } from "../lib/usage.js";
import { prKey } from "../lib/types.js";

function sha256(input: string): string {
  return createHash("sha256").update(input).digest("hex");
}

function parseArgs(argv: string[]) {
  const o = { base: "", adds: [] as string[], candidate: "", golden: "golden", manifest: "corpus/test/test.json", out: "" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--base") o.base = argv[++i];
    else if (a === "--add") o.adds.push(argv[++i]);
    else if (a === "--candidate") o.candidate = argv[++i];
    else if (a === "--golden") o.golden = argv[++i];
    else if (a === "--manifest") o.manifest = argv[++i];
    else if (a === "--out") o.out = argv[++i];
    else throw new Error(`unknown argument ${a}`);
  }
  if (!o.base || o.adds.length === 0 || !o.candidate) throw new Error("--base, --add and --candidate are required");
  if (!o.out) o.out = o.base;
  return o;
}

function sidecar(path: string, kind: string): string {
  return join(dirname(path), basename(path).replace(/\.json$/, `.${kind}.json`));
}

function main() {
  const o = parseArgs(process.argv.slice(2));
  const base = JSON.parse(readFileSync(o.base, "utf-8"));
  const baseDetails: any[] = existsSync(sidecar(o.base, "details")) ? JSON.parse(readFileSync(sidecar(o.base, "details"), "utf-8")) : [];

  const perPr = new Map<string, PRScoreResult>(base.per_pr.map((r: PRScoreResult) => [r.pr_key, r]));
  const details = new Map<string, any>(baseDetails.map((d) => [d.pr_key, d]));
  const judge = base.eval_config?.classifier_model;

  for (const addPath of o.adds) {
    const add = JSON.parse(readFileSync(addPath, "utf-8"));
    if (add.eval_config?.classifier_model !== judge) {
      throw new Error(`${addPath}: judge ${add.eval_config?.classifier_model} differs from base ${judge}`);
    }
    for (const h of ["classifier_prompt_hash", "matcher_prompt_hash"]) {
      if (add.eval_config?.[h] !== base.eval_config?.[h]) throw new Error(`${addPath}: ${h} differs from base`);
    }
    for (const r of add.per_pr as PRScoreResult[]) {
      if (perPr.has(r.pr_key)) console.warn(`replacing existing result for ${r.pr_key}`);
      perPr.set(r.pr_key, r);
    }
    const addDetails: any[] = existsSync(sidecar(addPath, "details")) ? JSON.parse(readFileSync(sidecar(addPath, "details"), "utf-8")) : [];
    for (const d of addDetails) details.set(d.pr_key, d);
  }

  const keys = [...perPr.keys()].sort();
  const results = keys.map((k) => perPr.get(k)!);
  const agg = aggregate(results);

  // corpus stats, as eval.ts computeCorpusStats
  const manifest: any[] = JSON.parse(readFileSync(resolve(o.manifest), "utf-8"));
  const byKey = new Map<string, any>();
  for (const e of manifest) byKey.set(prKey(e), e);
  const languages: Record<string, number> = {};
  const repos = new Set<string>();
  let totalLines = 0, totalFiles = 0;
  const sizes: number[] = [];
  for (const k of keys) {
    const e = byKey.get(k);
    if (!e) throw new Error(`manifest has no entry for ${k}`);
    repos.add(e.nwo);
    if (e.language) languages[e.language] = (languages[e.language] ?? 0) + 1;
    if (e.lines_added !== undefined) totalLines += (e.lines_added ?? 0) + (e.lines_removed ?? 0);
    if (e.files_changed !== undefined) totalFiles += e.files_changed ?? 0;
    if (e.repo_size_kb !== undefined) sizes.push(e.repo_size_kb);
  }
  sizes.sort((a, b) => a - b);
  const corpus_stats = {
    pr_count: keys.length,
    languages,
    total_lines_changed: totalLines,
    avg_lines_changed: keys.length ? Math.round(totalLines / keys.length) : 0,
    total_files_changed: totalFiles,
    avg_files_changed: keys.length ? Math.round(totalFiles / keys.length) : 0,
    repo_size_kb_p50: sizes.length ? sizes[Math.floor(sizes.length / 2)] : null,
    repos: repos.size,
  };

  // eval_config hashes that depend on the PR set, as eval.ts computeEvalConfig
  const goldenTexts: string[] = [];
  for (const k of keys) {
    const p = join(resolve(o.golden), `${k}.json`);
    if (existsSync(p)) goldenTexts.push(readFileSync(p, "utf-8"));
  }
  const eval_config = {
    ...base.eval_config,
    golden_hash: sha256(goldenTexts.join("\n")),
    evaluated_prs_hash: sha256(keys.join("\n")),
  };

  // candidate usage, as eval.ts: from the arm's findings files
  const usages = keys.map((k) => {
    const p = join(resolve(o.candidate), `${k}.json`);
    try { return JSON.parse(readFileSync(p, "utf-8")).usage; } catch { return undefined; }
  });
  const candidate_usage = aggregateCandidateUsage(usages);

  const out = { macro: agg.macro, micro: agg.micro, pr_count: keys.length, per_pr: results, candidate_usage, corpus_stats, eval_config };
  writeFileSync(o.out, JSON.stringify(out, null, 2));
  writeFileSync(sidecar(o.out, "details"), JSON.stringify(keys.map((k) => details.get(k)).filter(Boolean), null, 2));
  const ov = agg.micro.overall as any;
  console.log(`${o.out}: ${keys.length} PRs; micro grounded recall ${(100 * ov.grounded_recall).toFixed(1)}% precision ${(100 * ov.grounded_precision).toFixed(1)}%`);
}

main();
