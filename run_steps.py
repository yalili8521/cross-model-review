"""Run cross-model-review steps one after another in a detached process (Windows PowerShell 5.1 kills a
`2>&1 | Tee-Object` pipeline on the first stderr line, so chaining is done here instead).

  python run_steps.py --log work/logs/x.log --claude-model claude-fable-5-2 \
      "review --run r2 --arm claude --pr 16 --pr 17" \
      "second --run r2 --first codex --second claude --pr 3 --pr 5"
  python run_steps.py --log work/logs/y.log --start-at 11:01 "drive --codex-only"

Each positional argument is one cross_model_review.py (or drive.py, when it starts with "drive") command
line. Steps run in order regardless of the previous step's exit code; every step's stdout and
stderr go to the log with a timestamped header.
"""
import argparse
import datetime
import os
import pathlib
import shlex
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--claude-model", default="")
    ap.add_argument("--start-at", default="", help="HH:MM local; sleep until then before the first step")
    ap.add_argument("--steps-file", default="", help="file with one step per line (avoids shell quoting)")
    ap.add_argument("steps", nargs="*")
    a = ap.parse_args()
    if a.steps_file:
        a.steps += [l.strip() for l in open(HERE / a.steps_file, encoding="utf-8") if l.strip() and not l.startswith("#")]
    if not a.steps:
        raise SystemExit("no steps")
    log = open(HERE / a.log, "a", encoding="utf-8", buffering=1)
    env = dict(os.environ)
    if a.claude_model:
        env["CROSS_MODEL_REVIEW_CLAUDE_MODEL"] = a.claude_model
    if a.start_at:
        now = datetime.datetime.now()
        if " " in a.start_at:  # "MM-DD HH:MM": a date days away (Codex weekly cap)
            t = datetime.datetime.strptime(f"{now.year}-{a.start_at}", "%Y-%m-%d %H:%M")
            if t <= now:
                t = t.replace(year=now.year + 1)
        else:
            h, m = map(int, a.start_at.split(":"))
            t = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if t <= now:
                t += datetime.timedelta(days=1)
        log.write(f"[run_steps {now:%m-%d %H:%M:%S}] sleeping until {t:%m-%d %H:%M}\n")
        time.sleep((t - now).total_seconds())
    for step in a.steps:
        parts = shlex.split(step)
        script = "drive.py" if parts[0] == "drive" else "cross_model_review.py"
        if parts[0] == "drive":
            parts = parts[1:]
        cmd = [sys.executable, "-u", str(HERE / script), *parts]
        log.write(f"\n[run_steps {datetime.datetime.now():%m-%d %H:%M:%S}] START {' '.join(cmd[2:])}\n")
        rc = subprocess.run(cmd, cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
        log.write(f"[run_steps {datetime.datetime.now():%m-%d %H:%M:%S}] END rc={rc}\n")
    log.write(f"[run_steps {datetime.datetime.now():%m-%d %H:%M:%S}] ALL DONE\n")


if __name__ == "__main__":
    main()
