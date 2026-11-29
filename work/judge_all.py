"""Judge every arm of a run, one judge.ps1 call after another, per the PLAN amendment of
2026-11-25: Gemini 4 Hydrogen x3 (majority vote; disagreement = noise floor) then Claude
Sonnet 5 x1 as the control. Output files that already exist are skipped, so the script
can be relaunched after an interruption. Since 11-28 Hydrogen is reached through GitHub
Copilot (see JOBS); the run stops by itself when the monthly premium-request pool is too
low for another arm, and is relaunched after the pool resets (1st of the month).

Gemini's free tier answered 503 "high demand" for a whole pass on 11-28 (the judge then
reports "matcher returned invalid JSON response" per PR), so before each Google job the
script probes the API and waits until it answers, and a scoring file that covers fewer
PRs than the arm has findings for is set aside as .failed-<time>.json and the job is
retried on the next pass.

  python work/judge_all.py --run r2 [--log work/logs/judge_r2.log]
"""
import argparse
import datetime
import glob
import json
import os
import pathlib
import subprocess
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent.parent
ARMS = ["claude", "codex", "codex+claude-add", "codex+claude-filter", "claude+codex-add", "claude+codex-filter"]
# 11-28: the Google API free tier allows 20 requests/day/model, so Gemini 4 Hydrogen is reached through
# iii's GitHub Copilot login instead (pi provider github-copilot; the model is registered in
# ~/.pi/agent/models.json with Copilot's headers). Copilot bills one "premium request" per
# user-initiated call (matcher chunk, classifier prompt); the monthly pool is read before each job.
# 11-28 14:20, iii: "用antigravity 试一下" — Gemini 4 Hydrogen through the Antigravity CLI (provider "agy",
# ReviewBench/scripts/lib/agy-session.ts) on the Google-account quota. Three reps, majority vote, as in the
# 11-25 design; the Sonnet 5 single run stays as the leaderboard control. One-PR check 14:13: 12/12 verdicts
# identical to Sonnet. Quota is read from `agy -p /usage` before each job and the run waits for the
# five-hour window when it is nearly spent (eval.ts checkpoints per PR, so a rerun resumes).
# 11-28 15:00, iii ("嗯，试一下吧"): ONE Hydrogen pass instead of three. The noise floor is now the
# disagreement between the two judges (Sonnet 5 via pi, Hydrogen via Antigravity) on the same arm:
# 290/312 identical verdicts on the claude arm. Three reps would have cost ~4 weeks of quota.
JOBS = [("agy", "gemini-4-hydrogen", 1)]
AGY_EXE = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
COPILOT_HEADERS = {"Accept": "application/json", "User-Agent": "GitHubCopilotChat/0.26.7",
                   "Editor-Version": "vscode/1.99.0", "Editor-Plugin-Version": "copilot-chat/0.26.7"}


def copilot_quota():
    """(remaining, entitlement, reset_date) premium requests for the Copilot login in ~/.pi/agent/auth.json."""
    auth = json.load(open(pathlib.Path.home() / ".pi" / "agent" / "auth.json", encoding="utf-8"))
    tok = auth["github-copilot"]["refresh"]  # the GitHub OAuth token; never logged
    req = urllib.request.Request("https://api.github.com/copilot_internal/user",
                                 headers={**COPILOT_HEADERS, "Authorization": f"token {tok}"})
    j = json.loads(urllib.request.urlopen(req, timeout=60).read())
    q = j["quota_snapshots"]["premium_interactions"]
    return q["remaining"], q["entitlement"], j.get("quota_reset_date")


