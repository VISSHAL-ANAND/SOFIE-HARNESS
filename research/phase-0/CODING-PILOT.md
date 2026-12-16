# P0.5a — Fixed-model native OpenCode coding pilot

Status: implementation and source readback complete; execution pending. This is a constrained exploratory pilot, not the formal unmodified OpenCode performance baseline. The pinned upstream source is unmodified, but the SDK adapter, constrained tool set, relay and evaluator change the experiment environment. Preserve these settings for any matched comparison. Formal P0.5 remains gated on full qualification, approved deployment identity and a stronger workspace sandbox.

## First run

Run from the SOFIE-HARNESS repository using the existing successfully installed, clean OpenCode v2.5.1 checkout. Use an authorized disposable development environment with no production data. Do not sudo the Python coordinator.

```bash
git pull origin main
python3 research/phase-0/coding_pilot.py --self-test
python3 research/phase-0/coding_pilot.py --model sofie-code-0 --task B01
```

Run only if all offline tests pass and the institutional quota permits up to eight further requests. The coordinator also runs its offline tests automatically before prompting for authorization and the hidden model key. The SDK runs in the previously validated loopback-only IP namespace, and credentials stay in the outer Python relay. No installation is performed in coding mode. Default checkout: ~/sofie-opencode-v2.5.1; override using --checkout. The SDK timeout is 300 seconds; the upstream socket timeout is 45 seconds per I/O operation, not a total request deadline. The output cap is requested, not independently enforced by the server.

After reviewing the first pilot, and only when authorized quota permits, run the same task on THINK:

```bash
python3 research/phase-0/coding_pilot.py --model sofie-think-0 --task B01
```

B02 and B03 use the same command with --task B02 or --task B03. Do not run all combinations automatically until B01 is validated.

## Fixed task suite v0.1

| Task | Type | Initial files | Independent acceptance cases |
|---|---|---|---:|
| B01 | Bug fix: clamp integer to range | limits.py | 855 |
| B02 | Feature: shipping charge | shipping.py | 42 |
| B03 | Multi-file feature: discount and reward points | pricing.py, rewards.py | 99 |

All tasks are synthetic, deterministic and use a fresh workspace. They deliberately require a single return expression per function. B03 is multi-file editing, not a cross-module integration test. The restricted AST evaluator interprets a small allowlist of integer/boolean operations, comparisons, conditional expressions and min/max/abs. It does not import, compile, exec or eval model-written code. It rejects unsupported syntax, extra files, symlinks, nonregular files and oversized source. The evaluator, oracles and reference implementations stay outside the agent workspace and are never included in its prompt. This is test-vector coverage of the restricted language/domain, not a proof of general Python correctness. These tasks are public to the project and are tuning/pilot tasks, not a sealed holdout.

## Experimental controls and acceptance

- Pinned OpenCode commit d98c6c183c72d0f9aa66108721b2a27c04936df2; Bun 1.4.4; fixed SOFIE alias per run, no fallback. Exact weight revision, quantization and serving load still unknown.
- Native OpenCode build agent and read/edit/write tools; no custom coding tools, no shell, no agent-executed tests, no subagents, no web or network tools. Blanket deny followed by exact fixture-file read/edit permissions. Relay separately checks advertised tool inventory and emitted tool arguments, including reconstructed streamed calls, before forwarding to the SDK. Rejected responses are not repaired. These restrictions and buffered SSE are deliberate departures from default OpenCode operation.
- Fresh files and session each run. Initial evaluator must fail before any model call. Final PASS requires successful SDK exit, at least one model request, no rejected relay requests, every attempted upstream request successfully validated, tool feedback observed and all independent assertions passing. Agent success alone is insufficient. Failed and incomplete attempts are retained/reported; do not retry silently or change task criteria after seeing results.
- Budget: up to eight upstream attempts per task, requested 1024 output tokens per request; total requested maximum output is 8192 tokens. Input byte bounds and response byte bounds apply; there is no strict total token budget or known input-token count. Report nullable provider usage. The relay buffers SSE, so do not derive time-to-first-token or throughput from this experiment.
- The SDK IP isolation plus tool and relay guards are not a full filesystem/process/IPC sandbox. No arbitrary generated code execution is allowed. The same-UID relay is not a credential isolation security guarantee against hostile code. Use disposable environments, not personal or production workspaces. For unrestricted real coding tasks and execution of generated test suites, first implement and verify a stronger sandbox with separately protected evaluators.

## Evidence and next gates

The private JSON report in the operator home directory contains model/task IDs, source hashes, initial/final evaluator counts, SDK exit, request receipts, known token sums and null complete token totals when usage is missing, final file hashes and overall wall duration. Wall duration includes setup and possible sudo confirmation, not purely inference time. Logs include native tool counts/failures and blocked SDK fetch counts. The transient source workspace is removed; preserve the sanitized report and relevant terminal output before the next run. No raw prompts, keys, responses or generated source are committed by the runner. Interrupted runs may lack a final JSON report; preserve their terminal output and label UNKNOWN.

Current offline suite: 16 unit tests authored (six fixture/evaluator, six relay, four pilot request/response validation); source readback verified, offline execution not independently performed by the reviewing assistant. Operator must run the suite. TypeScript API compatibility, permission behavior and live coding are unverified. The successful prior live arithmetic smoke does not establish this pilot passes.

Next after successful B01: run matched B01 on THINK; then B02/B03, inspect failure types and freeze a broader development suite; establish sandboxed real-repository bug/feature/refactor/test tasks and a protected evaluator; preregister repeated runs, identical budgets and baseline configuration before formal measurement. Keep raw pilot results distinct from subsequent scientific baseline and holdout. No model quality or improvement claims until controlled coding evaluations.
