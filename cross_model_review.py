"""cross-model-review: does a second model from a different family catch bugs the first missed?

Runs reviewers on ReviewBench pull requests and writes findings in ReviewBench's
judging input format. Standard library only. Needs git plus the reviewer CLIs.

Arms (one findings dir each under runs/<run>/findings/):
  claude   Claude Code (`claude -p`) reviewing base...head with a review prompt
  codex    Codex CLI (`codex exec review --base`) with its built-in review prompt
  second   first reviewer's findings handed to the other model, which adds what
           was missed and flags what it thinks is wrong. Written out twice:
             <first>+<second>-add     first findings plus additions (union)
             <first>+<second>-filter  union minus the findings the second model rejected

Usage:
  python cross_model_review.py fetch  --pr 0 [--pr 1 ...]            checkout PRs into work/
  python cross_model_review.py review --run r1 --arm codex --pr 0
  python cross_model_review.py review --run r1 --arm claude --pr 0
  python cross_model_review.py second --run r1 --first claude --second codex --pr 0
Judge with ReviewBench (from the ReviewBench checkout):
  npm run judge -- --candidate <cross-model-review>/runs/r1/findings/codex --provider anthropic
      --model claude-sonnet-5 --output <cross-model-review>/runs/r1/scoring/codex.json
"""
import argparse
import pathlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RB = Path(os.environ.get("REVIEWBENCH_DIR", HERE.parent / "ReviewBench"))
WORK = HERE / "work"
MIRROR_ORG = "review-bench"
CODEX_MODEL = os.environ.get("CROSS_MODEL_REVIEW_CODEX_MODEL", "")       # empty = codex default
CODEX_EFFORT = os.environ.get("CROSS_MODEL_REVIEW_CODEX_EFFORT", "high")
CLAUDE_MODEL = os.environ.get("CROSS_MODEL_REVIEW_CLAUDE_MODEL", "")     # empty = claude default
TIMEOUT = int(os.environ.get("CROSS_MODEL_REVIEW_TIMEOUT", "1800"))
# 2026-12-02 (post hoc, r2-veto-conf): when set, the second reviewer attaches a confidence to each reject.
# Only the OUTPUT FORMAT line of SECOND_PROMPT changes; the review instructions stay byte-identical.
VETO_CONFIDENCE = os.environ.get("CROSS_MODEL_REVIEW_VETO_CONFIDENCE", "") == "1"
SHELL = os.name == "nt"   # codex / claude are .cmd shims on Windows

REVIEW_PROMPT = """You are reviewing pull request #{pr_number} of {nwo}: "{title}".
The repository is checked out at the head commit {head}. The change is `git diff {base}...{head}`
(also saved at {diff_path}). Read the diff first, then open any file you need for context.
Do not modify files.

Report every concrete problem a careful senior reviewer would raise: correctness bugs, edge cases,
security, reliability, performance, missing tests, misleading docs or API design issues
introduced or exposed by this change. Skip style nits. One entry per logical issue.

Your final answer must be only the findings, as structured output: an object with one key "findings",
an array of objects with exactly these keys:
  file        repository-relative path, forward slashes, no leading ./
  start_line  integer line number in the file at the head commit
  end_line    integer, same as start_line for a single line
  message     what is wrong and why it matters (specific; the judge matches on this text)
Use an empty array if you found nothing. No prose review outside the structured output."""

SECOND_PROMPT = """You are the SECOND reviewer of pull request #{pr_number} of {nwo}: "{title}".
The repository is checked out at the head commit {head}. The change is `git diff {base}...{head}`
(also saved at {diff_path}). Do not modify files.

A first reviewer (a different AI model) already produced these findings (JSON, with an index):
{first_json}

Your job, after reading the diff and whatever files you need:
1. Find concrete problems the first reviewer MISSED (correctness, edge cases, security, reliability,
   performance, missing tests, misleading docs, API design). Skip style nits. Do not restate theirs.
2. Mark any first-reviewer finding you are confident is WRONG (not a real issue, or misreads the code).

Your final answer must be only this, as structured output (or a single fenced ```json block if structured
output is unavailable): an object with exactly two keys:
  "additional": array of objects with keys file, start_line, end_line, message (same rules as the
                first reviewer: repository-relative path, integer lines at head, specific message)
  "reject":     array of integer indexes of first-reviewer findings you judge wrong
No prose outside it."""