def agy_usage():
    """[(bucket, kind, remaining_pct, reset_iso)] from `agy -p /usage`; empty list if it cannot be read."""
    try:
        out = subprocess.run([str(AGY_EXE), "-p", "/usage", "--output-format", "text"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120, cwd=str(HERE)).stdout
    except Exception:
        return []
    rows = []
    for line in out.splitlines():
        parts = [x.strip() for x in line.split("	")]
        if len(parts) >= 4 and parts[2].endswith("%"):
            try:
                rows.append((parts[0], parts[1], int(parts[2].rstrip("%")), parts[3]))
            except ValueError:
                pass
    return rows


def agy_wait_for_quota(say, min_pct=15):
    """Block until the Gemini five-hour and weekly meters both show at least min_pct remaining."""
    while True:
        rows = agy_usage()
        gem = [r for r in rows if r[0].lower().startswith("gemini")]
        if not gem:
            say("agy usage unreadable; continuing blind")
            return
        low = [r for r in gem if r[2] < min_pct]
        if not low:
            say("agy quota: " + "; ".join(f"{r[1]} {r[2]}%" for r in gem))
            return
        r = min(low, key=lambda r: r[2])
        try:
            reset = datetime.datetime.strptime(r[3], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            wait = max(120, (reset - datetime.datetime.now(datetime.timezone.utc)).total_seconds() + 120)
        except ValueError:
            wait = 1800
        wait = min(wait, 6 * 3600)
        say(f"agy quota low ({r[1]} {r[2]}% left, resets {r[3]}); sleeping {int(wait // 60)} min")
        time.sleep(wait)


def wait_for_complete_findings(run, arm, say, max_wait=8 * 3600):
    """Hold a job while the arm still lacks findings the claude arm has (emdash: Codex jobs running
    under iii's ChatGPT Pro upgrade, 11-28 14:50). Gives up after max_wait and judges what exists."""
    ref = {p.name for p in (HERE / "runs" / run / "findings" / "claude").glob("*.json")}
    waited = 0
    while True:
        have = {p.name for p in (HERE / "runs" / run / "findings" / arm).glob("*.json")}
        missing = sorted(ref - have)
        if not missing or waited >= max_wait:
            if missing:
                say(f"{arm}: judging without {missing} after {waited // 3600} h")
            return
        say(f"{arm}: waiting for findings {missing} (polling every 5 min)")
        time.sleep(300)
        waited += 300


def gemini_ready(model):
    """True when one tiny generateContent call succeeds; the key is never logged."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": "Reply with the word ok."}]}]}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                           "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    try:
        urllib.request.urlopen(req, timeout=60).read()
        return True, "200"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:  # network
        return False, type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r2")
    ap.add_argument("--log", default="work/logs/judge_r2.log")
    ap.add_argument("--concurrency", default="2")
    ap.add_argument("--passes", type=int, default=40, help="how many times to go over the job list")
    ap.add_argument("--probe-wait", type=int, default=600, help="seconds between Gemini probes while it is down")
    ap.add_argument("--probe-max", type=int, default=12 * 3600, help="give up on a Google job after this long down")
    ap.add_argument("--copilot-min", type=int, default=300,
                    help="stop before a Copilot job when fewer premium requests than this remain (one arm needs ~100-350)")
    a = ap.parse_args()
    log = open(HERE / a.log, "a", encoding="utf-8", buffering=1)

    def say(msg):
        log.write(f"[judge_all {datetime.datetime.now():%m-%d %H:%M:%S}] {msg}\n")

    # A process started before the user-level variable was set does not see it (the 11-28 00:04
    # Gemini runs all failed that way); read it from the registry as a fallback. Never logged.
    if not os.environ.get("GEMINI_API_KEY"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                os.environ["GEMINI_API_KEY"] = winreg.QueryValueEx(k, "GEMINI_API_KEY")[0]
        except OSError:
            pass

    for p in range(1, a.passes + 1):
        left = 0
        for provider, model, rep in JOBS:
            for arm in ARMS:
                default = provider == "anthropic" and model == "claude-sonnet-5" and rep == 0
                name = f"{arm}.json" if default else f"{arm}.{provider}-{model}.r{rep}.json"
                out = HERE / "runs" / a.run / "scoring" / name
                if out.exists():
                    continue
                if provider == "google":
                    waited = 0
                    while True:
                        ok, why = gemini_ready(model)
                        if ok:
                            break
                        if waited >= a.probe_max:
                            say(f"GIVING UP on {name}: Gemini still {why} after {waited // 3600} h")
                            break
                        say(f"Gemini {model} not ready ({why}); probing again in {a.probe_wait} s")
                        time.sleep(a.probe_wait)
                        waited += a.probe_wait
                    if not ok:
                        left += 1
                        continue
                wait_for_complete_findings(a.run, arm, say)
                if provider == "agy":
                    agy_wait_for_quota(say)
                q_before = None
                if provider == "github-copilot":
                    try:
                        q_before, ent, reset = copilot_quota()
                    except Exception as e:
                        say(f"Copilot quota read failed ({type(e).__name__}); running {name} blind")
                    else:
                        if q_before < a.copilot_min:
                            say(f"COPILOT quota low: {q_before}/{ent} premium requests left, resets {reset}; "
                                f"stopping before {name} so the pool is not spent on a partial arm")
                            return
                        say(f"Copilot premium requests before {name}: {q_before}/{ent} (resets {reset})")
                cmd = ["pwsh", "-NoProfile", "-File", str(HERE / "judge.ps1"), "-Run", a.run, "-Arm", arm,
                       "-Provider", provider, "-Model", model, "-Rep", str(rep), "-Concurrency", a.concurrency]
                say(f"START {name} (pass {p})")
                rc = subprocess.run(cmd, cwd=HERE, env=os.environ, stdout=log, stderr=subprocess.STDOUT).returncode
                if provider == "agy":
                    rows = agy_usage()
                    say("agy quota after: " + "; ".join(f"{r[1]} {r[2]}%" for r in rows if r[0].lower().startswith("gemini")))
                if q_before is not None:
                    try:
                        q_after = copilot_quota()[0]
                        say(f"Copilot premium requests spent by {name}: {q_before - q_after} (left {q_after})")
                    except Exception as e:
                        say(f"Copilot quota read failed after {name} ({type(e).__name__})")
                n_cand = len(glob.glob(str(HERE / "runs" / a.run / "findings" / arm / "*.json")))
                n_scored = -1
                if out.exists():
                    try:
                        n_scored = len(json.load(open(out, encoding="utf-8"))["per_pr"])
                    except Exception:
                        n_scored = -1
                    if n_scored < n_cand:
                        bad = out.with_name(out.stem + f".failed-{datetime.datetime.now():%m%d-%H%M}.json")
                        out.rename(bad)
                        say(f"SET ASIDE {name}: {n_scored}/{n_cand} PRs scored -> {bad.name}")
                say(f"END {name} rc={rc} scored={n_scored}/{n_cand} kept={out.exists()}")
                if not out.exists():
                    left += 1
        if left == 0:
            say("ALL DONE")
            return
        say(f"pass {p} done, {left} job(s) still missing")
    say(f"STOPPED after {a.passes} passes with jobs missing")


if __name__ == "__main__":
    main()
