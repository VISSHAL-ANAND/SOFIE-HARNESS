# SOFIE Execution Control Engine — experiment EC-01

Status: PASS for EC-01 deterministic acceptance (operator-reported 2026-12-16). Research prototype only.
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

## EC-01 operator acceptance — PASS

Revision 55beeb7, 2026-12-16. Nine offline tests PASS (0.506 s). Host PASS, canonical tracked worktree 1828/1828 with zero mismatches. Same immutable agent image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785.

| Metric | Normal | Budget stop |
|---|---:|---:|
| Run ID | control-mock-65eaef967b584f149df8b28e0ae7ad86 | control-mock-d23cc06806c34e1bb659de3554a8cbd9 |
| Accepted local fixture calls | 3 | 2 |
| Denied continuations | 0 | 1 |
| Settled / in flight | 3 / 0 | 2 / 0 |
| SDK exit | 0 | 143 |
| Worker elapsed ms | 4690.63 | 4623.43 |
| Collection elapsed ms | 2153.66 | 2278.10 |
| Total elapsed ms | 7358.04 | 7423.43 |
| Execution status | COMPLETED | BUDGET_STOPPED |
| Official correctness | UNKNOWN | UNKNOWN |
| Marker patch verified / container removed | yes / yes | yes / yes |

Both patch SHA-256 values 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273, equal to historical preflight marker. Summary PASS, same_marker_patch true, zero real upstream attempts. Source SHA-256: execution_control_probe.py a10f0ca8c34841a8bdd968c9dbeb9eed8758812d74795db29999c0755d41b06e; execution_control.py 6f7a629bfbab7bd69878df6a21fc2af25f099dd7ceb0dcf4888ea59773f19870. Fixture usage absent (correctly null complete totals); offline socket rejection test demonstrates reported usage retention. EC-01-A through I pass in the stated deterministic scope. Stop was external SIGTERM, not cooperative cancellation. No runtime improvement claim: budgets differ, only one fixture run each and no matched live intervention. No new SOFIE capability or SWE-bench score.

## EC-02 next experiment

Added tool_recovery_probe.py at b143e7b65c08cca3c6634753241db8984de909f0. Five offline test methods, including eight invalid-policy subcases checked against the unchanged original validator, bounded diagnostic labels without raw argument values, valid calls, and feedback identity/marker checks. The diagnostic function is explanatory and not an authority to allow calls; the native relay still enforces the frozen validator. A four-request deterministic native fixture first attempts a deliberately missing file under /testbed, requires the actual missing-file error and matching tool-call identity, then executes the existing harmless test/marker command, reads the marker, and completes. Acceptance: four accepted local responses, exactly three native tool calls with one intentional failure, no denied continuation, correct failure feedback and marker feedback, same original marker patch hash, SDK exit 0, cleanup and zero real requests. No automatic repair of rejected provider tool arguments or live model recovery demonstrated. New tests not executed by assistant; exact GitHub readback only. Existing EC-01 and baseline files unchanged.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/tool_recovery_probe.py
```
No rebuild or API key. The fixed feedback identity/string contract may expose an SDK serialization discrepancy; any mismatch must be investigated rather than loosening the policy. Context optimization remains a separate intervention.

## EC-02 operator acceptance — PASS

Revision 8ac0d22, 2026-12-16. Five offline tests PASS (0.001 s); native run tool-recovery-mock-d61cea74d556445cb9862395a366ec4f PASS. Immutable image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785; raw worktree 1828 entries, zero mismatches. Four accepted local requests, three native calls, one deliberate tool.execution failure, zero denied, zero transport errors and zero actual upstream requests. Error feedback and recovered marker feedback both true. SDK exit 0, completed, container removed, patch SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273 identical to original preflight. Elapsed 7212.24 ms. Source tool_recovery_probe.py SHA-256 de8ad75dbf1901ffc484dc5c20f1bbe642c10621f24ca723f5c6e4e5678d93fb. Fixture usage null; no real token measurement. Controlled recovery verified, not autonomous model recovery or repair of malformed provider output. Baseline unchanged.

## EC-03 — conservative context projection experiment

Status PASS in deterministic acceptance (operator-reported 2026-12-16). context_projection.py (ab77cde, ebd5ffc) and context_projection_probe.py (3a333c7). Pinned native read.ts formats successful text pages with a Read file header and numbered lines. Project only duplicate plain-text read outputs of at least 512 UTF-8 bytes, identical tool argument strings and exact output text within a read epoch. Replace later copy with a compact reference to the earlier full tool result and its SHA-256. Preserve original SDK history, all message roles, tool-call IDs, instructions, other output, and at least one full anchor. No cross-mutation or instruction deduplication, mixed tool batches excluded, unknown/missing/duplicate call identities fail closed, errors/small/media outputs unchanged. No claim of semantic equivalence for model cognition. Hash/reference is not a security boundary.

Eight offline tests cover exact reduction, no mutation, distinct args/content, instruction and mutation barriers, error/small/media exclusion, invalid identities, text-part shape and anchors, mixed batch exclusion. Native paired local fixtures use the same frozen worker, five-request cap, same prompt and predetermined actions: two reads of the same SymPy source page, existing test/marker shell action, marker read, final response. Both must return identical marker patch, four native calls, zero failures, five accepted local responses and zero denied, SDK exit 0, cleanup. Fixture verifies original read outputs identical and projected second read references the retained first full result. No new live call; transformed body consumed by deterministic local fixture only. Per-request canonical serialized JSON sizes are recorded, with projected bytes compared to the same request before projection. These are byte measurements, not model tokens, actual network byte counts or proven live accuracy. The original fixture acts as control. If no exact duplicate, no reduction or message mismatch, report failure rather than altering inputs. No model context limits or prompt caching measured. New code verified via GitHub exact readback only.

Run on existing disposable operator host:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/context_projection_probe.py
```
No key or rebuild. Acceptance requires context_projection_summary PASS, positive saved bytes and identical marker patch. Live contextual equivalence and actual token savings remain experimental questions; formal diverse task baseline still pending.

