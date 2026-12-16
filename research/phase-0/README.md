# Phase 0 — SDK integration experiments

## Start here

Run on a disposable, credential-free Linux development machine or VM with approved access to GitHub and the package registry. Prerequisites: git, Python 3, Bun 1.4.4 (pinned by upstream), GNU coreutils, util-linux unshare, iproute2 and enabled user/network namespaces. Do not use your normal institutional credentials or production workspace.

From this repository:

```bash
bash research/phase-0/run-sdk-probe.sh
```

The runner checks the exact OpenCode v2.5.1 commit, uses a temporary checkout by default, installs locked dependencies, creates a loopback-only network namespace, self-tests the mock fixture, starts it, then runs the SDK probe with an explicit persistent SQLite file. The optional first argument is a clean, disposable checkout at the pinned revision. The default checkout and temporary evidence database are removed on exit; preserve the terminal output outside the temporary directory for research evidence.

To record output with its exit status in Bash:

```bash
set -o pipefail
bash research/phase-0/run-sdk-probe.sh 2>&1 | tee sdk-probe.log
```

Never commit raw logs until sanitized. The isolated namespace restricts IP networking during inference; it is not filesystem/tenant isolation or a production sandbox. Dependency installation uses network access and can execute upstream code; use a disposable environment. If prerequisites or isolation fail, stop rather than remove the guard. This runner does not run the complete upstream test suite.

## Ubuntu/AppArmor compatibility — 2026-12-15

The operator confirmed Bun 1.4.4, `kernel.apparmor_restrict_unprivileged_userns = 1`, and that ordinary unshare fails at uid_map. A manual sudo network namespace test succeeded with only lo and no IPv4 routes.

For that host use:

```bash
bash research/phase-0/run-sdk-probe.sh --sudo-net
```

Do not sudo the whole script or disable AppArmor. The opt-in mode uses sudo only for namespace/loopback setup, then setpriv drops UID/GID to the invoking user, clears groups and capabilities and sets no-new-privileges before research execution. The preflight checks interface names, routes, identity and capability state. Privilege-drop flags were separately tested in the development container; the revised full runner has not yet executed on the operator's system. No SDK result claimed. Runner revision: f0e758cdfa2fd453e93b59d8d113a0d0628c044e; the hashes below describe the earlier runner version.

## First actual OpenCode run — 2026-12-15 (operator-reported)

Observed on Linux x64, Bun 1.4.4, Python 3.14.4, pinned upstream commit d98c6c183c72d0f9aa66108721b2a27c04936df2:
- Network isolation preflight PASS (mode=sudo, UID 1000).
- Dependency install completed: 1565 packages, 881.03s. Registry retry, platform and obsolete patch warnings; 3 postinstall scripts blocked by Bun. Do not trust all scripts indiscriminately.
- Mock self-tests 7/7 PASS in 0.527s. Python HTTPError cleanup ResourceWarning, not a test failure.
- E02-catalog PASS (workspace catalog).
- First explicit stateless generation FAILED with ModelNotFoundError: sofie-mock/sofie-mock. No HTTP generation success, session reopen or tool round-trip result observed. The failure is not evidence that SOFIE models are incompatible, and no live model was used.

