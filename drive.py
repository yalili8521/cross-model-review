"""Run everything that still needs the Codex CLI, across ChatGPT quota windows.

  python drive.py [--run r1]

Order: the reverse direction (Claude first, Codex second) for every PR that lacks it, then
Codex single reviews still missing (each success is followed by the Claude second opinion
on it); both smallest diff first, so the 23k-line emdash PR, which has exhausted a Codex
window on every attempt so far, comes last. When Codex reports a usage limit, the driver sleeps
until the reset time named in the failure note and continues. A PR that fails for any
other reason is tried once and left recorded under runs/<run>/failed/ (one pass per arm).
"""
import argparse
import datetime
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cross_model_review import HERE, manifest, pr_key  # noqa: E402


def log(msg):
    print(f"[drive {datetime.datetime.now():%m-%d %H:%M:%S}] {msg}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r1")
    ap.add_argument("--codex-only", action="store_true", help="only the Codex single arm; no Claude second opinions (used while the Claude model is being switched)")
    a = ap.parse_args()
    m = manifest("test")
    order = sorted(range(len(m)), key=lambda i: m[i]["lines_added"] + m[i]["lines_removed"])

    def have(arm, i):
        return (HERE / "runs" / a.run / "findings" / arm / f"{pr_key(m[i])}.json").exists()

    def limit_note(arm, i):
        p = HERE / "runs" / a.run / "failed" / arm / f"{pr_key(m[i])}.txt"
        if p.exists() and time.time() - p.stat().st_mtime < 300:
            t = p.read_text(encoding="utf-8", errors="replace")
            if "usage limit" in t:
                return t
        return None

    def run(*args):
        subprocess.run([sys.executable, str(HERE / "cross_model_review.py"), *args, "--run", a.run], cwd=HERE)

    tried = set()  # (arm, i) attempted and failed for a non-quota reason: not retried
    while True:
        single = [i for i in order if not have("codex", i) and ("codex", i) not in tried]
        rev = [] if a.codex_only else [i for i in order if not have("claude+codex-add", i) and ("claude+codex", i) not in tried]
        if not single and not rev:
            log("nothing left to run")
            return
        log(f"todo: codex single {single}; claude->codex {rev}")
        hit = None
        for i in rev:
            run("second", "--first", "claude", "--second", "codex", "--pr", str(i))
            if have("claude+codex-add", i):
                continue
            hit = limit_note("claude+codex", i)
            if hit:
                break
            tried.add(("claude+codex", i))
        if hit is None:
            for i in single:
                run("review", "--arm", "codex", "--pr", str(i))
                if have("codex", i):
                    if not a.codex_only:
                        run("second", "--first", "codex", "--second", "claude", "--pr", str(i))
                    continue
                hit = limit_note("codex", i)
                if hit:
                    break
                tried.add(("codex", i))
        if hit is None:
            continue  # pass finished without a quota hit; loop once more to confirm nothing is left
        # Only the limit message itself decides the kind of limit: the note also carries Codex's
        # echo of the diff, and emdash's sitemap code contains the word "weekly" (both "weekly
        # cap" stops on 11-26 came from that, while the message said "try again at HH:MM").
        msg = "\n".join(l for l in hit.splitlines() if "usage limit" in l.lower())
        mo = re.search(r"try again at (\d{1,2}):(\d{2}) ?(AM|PM)", msg)
        now = datetime.datetime.now()
        # Date wording ("try again at Dec 2nd, 2026 1:14 PM") is used for the weekly cap, but also for a
        # 5-hour window that crosses midnight ("Nov 28th, 2026 4:52 AM" at 23:58). Only a reset more
        # than a day away is the weekly cap.
        md = re.search(r"try again at ([A-Z][a-z]{2})[a-z]* (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}) (\d{1,2}):(\d{2}) ?(AM|PM)", msg)
        far = False
        if md:
            t = datetime.datetime.strptime(f"{md[1]} {md[2]} {md[3]} {md[4]}:{md[5]} {md[6]}", "%b %d %Y %I:%M %p")
            far = (t - now) > datetime.timedelta(days=1)
        if "weekly" in msg.lower() or far or re.search(r"try again at [^.\n]* on ", msg):
            # the weekly cap: a reset days away; stop so the person can decide (credits / wait)
            log("WEEKLY limit reached; stopping so iii can reset or add credits: " + msg.strip()[-300:])
            raise SystemExit(4)
        if md:
            t += datetime.timedelta(minutes=4)
        elif mo:
            h = int(mo[1]) % 12 + (12 if mo[3] == "PM" else 0)
            t = now.replace(hour=h, minute=int(mo[2]), second=0, microsecond=0)
            if t <= now:
                t += datetime.timedelta(days=1)
            t += datetime.timedelta(minutes=4)
        else:
            t = now + datetime.timedelta(hours=1)
        # Retry every 15 min rather than sleeping to the reset: iii can reset the Codex limits by
        # hand, and a refused call costs nothing but a failure note (seen overnight 11-27).
        log(f"usage limit; reset {t:%m-%d %H:%M}; retrying in 15 min")
        time.sleep(min(900, max(60, (t - now).total_seconds())))


if __name__ == "__main__":
    main()