## EC-03 operator acceptance — PASS

Revision 9c99875, 2026-12-16. Eight offline tests PASS (0.001 s); host and canonical worktree audit PASS (1828 tracked entries, zero mismatches). Original run context-mock-c03d05684e2e42d88eaef4ac06c51ac1 and projected run context-mock-8b77303400794d4f8f7b87cad77271ae both PASS on immutable image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785. Both five accepted local requests, four native calls, zero tool failures, zero denied, zero transport errors, SDK exit 0, correct duplicate and marker feedback, container removed. Both patch hashes equal historical marker SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273.

| Request | Projected run before bytes | After bytes | Saved bytes |
|---|---:|---:|---:|
| 1 | 9239 | 9239 | 0 |
| 2 | 11450 | 11450 | 0 |
| 3 | 13661 | 11904 | 1757 |
| 4 | 14523 | 12766 | 1757 |
| 5 | 14829 | 13072 | 1757 |
| Total | 63702 | 58431 | 5271 |

Reduction 8.27% in canonical serialized fixture request size, compared to the same projected run's original requests. Original control total 63704 bytes; do not calculate the treatment reduction from the other run because request histories differ by two bytes. Original elapsed 7443.01 ms, projected elapsed 7543.45 ms; no speed benefit demonstrated. Actual upstream attempts 0, provider usage absent. No claim of token savings or live model comprehension. Source SHA-256 context_projection.py dfeea3e4d9179d763278e65bc4c7f518f8e68cb2b8fdbeae197572465e020c36; context_projection_probe.py d689bb1c4fcf89b38c55a0651f23bd80d9bf63a2445782e10b96ab9bac7854f1. Summary PASS. Tested exact duplicate removal, not general context compression.

## EC-04 — independent correctness evidence and negative control