REJECT_LINE_CONFIDENCE = (
    '  "reject":     array of objects {"index": integer index of a first-reviewer finding you judge wrong,\n'
    '                "confidence": number from 0 to 1, how sure you are that it is wrong}')
if VETO_CONFIDENCE:
    SECOND_PROMPT = SECOND_PROMPT.replace(
        '  "reject":     array of integer indexes of first-reviewer findings you judge wrong', REJECT_LINE_CONFIDENCE)


def log(msg):
    print(f"[cross-model-review] {msg}", file=sys.stderr, flush=True)


def sh(cmd, cwd=None, timeout=600):
    return subprocess.run(cmd, cwd=cwd, text=True, encoding="utf-8", errors="replace",
                          capture_output=True, timeout=timeout)


def manifest(set_name):
    path = RB / ("corpus/test/test.json" if set_name == "test" else "corpus/manifest.json")
    return json.loads(path.read_text(encoding="utf-8"))


def pr_key(e):
    return f"{e['nwo'].replace('/', '_')}_{e['pr_number']}-{e['head'][:8]}"


def repo_dir(e):
    return WORK / "repos" / e["nwo"].replace("/", "_")


def has_commits(repo, *shas):
    return all(sh(["git", "cat-file", "-e", s + "^{commit}"], cwd=repo).returncode == 0 for s in shas)


