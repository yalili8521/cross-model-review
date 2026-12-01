# Judge one arm's findings with ReviewBench's own judge.
# Usage (PowerShell, from the cross-model-review folder):
#   .\judge.ps1 -Run r2 -Arm codex                                   # leaderboard judge: anthropic / claude-sonnet-5
#   .\judge.ps1 -Run r2 -Arm codex -Provider google -Model gemini-3.1-pro-preview -Rep 1
# Output: runs\<Run>\scoring\<Arm>.json for the default (anthropic, sonnet-5, rep 0), otherwise
#         runs\<Run>\scoring\<Arm>.<provider>-<model>.r<Rep>.json so repeated judgings never overwrite.
# Auth (nothing here prints or stores credentials):
#   anthropic: ANTHROPIC_API_KEY, or a Claude Pro/Max login stored by `npx pi` -> /login (~/.pi/agent/auth.json)
#   google:    GEMINI_API_KEY
#   agy:       Antigravity CLI signed in to a Google account (model e.g. gemini-4-hydrogen; -low/-medium added per role)
#   openai:    OPENAI_API_KEY
param(
    [Parameter(Mandatory = $true)][string]$Run,
    [Parameter(Mandatory = $true)][string]$Arm,
    [int]$Limit = 0,
    [int]$Concurrency = 2,
    [string]$Provider = "anthropic",
    [string]$Model = "claude-sonnet-5",
    [int]$Rep = 0
)
$ErrorActionPreference = "Stop"
switch ($Provider) {
    "anthropic" {
        $piAuth = Join-Path $HOME ".pi\agent\auth.json"
        if (-not $env:ANTHROPIC_API_KEY -and -not (Test-Path $piAuth)) {
            throw "No Anthropic credentials: set ANTHROPIC_API_KEY or log in once with `npx pi` -> /login -> Claude Pro/Max."
        }
    }
    "google" { if (-not $env:GEMINI_API_KEY) { throw "No Google credentials: set GEMINI_API_KEY." } }
    "openai" { if (-not $env:OPENAI_API_KEY) { throw "No OpenAI credentials: set OPENAI_API_KEY." } }
    "github-copilot" {
        # Copilot subscription login stored by `npx pi` -> /login -> GitHub Copilot (billed in GitHub AI credits).
        $piAuth = Join-Path $HOME ".pi\agent\auth.json"
        if (-not (Test-Path $piAuth)) { throw "No GitHub Copilot login: run `npx pi` -> /login -> GitHub Copilot." }
    }
    "agy" {
        # Local cross-model-review addition (2026-11-28): Gemini through the Antigravity CLI on the Google-account quota
        # (ReviewBench/scripts/lib/agy-session.ts). Sign in once interactively with `agy`; headless runs reuse it.
        $agyExe = if ($env:AGY_EXE) { $env:AGY_EXE } else { Join-Path $env:LOCALAPPDATA "agy\bin\agy.exe" }
        if (-not (Test-Path $agyExe)) { throw "Antigravity CLI not found at $agyExe (install: irm https://antigravity.google/cli/install.ps1 | iex)." }
    }
    default  { throw "Unknown provider '$Provider' (anthropic | google | openai | github-copilot | agy)." }
}
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$rb = if ($env:REVIEWBENCH_DIR) { $env:REVIEWBENCH_DIR } else { Join-Path (Split-Path -Parent $here) "ReviewBench" }
$candidate = Join-Path $here "runs\$Run\findings\$Arm"
$isDefault = ($Provider -eq "anthropic" -and $Model -eq "claude-sonnet-5" -and $Rep -eq 0)
$outName = if ($isDefault) { "$Arm.json" } else { "$Arm.$Provider-$Model.r$Rep.json" }
$out = Join-Path $here "runs\$Run\scoring\$outName"
# Judge checkouts live outside the (OneDrive-synced) project folder: sync locks caused EPERM, and the
# deep path pushed some repos' long file names past Windows' 260-char limit. Long paths are enabled for
# the judge's git calls only (process-scoped config, nothing written to the user's git config).
$repoDir = Join-Path $env:LOCALAPPDATA "cross-model-review\judge-repos"
$env:GIT_CONFIG_PARAMETERS = "'core.longpaths=true'"
if (-not (Test-Path $candidate)) { throw "no findings at $candidate" }
New-Item -ItemType Directory -Force (Split-Path -Parent $out) | Out-Null
$npmArgs = @("run", "judge", "--", "--candidate", $candidate, "--provider", $Provider, "--model", $Model,
          "--output", $out, "--repo-dir", $repoDir, "--concurrency", "$Concurrency")
if ($Limit -gt 0) { $npmArgs += @("--limit", "$Limit") }
# 10 min per judge call is the default budget; the big PRs need more.
$env:REVIEW_BENCH_JUDGE_TIMEOUT_MS = "1800000"
Write-Host "[judge] run=$Run arm=$Arm provider=$Provider model=$Model rep=$Rep -> $outName"
Push-Location $rb
# Propagate npm's exit code: without this the script exits 0 even when eval.ts refused to write a partial
# leaderboard (seen 2026-11-28: 19 failed PRs, judge_all logged rc=0).
try { & npm @npmArgs; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