Status PASS for stated acceptance (operator-reported 2026-12-16). correctness_verifier.py at 5fb3215739fe523244e9195967a24fe13d97d3b7. Six offline test methods cover resolved/unresolved, missing and inconsistent fields, infrastructure/ambiguous/error/empty-patch cases, and prediction identity. Pinned official SWE-bench v5.0.1 reporting.py schema inspected: summary schema_version 2, submitted/completed/resolve and failure IDs/counts. The strict verifier does not rely on process exit or self-reported agent success. On operator's private state, bind both historical generation receipts, raw candidate patch hashes, original predictions, actual grader input predictions and report files to exact known run IDs, model/task/dataset identities and previously reported prediction hashes. Both must agree with RESOLVED official reports despite INCOMPLETE_PATCH generation status. Emit hashes and status only, no reference patch or test contents.

Then execute a real negative control with the known historical harmless marker-only patch, using official evaluator and a separate control name (not a SOFIE prediction) and fresh run directory. Require a completed, unambiguous UNRESOLVED result with no infrastructure/ambiguous/empty/error status, evaluator exit zero and unchanged official image ID before/after. A resolved or unknown result blocks acceptance. No model requests or API key. The control uses the same pinned public issue and evaluator; no change to original predictions, receipts, or baseline runner. This is a discriminative evaluator smoke test, not general formal verification. Historical image digest was not recorded at grading time, and private evidence files are not signed; checking their consistency is not independent historical rerunning or cryptographic attestation. Negative control image check is current and explicit. Use only the approved disposable research host; official tests execute code in containers.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/correctness_verifier.py
```
Six offline tests plus two historical evidence bindings plus one actual official negative-control evaluation. PASS requires all. No new model inference or rebuild. Source exact readback verified; assistant has not executed runtime tests.

## EC-04 operator acceptance — PASS

Revision 40b6b94, 2026-12-16. Six offline tests PASS (0.001 s); host PASS. Historical generation/evaluation pairs both verified locally: generation status INCOMPLETE_PATCH, correctness RESOLVED, original candidate SHA-256 fb98920b3f5e8182ebf169b56ec64eb1e564d8b4132a4ceff1400c68e4833472. Original and grader-input prediction hashes match for each model (CODE e1299550cebc666b3364a28d86c0cb57d0ee40b88d6ee08f063ac39f41b9081b; THINK 72a1d455116f7342fd76c616f4a681ce487c1c72e5912dda5aaec568e9f5a7e4). Both official summary hashes 21ce17ca478679292a6bbd9d1c6aaf29b5f2efdd80e9d5a6bd153514c3dd55f5 (same summary content, distinct run identities).

Negative control run ec04-correctness-afa6856e389c477d9bfc010d812eafad: evaluator exit 0, 19.50 s, one submitted/completed/unresolved, zero resolved, infrastructure/ambiguous/empty/error/incomplete cases and unstopped containers. Retained image count one. Marker-only patch hash 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273; prediction hash 9f03328a0bcd5b37b827b4759e42163500f9ed9f48ca599015a55fb9c8a587ce; report hash 931f25d8568b8d07ff6e73670cee271212b7635420931d5aa46205106ff4585b. Official immutable image ID before and after sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0. Zero actual upstream/model requests. EC-04 receipt PASS, source SHA-256 7aff5d5b5751648da4a87b76c4dfe47a604a5b54040ef2d9487bd00266b49d56. Nine checks passed (six offline methods, two historical bindings, one negative control). Evidence supports discrimination on this issue, not formal proof or general correctness. Operator-reported execution; historical unsigned evidence consistency is not independent rerun or signed attestation.

## EC-05 — capability and budget-aware routing admission

Status PASS in deterministic acceptance (operator-reported 2026-12-16). model_routing.py (a34f5b4) and model_routing_probe.py (4b6e870). The policy is deliberately fixture-only: rejects live scope, restricts aliases to the two authorized pilot names, requires explicit task allowlist and capability requirements, known sufficient context capacity and request allowance, available/enabled status and matching evidence scope. A pinned benchmark model never falls back. For an unpinned task, select only among eligible profiles, by declared preference, remaining request headroom and stable alias tie-break. No performance-derived ranking, no inference-based routing, no mid-session switch, no outside model. Atomic fixture allocator reserves whole-task request allowances under lock; no automatic refund, no production provider quota reservation.

Nine offline tests cover preference, pinned isolation, constrained fallback, unknown facts fail closed, allowlist/missing profiles, invalid policy, deterministic tie-break, concurrent reservations and duplicate reservation. Concurrent test admits eight of sixteen 3-request tasks against two synthetic 12-request allowances (24 total), without oversubscription. Native scenarios: pinned CODE and unpinned fallback to THINK when preferred CODE has only two synthetic requests remaining, each executing the frozen three-request local EC-01 fixture. Two additional scenarios (pinned insufficient budget; both context limits unknown) must block without starting a worker. All four decisions must match expectations; both workers must complete with identical historical marker patch, three accepted local calls, cleanup and zero actual upstream requests. Synthetic context capacity 8192 and task requirement 4096 are test data, NOT measured model limits or college quotas. No new image or model request. The profile registry is not connected to actual provider inventory; no evidence for task-specific model superiority and no production routing approval. Future live benchmarks must pin model and disable fallback unless routing itself is the independently controlled treatment.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/model_routing_probe.py
```
No rebuild or API key. Acceptance requires model_routing_summary PASS. Source readback verified, no assistant-run tests. EC-06 must design a predeclared multi-task benchmark and staged integrated experiments; no performance gain may be claimed from these fixtures.