def fetch(e):
    """Checkout head with base reachable, from the review-bench mirror (upstream as fallback)."""
    repo = repo_dir(e)
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        sh(["git", "init", "-q", str(repo)])
    mirror = f"https://github.com/{MIRROR_ORG}/{e['nwo'].replace('/', '_')}.git"
    for name, url in (("origin", mirror), ("upstream", f"https://github.com/{e['nwo']}.git")):
        sh(["git", "remote", "remove", name], cwd=repo)
        sh(["git", "remote", "add", name, url], cwd=repo)
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    if not has_commits(repo, e["base"], e["head"]):
        subprocess.run(["git", "fetch", "-q", "--filter=blob:none", "origin", e["base"], e["head"]],
                       cwd=repo, env=env, capture_output=True)
    if not has_commits(repo, e["base"], e["head"]):
        log(f"mirror lacks commits for {e['nwo']}, trying upstream")
        subprocess.run(["git", "fetch", "-q", "--filter=blob:none", "upstream", e["base"],
                        f"pull/{e['pr_number']}/head"], cwd=repo, env=env, capture_output=True)
    if not has_commits(repo, e["base"], e["head"]):
        raise SystemExit(f"could not fetch base/head for {e['nwo']}#{e['pr_number']}")
    subprocess.run(["git", "checkout", "-q", "--force", "--detach", e["head"]], cwd=repo, env=env, check=True)
    sh(["git", "clean", "-qfdx"], cwd=repo)
    pr_dir = WORK / "pr" / pr_key(e)
    pr_dir.mkdir(parents=True, exist_ok=True)
    diff = sh(["git", "diff", f"{e['base']}...{e['head']}"], cwd=repo).stdout
    (pr_dir / "diff.patch").write_text(diff, encoding="utf-8")
    meta = {k: e[k] for k in ("repo", "pr_number", "base", "head", "nwo", "title", "body")}
    (pr_dir / "pr.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log(f"fetched {pr_key(e)}: {len(diff.splitlines())} diff lines")
    return repo, pr_dir


def last_json_block(text):
    blocks = re.findall(r"```(?:json)?\s*\n(.*?)```", text, flags=re.S)
    for b in reversed(blocks):
        try:
            return json.loads(b)
        except json.JSONDecodeError:
            continue
    candidates = [text.strip()] + re.findall(r"(\[.*\]|\{.*\})", text, flags=re.S)[::-1]
    for cand in candidates:
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            continue
    return None


def clean_findings(items, producer, repo):
    out = []
    prefix = str(repo).replace("\\", "/").rstrip("/") + "/"
    for it in items or []:
        if not isinstance(it, dict):
            continue
        f = str(it.get("file", "")).replace("\\", "/")
        if f.startswith(prefix):
            f = f[len(prefix):]
        f = re.sub(r"^\./", "", f).lstrip("/")
        try:
            s = int(it.get("start_line"))
            t = int(it.get("end_line", s))
        except (TypeError, ValueError):
            continue
        msg = str(it.get("message", "")).strip()
        if not f or not msg or s < 1:
            continue
        out.append({"producer": producer, "file": f, "start_line": s, "end_line": max(s, t), "message": msg})
    return out


def parse_codex_review(raw, producer, repo):
    """Port of ReviewBench examples/codex-cli/parse.mjs: '- [P1] Title - path:12-20' + body lines."""
    findings = []
    cur = None

    def flush():
        nonlocal cur
        if cur:
            body = " ".join(cur["body"]).strip()
            findings.append({"file": cur["file"], "start_line": cur["start"],
                             "end_line": max(cur["start"], cur["end"]),
                             "message": f"{cur['title']}: {body}" if body else cur["title"]})
            cur = None

    for line in raw.splitlines():
        m = re.match(r"^\s*- \[[^\]]+\]\s+(.+?)\s+[—-]\s+(.+?):(\d+)(?:-(\d+))?\s*$", line)
        if m:
            flush()
            cur = {"title": m.group(1).strip(), "file": m.group(2).strip(), "start": int(m.group(3)),
                   "end": int(m.group(4) or m.group(3)), "body": []}
        elif cur and line.strip():
            cur["body"].append(line.strip())
    flush()
    return clean_findings(findings, producer, repo)


def write_findings(run, arm, e, findings, ms, raw, extra=None, err=None):
    out = HERE / "runs" / run / "findings" / arm
    out.mkdir(parents=True, exist_ok=True)
    doc = {"pr": {"repo": e["repo"], "pr_number": e["pr_number"], "base": e["base"], "head": e["head"]},
           "agent": arm, "findings": findings, "usage": {"time_in_ms": ms}}
    if err and "--- claude envelope ---" in err:
        # copy the model(s) the Claude CLI actually used into the findings file (audit trail; r1 lesson)
        try:
            env_meta = json.loads(err.split("--- claude envelope ---", 1)[1])
            doc["usage"]["models_used"] = env_meta.get("models_used")
        except (ValueError, IndexError):
            pass
    (out / f"{pr_key(e)}.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    stale = HERE / "runs" / run / "failed" / arm / f"{pr_key(e)}.txt"
    if stale.exists():
        stale.unlink()          # a retry succeeded; drop the old failure note
    rawdir = HERE / "runs" / run / "raw" / arm
    rawdir.mkdir(parents=True, exist_ok=True)
    (rawdir / f"{pr_key(e)}.txt").write_text(raw, encoding="utf-8")
    if extra is not None:
        (rawdir / f"{pr_key(e)}.extra.json").write_text(json.dumps(extra, indent=2), encoding="utf-8")
    if err:
        # CLI stderr: for claude this carries the envelope (turns, stop reason, permission denials)
        (rawdir / f"{pr_key(e)}.stderr.txt").write_text(err, encoding="utf-8")
    log(f"{arm} {pr_key(e)}: {len(findings)} finding(s) in {ms / 1000:.0f}s")


def record_failure(run, arm, e, rc, raw, err):
    """A PR the reviewer could not finish: no findings file (the judge drops it), a note instead."""
    fdir = HERE / "runs" / run / "failed" / arm
    fdir.mkdir(parents=True, exist_ok=True)
    body = "\n".join([f"exit {rc}", "", "--- stdout/last message ---", raw, "", "--- stderr ---", err])
    (fdir / f"{pr_key(e)}.txt").write_text(body, encoding="utf-8")
    log(f"{arm} {pr_key(e)}: FAILED (exit {rc}), recorded under runs/{run}/failed/{arm}/")


def run_codex(prompt, repo, review_base=None, title=""):
    fd, outfile = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    cmd = ["codex", "exec", "--cd", str(repo), "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
           "--ignore-rules", "--output-last-message", outfile,
           "-c", f'model_reasoning_effort="{CODEX_EFFORT}"']
    if CODEX_MODEL:
        cmd += ["-m", CODEX_MODEL]
    if review_base:
        cmd += ["review", "--base", review_base, "--title", title]
        stdin = None
    else:
        cmd += ["-"]
        stdin = prompt
    t0 = time.time()
    r = subprocess.run(cmd, cwd=repo, text=True, encoding="utf-8", errors="replace", input=stdin,
                       capture_output=True, timeout=TIMEOUT, shell=SHELL)
    ms = int((time.time() - t0) * 1000)
    try:
        raw = Path(outfile).read_text(encoding="utf-8", errors="replace")
    finally:
        try:
            os.unlink(outfile)
        except OSError:
            pass
    if not raw.strip():
        raw = r.stdout
    if r.returncode != 0:
        log(f"codex exit {r.returncode}: {r.stderr[-800:]}")
    return raw, ms, r.returncode, r.stderr


FINDING_SCHEMA = {"type": "object",
                  "properties": {"file": {"type": "string"}, "start_line": {"type": "integer"},
                                 "end_line": {"type": "integer"}, "message": {"type": "string"}},
                  "required": ["file", "start_line", "end_line", "message"]}
REVIEW_SCHEMA = {"type": "object", "properties": {"findings": {"type": "array", "items": FINDING_SCHEMA}},
                 "required": ["findings"]}
SECOND_SCHEMA = {"type": "object",
                 "properties": {"additional": {"type": "array", "items": FINDING_SCHEMA},
                                "reject": {"type": "array", "items": {"type": "integer"}}},
                 "required": ["additional", "reject"]}
if VETO_CONFIDENCE:
    SECOND_SCHEMA["properties"]["reject"]["items"] = {
        "type": "object", "properties": {"index": {"type": "integer"}, "confidence": {"type": "number"}},
        "required": ["index", "confidence"]}


def run_claude(prompt, repo, schema):
    # claude is a native executable here; call it directly so cmd.exe never sees the
    # JSON schema or the multi-line prompt (cmd.exe quoting mangles both).
    exe = shutil.which("claude") or "claude"
    cmd = [exe, "-p", prompt, "--output-format", "json", "--permission-mode", "dontAsk",
           "--no-session-persistence", "--json-schema", json.dumps(schema),
           "--allowedTools", "Read", "Grep", "Glob", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
           "--disallowedTools", "Edit", "Write", "MultiEdit", "NotebookEdit", "WebFetch", "WebSearch", "Task"]
    if CLAUDE_MODEL:
        cmd += ["--model", CLAUDE_MODEL]
    t0 = time.time()
    r = subprocess.run(cmd, cwd=repo, text=True, encoding="utf-8", errors="replace",
                       capture_output=True, timeout=TIMEOUT)
    ms = int((time.time() - t0) * 1000)
    raw = r.stdout
    try:
        envelope = json.loads(raw)
        if envelope.get("is_error"):
            log(f"claude error: {envelope.get('result')}")
        structured = envelope.get("structured_output")
        # structured output wins; otherwise fall back to the prose result and its last JSON block
        raw = json.dumps(structured) if structured is not None else (envelope.get("result", "") or "")
        meta = {k: envelope.get(k) for k in ("subtype", "is_error", "stop_reason", "terminal_reason",
                                             "num_turns", "permission_denials", "duration_ms")}
        meta["has_structured_output"] = structured is not None
        meta["models_used"] = sorted(envelope.get("modelUsage", {}) or {})  # which model the CLI's default resolved to
        r.stderr = (r.stderr or "") + "\n--- claude envelope ---\n" + json.dumps(meta, indent=1)
        log(f"claude envelope: turns={meta['num_turns']} stop={meta['stop_reason']} "
            f"terminal={meta['terminal_reason']} structured={meta['has_structured_output']} "
            f"denials={len(meta['permission_denials'] or [])}")
    except json.JSONDecodeError:
        pass
    rc = r.returncode
    try:
        if json.loads(r.stdout).get("is_error"):
            rc = rc or 1
    except (json.JSONDecodeError, AttributeError):
        pass
    if rc != 0:
        log(f"claude exit {rc}: {r.stderr[-800:]}")
    return raw, ms, rc, r.stderr


def fmt(template, e, pr_dir):
    return (template.replace("{pr_number}", str(e["pr_number"])).replace("{nwo}", e["nwo"])
            .replace("{title}", e["title"].replace('"', "'")).replace("{head}", e["head"])
            .replace("{base}", e["base"]).replace("{diff_path}", str(pr_dir / "diff.patch")))


def cmd_review(args, entries):
    for e in entries:
        repo, pr_dir = fetch(e)
        if args.arm == "codex":
            raw, ms, rc, err = run_codex(None, repo, review_base=e["base"], title=e["title"])
            findings = parse_codex_review(raw, "codex", repo)
        else:
            raw, ms, rc, err = run_claude(fmt(REVIEW_PROMPT, e, pr_dir), repo, REVIEW_SCHEMA)
            parsed = last_json_block(raw)
            if isinstance(parsed, dict) and "findings" in parsed:
                parsed = parsed["findings"]
            findings = clean_findings(parsed, "claude", repo)
            if rc == 0 and parsed is None:
                rc = 3  # finished but no JSON block to score
        if rc != 0:
            record_failure(args.run, args.arm, e, rc, raw, err)
            continue
        write_findings(args.run, args.arm, e, findings, ms, raw, err=err)


def merge_second(first, parsed, producer, repo):
    """Combine the first reviewer's findings with the second reviewer's reply.

    Returns (union, filtered, reject, additional): union is every first finding plus the additions (the -add arm),
    filtered drops the first findings the second reviewer rejected (the -filter arm).
    """
    if isinstance(parsed, list):            # bare array: treat as additions
        parsed = {"additional": parsed, "reject": []}
    additional = clean_findings(parsed.get("additional"), producer, repo)
    reject, confidence = set(), {}
    for item in parsed.get("reject", []) or []:
        if isinstance(item, dict):           # {index, confidence} form (VETO_CONFIDENCE runs)
            i = item.get("index")
            if str(i).lstrip("-").isdigit():
                reject.add(int(i))
                try:
                    confidence[int(i)] = float(item.get("confidence"))
                except (TypeError, ValueError):
                    pass
        elif str(item).lstrip("-").isdigit():
            reject.add(int(item))
    kept = [{**f, "producer": producer} for i, f in enumerate(first) if i not in reject]
    union = [{**f, "producer": producer} for f in first] + additional
    merge_second.last_confidence = confidence
    return union, kept + additional, reject, additional


def cmd_second(args, entries):
    for e in entries:
        repo, pr_dir = fetch(e)
        first_path = HERE / "runs" / args.run / "findings" / args.first / f"{pr_key(e)}.json"
        first = json.loads(first_path.read_text(encoding="utf-8"))["findings"]
        indexed = [{"index": i, **{k: f[k] for k in ("file", "start_line", "end_line", "message")}}
                   for i, f in enumerate(first)]
        prompt = fmt(SECOND_PROMPT, e, pr_dir).replace("{first_json}", json.dumps(indexed, indent=1))
        if args.second == "codex":
            raw, ms, rc, err = run_codex(prompt, repo)
        else:
            raw, ms, rc, err = run_claude(prompt, repo, SECOND_SCHEMA)
        parsed = last_json_block(raw)
        if rc == 0 and parsed is None:
            rc = 3
        if rc != 0:
            record_failure(args.run, f"{args.first}+{args.second}", e, rc, raw, err)
            continue
        producer = f"{args.first}+{args.second}"
        union, filtered, reject, additional = merge_second(first, parsed, producer, repo)
        extra = {"reject": sorted(reject), "n_additional": len(additional)}
        if getattr(merge_second, "last_confidence", None):
            extra["reject_confidence"] = {str(k): v for k, v in sorted(merge_second.last_confidence.items())}
        write_findings(args.run, f"{producer}-add", e, union, ms, raw, extra=extra, err=err)
        write_findings(args.run, f"{producer}-filter", e, filtered, ms, raw, err=err)


def cmd_preflight(args):
    """Print the models every arm will actually use, write runs/<run>/preflight.json, and refuse to
    proceed when the Claude CLI does not resolve to the expected model. Run this BEFORE the first
    review of a run (lesson from r1, where the Claude arm's model was assumed, not checked)."""
    exe = shutil.which("claude") or "claude"
    ver = subprocess.run([exe, "--version"], text=True, capture_output=True).stdout.strip()
    cmd = [exe, "-p", "Reply with the single word ok.", "--output-format", "json", "--max-turns", "1",
           "--no-session-persistence"]
    if CLAUDE_MODEL:
        cmd += ["--model", CLAUDE_MODEL]
    r = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=300)
    try:
        env = json.loads(r.stdout)
        claude_models = sorted((env.get("modelUsage") or {}).keys())
        claude_err = env.get("result") if env.get("is_error") else None
    except json.JSONDecodeError:
        claude_models, claude_err = [], (r.stdout or r.stderr)[-300:]
    codex_ver = subprocess.run(["codex", "--version"], text=True, capture_output=True, shell=True).stdout.strip()
    codex_model = ""
    cfg = pathlib.Path.home() / ".codex" / "config.toml"
    if cfg.exists():
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("model ") or line.strip().startswith("model="):
                codex_model = line.split("=", 1)[1].strip().strip('"')
                break
    info = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "run": args.run,
            "claude": {"cli": ver, "requested": CLAUDE_MODEL or "(cli default)", "resolved": claude_models, "error": claude_err},
            "codex": {"cli": codex_ver, "config_model": codex_model, "effort": "high (harness -c override)"},
            "judge": args.judge}
    out = HERE / "runs" / args.run / "preflight.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps(info, indent=2))
    if claude_err or not claude_models:
        raise SystemExit("preflight FAILED: Claude CLI did not resolve a model")
    if args.expect_claude and claude_models != [args.expect_claude]:
        raise SystemExit(f"preflight FAILED: expected Claude model {args.expect_claude}, CLI resolved {claude_models}")
    print("preflight OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "review", "second", "preflight"])
    ap.add_argument("--set", default="test", choices=["test", "full"])
    ap.add_argument("--pr", type=int, action="append", help="index into the set; repeat; default all")
    ap.add_argument("--run", default="r1")
    ap.add_argument("--arm", choices=["codex", "claude"])
    ap.add_argument("--first", choices=["codex", "claude"])
    ap.add_argument("--second", choices=["codex", "claude"])
    ap.add_argument("--expect-claude", default="", help="preflight: refuse unless the Claude CLI resolves to this model id")
    ap.add_argument("--judge", default="google/gemini-3.1-pro-preview x3 majority; control anthropic/claude-sonnet-5", help="preflight: judge design to record")
    args = ap.parse_args()
    if args.cmd == "preflight":
        return cmd_preflight(args)
    m = manifest(args.set)
    entries = [m[i] for i in args.pr] if args.pr else m
    if args.cmd == "fetch":
        for e in entries:
            fetch(e)
    elif args.cmd == "review":
        if not args.arm:
            raise SystemExit("--arm required")
        cmd_review(args, entries)
    else:
        if not (args.first and args.second) or args.first == args.second:
            raise SystemExit("--first and --second must differ")
        cmd_second(args, entries)


if __name__ == "__main__":
    main()
