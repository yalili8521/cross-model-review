# Human sample: 10 of the 32 findings Codex added after Claude that the judge accepted as valid but the golden set never labeled
# Tally 2026-12-02: 6 of the 10 were judged by hand (the author; the assistant only extracted the code around each finding and gave no opinion before the verdict): 5 REAL, 1 ARGUABLE, 0 WRONG. The remaining 4 were not hand-checked.
# Picked with random.seed(20261202) from work/codex_added_45.md. Fill the Verdict line for each: REAL (would ask for a change) / ARGUABLE (true but not worth a change) / WRONG. One line of reason.

## Sample 2: DisciplinedSoftware/Codebase-Conversion#1
PR: https://github.com/DisciplinedSoftware/Codebase-Conversion/pull/1/files
File: fortran_to_rust/test_harness.py line 735
Local checkout: work/repos/DisciplinedSoftware_Codebase-Conversion (head 4b46d68c21)

Finding:
NaN outputs can pass accuracy with zero error. Python's max([0.0, nan]) returns 0.0, so matching input arrays printed before a corrupted output array hide its NaNs. For DGEMM, unchanged A/B followed by an entirely NaN C can therefore pass. An in-memory reproduction with Fortran output [1.0, 2.0] and Rust output [1.0, NaN] returned passed=True and max_abs_error=0.0. Explicitly reject non-finite values before reducing errors.

Verdict: REAL
Reason: Verified in Python that max([0.0, nan]) returns 0.0, so NaNs after correct values pass the tolerance check; a correctness test that passes an all-NaN result needs a non-finite check. (iii, 2026-12-02; code context extracted by assistant, verdict by iii)

## Sample 6: DisciplinedSoftware/Codebase-Conversion#1
PR: https://github.com/DisciplinedSoftware/Codebase-Conversion/pull/1/files
File: convert.py line 263
Local checkout: work/repos/DisciplinedSoftware_Codebase-Conversion (head 4b46d68c21)

Finding:
The non-interactive pipeline returns normally regardless of failed conversions, cargo build/test failures, or failed numerical checks, so the advertised CI command exits with status 0. A mocked run with every conversion/build/test/accuracy result failing still returned normally. After writing the report, propagate a nonzero exit status when required pipeline checks fail.

Verdict: REAL
Reason: README labels the command as CI mode, but the end of main() only prints the report and returns; the only sys.exit(1) is for unfetchable sources, so build, test and accuracy failures all exit 0 and CI stays green. (iii, 2026-12-02; code context by assistant, verdict by iii)

## Sample 13: brianc/node-postgres#3650
PR: https://github.com/brianc/node-postgres/pull/3650/files
File: packages/pg/lib/client.js line 722
Local checkout: work/repos/brianc_node-postgres (head b922f0ddfa)

Finding:
[P2] Preserve the query callback receiver. Query.handleReadyForQuery and Query.handleError invoke callbacks as this.callback(...), providing the Query instance as this. The new arrow wrapper instead calls origCb as a plain function, making this undefined for strict callbacks whenever tracing is enabled. An isolated probe using the checkout's Client.query and Query implementations reproduces this difference with and without a subscriber. Callbacks accessing query state through this can now throw merely because instrumentation was enabled. Use a normal function and forward its receiver.

Verdict: ARGUABLE
Reason: The receiver change is real (this.callback(...) in query.js vs a bare origCb(err, res) in the wrapper), but relying on this inside a query callback is undocumented and rare; would not block the PR for it. (iii, 2026-12-02; code context by assistant, verdict by iii)

## Sample 16: cmik/apilix#12
PR: https://github.com/cmik/apilix/pull/12/files
File: client/src/store.tsx line 462
Local checkout: work/repos/cmik_apilix (head 0c34439aee)

Finding:
Switching workspaces silently discards access to unsaved request drafts, independently of the persistence debounce. RequestBuilder keeps edits only in a cache keyed by tab ID; clearing tabs here and reopening the request after switching back generates a different tab ID and loads the saved version. Waiting longer before switching does not help. Preserve each workspace's draft/tab state or prompt before discarding dirty tabs; creation and duplication also clear them.

Verdict: REAL
Reason: SWITCH_WORKSPACE sets tabs to [], unsaved edits live only in RequestBuilder's Map keyed by tab id, and reopening generates a new id, so drafts are lost with no prompt; the author's own App.tsx comment says RequestBuilder stays mounted to preserve unsaved changes. (iii, 2026-12-02; code context by assistant, verdict by iii)

## Sample 17: cmik/apilix#12
PR: https://github.com/cmik/apilix/pull/12/files
File: client/src/utils/sync/s3Adapter.ts line 32
Local checkout: work/repos/cmik_apilix (head 0c34439aee)