## EC-05 operator acceptance — PASS

Revision a5ea6e4, 2026-12-16. Nine offline tests PASS (0.004 s); host and raw worktree audit PASS (1828 entries, zero mismatches). Routing run routing-mock-2ca729affe894a7ca884c5502e16b1b5 PASS: pinned CODE selected; unpinned task selects THINK when CODE has insufficient synthetic request allowance; pinned insufficient CODE and both unknown context limits block without starting workers. Both native local fixtures completed (control-mock-6b48297b76614489ab523383b118dcf7 and control-mock-16267aa16f414d1abe89cd6288fbc596), each 3 accepted requests, 2 tools, zero tool failures/denials, SDK exit 0, cleanup true, same marker patch SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273. Worker elapsed 7576.44 and 7108.45 ms, total 11654.81 and 11522.66 ms. Zero actual upstream attempts. Source hashes model_routing.py db678ee96d7f482d3f5ef141a400cb3fec35c42ad802c71ea4771e8bb69f5726; model_routing_probe.py ce72cf7f1cfc27434e6af1f3adb6e42abc827fd7f04618a155706f94c367bdd5. Thirteen checks: nine offline methods and four scenarios (two native, two blocked). No actual context capacity, provider quota or ranking demonstrated.

## EC-06 — integration and comparative experiment

Integrated local runner implemented at 2588081d22d817f2ad4c8c875081200d7b2c6762; [comparative protocol](COMPARATIVE-BENCHMARK.md) at ecf599fd443f2e7553ab205071d9c02e189800f6. Five offline tests and three native integrated fixtures pending operator execution. Original vs projected context within identical controller/6-request cap, and separate 5-request budget-stop boundary. Same intentional missing-file error, exact duplicate source reads, marker generation and independent patch hash, pinned synthetic routing. No new model calls. No changes to baseline or previously accepted modules. EC-06a acceptance does not establish EC-06b live performance or close Phase 0. Proposed benchmark 12 tasks, 2 arms, 2 models, 2 repetitions, 96 generation runs; exact task manifest, model deployment inventory, stock baseline, multi-task pipeline, isolation and quotas remain gated. Source readback verified, runtime not yet executed by assistant.

## EC-06a acceptance and EC-06b next gate

Operator revision c549809: five offline tests and all three integrated native fixtures PASS; one blocked continuation in stopped arm, identical marker patches and cleanup, zero real inference. Projected full-budget run saves 5271/75235 serialized bytes (7.01%); stopped arm saves 3514/59959 bytes (5.86%), not directly comparable because request budgets differ. See COMPARATIVE-BENCHMARK.md for run IDs, detailed results and next candidate manifest planner. EC-01 through EC-05 plus EC-06a deterministic acceptance complete, not production readiness or formal baseline. EC-06b.1 benchmark_plan.py implemented, seven offline tests and candidate generation pending. No live comparison authorization.
