# SOFIE Execution Control Engine — experiment EC-01

Status: IMPLEMENTED, NOT YET EXECUTED. Research prototype only.
Historical baseline is frozen at the two operator-reported resolved runs documented in SWE-BENCH-VERIFIED.md. Do not modify or replace their measurements.

## Motivation and scope

Both real-repository pilots produced the same independently resolved patch but stopped with INCOMPLETE_PATCH. Combined 24 actual upstream attempts, 20 local post-budget rejections, five native tool failures, and two responses with missing recorded usage. CODE consumed 73030 reported tokens, of which 93.75% were prompt tokens. These are observations from one public issue, not representative rates or causal proof.

EC-01 isolates two changes: request-budget supervision and usage/finish/tool-name telemetry. No prompt compression, model routing, tool repair, or extra live inference. All future live comparisons require approved model identity, a frozen task set, identical budgets and independent grading. This experiment does not approve Phase 1.

## Design

- execution_control.py: lock-protected request reservation and settlement, bounded metadata parser, terminal event on the first valid request beyond the request cap, independently represented execution and correctness statuses.
- execution_control_probe.py: new local-only Unix socket relay. Reuses the frozen repository request/response validators and the deterministic native SDK fixture. Never constructs a real network opener or accepts a live key. Records provider-shaped usage before rejecting a response, when identity and bounded metadata parsing permit it. Missing counters remain null, never zero.
- Supervisory Docker stop: on the terminal event, the host stops the worker while preserving its filesystem; a separate pristine collector exports the patch. The experiment observes the actual number of blocked continuation requests. This is bounded external termination, NOT a demonstrated cooperative SDK cancellation or resumable checkpoint. In-flight settlements remain accounted for; simultaneous tool/worker shutdown safety beyond this serial fixture remains open.
- Metadata includes fixed finish-reason labels, approved tool names, count of unrecognized names, usage, transport/validation outcomes, and per-request elapsed time. No raw prompts, completion text, tool arguments, keys or unrestricted error messages are logged.
- The request cap is atomic, not a total token budget; a provider may report unknown usage. The output cap and request/path constraints remain the original baseline constraints. No expanded permissions or new host mounts.

## Acceptance criteria

| ID | Test | Required evidence |
|---|---|---|
| EC-01-A | Concurrent reservations | Exactly 12 admitted among 64 attempts; no overrun |
| EC-01-B | Boundary and settlement | Last admitted request may finish normally; first extra request signals stop; duplicate settlement rejected |
| EC-01-C | Response telemetry | Usage from a rejected, identity-matching response retained; missing counters remain null; fragmented SSE tool name reconstructed; private arguments not logged |
| EC-01-D | Actual local socket | Invalid shell background argument blocked (502), reported usage preserved; next over-budget call returns 429 with no extra reservation |
| EC-01-E | Native normal fixture | 3 admitted/accepted local calls, 0 denied, SDK completed, marker-only patch and cleanup |
| EC-01-F | Native budget-stop fixture | 2 admitted/accepted local calls, exactly 1 denied continuation, supervisor stops worker, marker-only patch and cleanup |
| EC-01-G | Candidate preservation | Normal and stopped patches both match the historical preflight marker patch SHA-256 |
| EC-01-H | Independent statuses | A stopped run is not automatically unresolved; no official correctness claim from a mock fixture |
| EC-01-I | Zero live calls | No SOFIE key, no external model requests; verified immutable worker image and existing source proof retained |

Nine offline tests are authored. Both Docker fixtures are required to pass for EC-01 acceptance. Tests and runs have not yet been executed by the assistant. The local operator must supply actual receipts; exact GitHub readback is only source verification.

## Run

From SOFIE-HARNESS root on the same authorized disposable Ubuntu host:

```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/execution_control_probe.py
```


No rebuild or key. Requires the original successful repository preflight, detailed source audit and immutable local images. The script runs the nine offline tests first, verifies existing image/source bindings and canonical worktree, then runs the normal and budget-stop fixtures. Private receipts and marker patches are written into the existing private state/runs/control-mock-* directories. Terminal summary execution_control_summary must be PASS with same_marker_patch true, actual_upstream_attempts 0.

For offline tests only, use the same command with --self-test.

## Open issues and next gate

- External stop is not cooperative cancellation: inspect pinned OpenCode interrupt/cancel and retry semantics before a production solution. Preserve partial state; distinguish budget stop, timeout, transport failure and correctness.
- No true timing breakdown of individual tools yet: request elapsed sum, worker elapsed, collection elapsed and overall time are recorded separately; these overlap and do not identify tool time without more instrumentation.
- Telemetry records approved tool names requested, not proven tool executions. Error reason remains bounded validator label; per-tool native error attribution and safe recovery remain separate future work.
- No context optimization or model routing in EC-01; avoid confounding experimental changes.
- No formal baseline, no performance claim, no new live tasks yet. After EC-01 passes, design a matched control/intervention experiment on a predeclared set with separate tuning and holdout, including failed/ambiguous runs. Complete capability mapping, related work, model inventory and architecture decision.