Source trace: [stateless generate handler](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/server/src/handlers/generate.ts#L22-L35) resolves from Global.Service.config; [model list handler](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/server/src/handlers/model.ts) uses location-scoped Model.Service; [server routes](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/server/src/routes.ts#L196-L218) map config.directory to global configuration. Original probe checked workspace location only. This is a verified probe coverage mismatch, and a plausible cause, not proven root cause. The revision writes explicit mock config file, checks workspace and global catalogs independently, and asserts global default before generation. Removed unsupported config.global option (see server options). Probe revision a6a1ac3ab25c7ccd06ed3bbac27af6e6050ff11e; readback matched. Not yet executed/typechecked.

For iterative debugging use a dedicated disposable checkout outside the SOFIE repository:

```bash
bash research/phase-0/run-sdk-probe.sh --sudo-net "$HOME/sofie-opencode-v2.5.1"
```

The previous temp checkout was scheduled for cleanup by the EXIT trap, so first persistent run may need a full clone/install. Runner revision 54f67c832fc535620498d83a89da37fe1b0d0cbb retains explicitly supplied checkout and records successful installation identity in its Git metadata. Later runs reuse existing node_modules only when marker matches exact pinned commit and Bun version; this is a convenience, not dependency integrity attestation. Use only a dedicated trusted disposable checkout, never production sources. If dependencies become suspect, delete its install marker and reinstall in that checkout. The isolated test guard remains mandatory.

## Second attempt — 2026-12-16 (operator-reported)

Persistent checkout at ~/sofie-opencode-v2.5.1: isolation preflight and pinned clone succeeded. Bun reported 1,561 installed packages, DNSResolveFailed for @ibm/plex@6.4.1 and other tarball warnings, failed to install one package after 34,521.68 seconds. The SDK probe was not reached. No new model compatibility result. The partial checkout should be retained; do not remove node_modules, change the lockfile, trust all blocked postinstalls, or relax inference isolation.

Runner revision 2278b0d3320e57ce9c9cdd2a29364ef08adb93e7 adds a credential-free npm registry HTTPS preflight (20-second request limit), 25-minute dependency install timeout and a dedicated persistent Bun package cache inside the disposable checkout's Git directory. A successful locked install is still required before executing SDK tests. Retry with the same checkout after connectivity recovers. These timeout/cache changes were read back from GitHub; actual runtime verification is pending. The timeout is an operational guard, not an estimate of completion time.

## Third attempt — 2026-12-16 (operator-reported)

The persistent checkout recovered: four packages installed in 19.23s. Network isolation preflight passed as UID 1000; mock self-tests 7/7 PASS in 0.527s. Actual SDK PASS records: E02-catalog-workspace, E02-catalog-global, E02-default-selection, E02-http-explicit, E02-http-default, E01-persistence-reopen. E03 failed the combined finished/toolSuccess/finalText assertion; the output did not establish which component failed. Six of seven SDK probe checks passed. This verifies basic mock inference and session retrieval after clean host reopen, not live SOFIE or crash recovery. No full agent tool success yet.

Pinned [tool registry snapshot](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/tool.ts#L610-L655) can place registered tools inside Code Mode instead of advertising them directly. The mock recognizes a directly advertised probe_echo function, so the revised probe explicitly sets options.codemode=false for that synthetic tool, which is supported by [tool options](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/schema/src/tool.ts#L74-L96). This is a plausible source-level diagnosis, not a proven root cause. Added fixture-only event diagnostics, individual assertions, and mock request-shape traces (roles, stream flag, echo advertisement and finish reason; no message bodies, headers or credentials). Probe commit acf167f47bfdedb91449545c47d761066b1594b2; mock commit 62d4bb4b6d823857ded1943a3125f2cd49ca8c9b. Revised files were read back; no new execution claimed. Retry with same successful checkout; no new dependency setup should be required if marker and node_modules remain.

## Fourth attempt — 2026-12-16 (operator-reported): PASS

Revision 973b9cc; upstream d98c6c183c72d0f9aa66108721b2a27c04936df2; Linux x64, Bun 1.4.4, Python 3.14.4. The runner reused previously installed research dependencies; isolation preflight passed with UID 1000. Mock fixture self-tests: 7/7 PASS in 0.524s. The HTTPError cleanup ResourceWarning remains nonfatal.

All seven SDK checks passed:

| Check | Observed result |
|---|---|
| E02-catalog-workspace | PASS |
| E02-catalog-global | PASS |
| E02-default-selection | PASS |
| E02-http-explicit | PASS |
| E02-http-default | PASS |
| E01-persistence-reopen | PASS |
| E03-tool-round-trip | PASS |

Trace: two stateless streamed requests with user-only messages returned stop; after reopening the host, primary session request contained system/user roles and advertised probe_echo, finish tool_calls. Durable events recorded tool input, call, and success for call_probe. The next request had system/user/assistant/tool roles and returned stop; session.text.ended identified MOCK_TOOL_DONE, followed by execution.succeeded. Diagnostic: finished=true, toolSuccess=true, finalText=true, echoCalls=1. The revised direct-tool fixture works; the previous run lacked enough trace data to prove its exact root cause.

Evidence provenance: terminal output supplied by operator, not independently rerun by the reviewing assistant. No full upstream suite, live SOFIE request, production isolation proof, crash-replay guarantee or benchmark result. E01/E02/E03 are smoke scenarios only; P0.1 and extension-boundary decision remain open. Continue P0.4 authorized model qualification in parallel with remaining source/negative tests and P0.2/P0.3 research.

## Smoke test acceptance criteria (observed in fourth attempt)

Each probe prints a JSON PASS record only after its assertion succeeds:

- E02-catalog-workspace and E02-catalog-global: approved mock model appears in both relevant catalogs.
- E02-default-selection: global default matches the mock provider and model.
- E02-http-explicit: explicit selection returns MOCK_READY through the native compatible provider.
- E02-http-default: configured default returns MOCK_READY.
- E01-persistence-reopen: session remains available after closing and reopening the embedded host with the same database.
- E03-tool-round-trip: registered echo tool receives hello exactly once in this normal successful scenario; durable tool success, final MOCK_TOOL_DONE and execution success are observed.

An exception, timeout or nonzero exit is not a pass. The experiment is exploratory: actual SDK API compatibility, permissions, readiness, tool behavior, and persistence require runtime validation. No claim of exactly-once behavior under crashes, strict provider catalog exclusivity or production security is made.

## Actual verification — 2026-12-15

- Re-ran existing mock_provider.py self-tests: 7/7 passed, 0.530 seconds, Python 3.13.5.
- Mock file SHA-256: f6ba1eaa1b3eb83a3b0bae38236380ce2ef25309b6d20b47ca0e7b242bf49603; Git blob 37f96812ff532ab6170ba83a3ef46cd1c686ef0c.
- Runner shell syntax: bash -n passed.
- Runner invocation: BLOCKED: missing bun; exit 2. No SDK assertion executed.
- GitHub DNS failed in the available execution environment; no upstream dependency installation or typecheck.
- SDK probe SHA-256: 3c6262d0ee5ab94f49bcc281def9197c9da3a6279205533463869240175d633d; Git blob fec4eadda7ceb81323bb5d89bf50396bb4454b36.
- Runner SHA-256: 6bc2400a44cf1d518654adda0d9019381d3a0342ea835e817b24767048962565; Git blob 8224d96d5734f31bda0ddae4b2ac902bcc83666c.
- Both new files were read back from main and matched their local Git blob hashes.

## Live SOFIE qualification

Do not put real keys into the mock experiment, GitHub source, logs, or chat. For P0.4, first obtain authorized endpoint details: exact model IDs, API protocol/base URL, revision and quantization, context/output limits, and request quotas. Use a scoped temporary credential via local environment or an approved secret store only when the live test is prepared. Rotate it afterward if institutional policy requires it. No live SOFIE calls have been made.

P0.1 remains open. See [SDK audit](../../docs/phase-0/opencode-sdk-plugin-audit.md) for remaining upstream tests and extension-boundary experiments.