Finding:
The S3 object key always includes the local workspace ID, but independently created workspaces on different machines receive different IDs. Therefore, the documented workflow of entering identical bucket, prefix and credentials on another machine cannot retrieve the first machine's workspace: it requests a different object. This remains broken after implementing the missing signing IPC. A configurable remote workspace ID/object key or an import mechanism that preserves remote identity is needed.

Verdict: REAL
Reason: Object key is prefix + local random workspace id; a second machine generates its own id and pulls a different key, so the documented cross-machine workflow (WORKSPACES.md steps 6 to 7) cannot work; no id field or import path exists. (iii, 2026-12-02; needed a second explanation before deciding; code context by assistant, verdict by iii)

## Sample 27: scotthamilton77/agents-config#1
PR: https://github.com/scotthamilton77/agents-config/pull/1/files
File: README.md line 108
Local checkout: work/repos/scotthamilton77_agents-config (head 1fc789709a)

Finding:
The documented manual installation is broken by the directory moves: the agents, skills, and persona sources referenced here no longer exist under src/user/.claude. It also omits INSTRUCTIONS.md and CLAUDE-EXTENSIONS.md, which the replacement AGENTS.md now requires. Following these commands produces copy failures and an incomplete instruction installation. Update both the manual and project-level examples for the new layout and dependencies.

Verdict: REAL
Reason: Checked the paths in the checkout: src/user/.claude/agents, skills and AGENT-PERSONA.md.template no longer exist (moved to src/user/.agents/), so the README's manual cp commands fail; the AGENTS.md template also references INSTRUCTIONS.md and CLAUDE-EXTENSIONS.md that the steps never copy. (iii, 2026-12-02; code context by assistant, verdict by iii)

## Sample 28: scotthamilton77/agents-config#1
PR: https://github.com/scotthamilton77/agents-config/pull/1/files
File: scripts/install.sh line 477
Local checkout: work/repos/scotthamilton77_agents-config (head 1fc789709a)

Finding:
The new Codex installation ignores CODEX_HOME. With CODEX_HOME pointing elsewhere, even an explicit --tools=codex writes into ~/.codex and reports success while leaving the active Codex configuration untouched; auto-detection likewise checks the wrong directory. Resolve the Codex destination from CODEX_HOME, falling back to ~/.codex, and use it consistently for detection and installation. Codex documents this lookup in its [AGENTS.md guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md).

Verdict: not hand-checked
Reason: iii stopped after six; this one was not judged by hand.

## Sample 30: scottlz0310/Mcp-Docker#29
PR: https://github.com/scottlz0310/Mcp-Docker/pull/29/files
File: services/copilot-review-mcp/internal/auth/handler.go line 221
Local checkout: work/repos/scottlz0310_Mcp-Docker (head e7705d269e)

Finding:
GET /user establishes that a token works against GitHub, but cannot establish that it was issued for this MCP resource. Consequently, a PAT or token issued to an unrelated OAuth application authenticates successfully without passing through this facade. Combined with /token returning the raw GitHub credential, this leaves no audience boundary between GitHub and the MCP service: credentials disclosed to an MCP client also grant direct GitHub API access. Although issue #28 deliberately proposes raw-token reuse, it conflicts with [MCP's token audience requirements](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization#token-handling). Issue and validate facade-specific access tokens, retaining the corresponding GitHub credentials server-side.

Verdict: not hand-checked
Reason: iii stopped after six; this one was not judged by hand.

## Sample 35: simnaut/emdash#2
PR: https://github.com/simnaut/emdash/pull/2/files
File: packages/core/src/astro/routes/api/auth/mode.ts line 46
Local checkout: work/repos/simnaut_emdash (head 41d750067f)

Finding:
[P2] Report the effective development auth mode. With Cloudflare Access configured, this public endpoint returns cloudflare-access even in development, whereas handleEmDashAuth explicitly falls back to session authentication in DEV. LoginPage now successfully fetches this endpoint and immediately redirects to the dashboard; without a session, middleware redirects back to login, producing a continuous redirect/reload loop. Previously the unauthenticated manifest request failed and did not trigger this external-auth redirect.

Verdict: not hand-checked
Reason: iii stopped after six; this one was not judged by hand.

## Sample 36: simnaut/emdash#2
PR: https://github.com/simnaut/emdash/pull/2/files
File: packages/admin/src/components/RepeaterField.tsx line 69
Local checkout: work/repos/simnaut_emdash (head 41d750067f)

Finding:
[P2] Preserve item keys across edits. emitChange strips every _key before updating ContentEditor, which passes the new array back as value. This effect then calls ensureKeys, generating fresh Date.now()-based keys for every row. Ordinary keystrokes therefore remount the input components and lose focus; editing or reordering also invalidates collapsedItems. An in-memory check of these functions confirms that a parent update changes the key. Retain stable internal identities when synchronizing locally emitted values.

Verdict: not hand-checked
Reason: iii stopped after six; this one was not judged by hand.
