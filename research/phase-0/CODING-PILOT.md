# P0.5a — Fixed-model native OpenCode coding pilot

Status: original offline suite 16/16 PASS; first live attempt blocked before inference; corrected local SDK coding preflight PASS (18/18 offline; 855/855 evaluator); first live CODE B01 PASS (855/855); matched THINK B01 PASS (855/855); matched B02 PASS on both aliases (42/42 each); matched B03 PASS on both aliases (99/99 each); initial six live model-task combinations complete. This is a constrained exploratory pilot, not the formal unmodified OpenCode performance baseline. The pinned upstream source is unmodified, but the SDK adapter, constrained tool set, relay and evaluator change the experiment environment. Preserve these settings for any matched comparison. Formal P0.5 remains gated on full qualification, approved deployment identity and a stronger workspace sandbox.

## First run

Run from the SOFIE-HARNESS repository using the existing successfully installed, clean OpenCode v2.5.1 checkout. Use an authorized disposable development environment with no production data. Do not sudo the Python coordinator.

```bash
git pull origin main
python3 research/phase-0/coding_pilot.py --self-test
python3 research/phase-0/coding_pilot.py --preflight
```

The new B01 preflight uses the installed SDK and a deterministic in-process relay response fixture, not a live model. No real credential or upstream API call. It must produce PASS, mode=local_preflight, actual_upstream_attempts=0 and 855/855 independent assertions before attempting live inference. Then run python3 research/phase-0/coding_pilot.py --model sofie-code-0 --task B01 only if authorized quota permits up to eight further requests. The coordinator also runs its offline tests automatically before prompting for authorization and the hidden model key. The SDK runs in the previously validated loopback-only IP namespace, and credentials stay in the outer Python relay. No installation is performed in coding mode. Default checkout: ~/sofie-opencode-v2.5.1; override using --checkout. The SDK timeout is 300 seconds; the upstream socket timeout is 45 seconds per I/O operation, not a total request deadline. The output cap is requested, not independently enforced by the server.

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

Original offline suite: operator reported 16/16 PASS twice (0.008 s and 0.009 s). Revised suite contains 18 tests (six evaluator, seven relay, five pilot); all 18 passed on the operator's machine in 0.010 s. Local revised SDK read/write path passed; broader permission behavior remains unverified; live CODE and THINK B01 evidence is recorded below. Source readback verified. The successful prior live arithmetic smoke does not establish this pilot passes.

Next after successful B01: run matched B01 on THINK; then B02/B03, inspect failure types and freeze a broader development suite; establish sandboxed real-repository bug/feature/refactor/test tasks and a protected evaluator; preregister repeated runs, identical budgets and baseline configuration before formal measurement. Keep raw pilot results distinct from subsequent scientific baseline and holdout. No model quality or improvement claims until controlled coding evaluations.

## First B01 live attempt — 2026-12-16

Operator report timestamp 04:15:00 UTC; model sofie-code-0; pinned upstream and dependencies confirmed, UID 1000 isolation preflight PASS. Relay rejected the first request locally with HTTP 400; upstream attempts 0, successes 0, rejected 1, feedback false, SDK exit 1, tool calls 0, tool failures 0. Three unrelated SDK fetches blocked (destinations unknown). Initial and final independent evaluation both FAIL, 510/855; final limits.py SHA-256 179806591350181cbbb29e2231c4bbb19578cd2308c891b3080c528bbe444245. No live inference was performed, so this is a harness integration blocker, not a model coding attempt or model score. Preserve this attempt; exclude from model performance denominators with explicit reason.

Root cause is not yet established: original relay omitted validation reasons. Source inspection of pinned core tool.ts, session/context.ts and session/model-request.ts confirms action-based tool discovery and a supported context hook for narrowing request definitions while preserving native implementations. Extra advertised tools are a plausible failure mechanism, not an observed fact. Revision 2de9ed1a99d5792f6db5529d3fec936125172a53 explicitly narrows primary context tool definitions to read/edit/write and logs retained names and counts. Revision e090617c0480b622091b07c563d31eb827bc463b adds fixed-label validation reasons and receipts, preserving rejection behavior and avoiding raw exception content. Revision fe6ebdae8f54df415ad53e00f50621e4f47924e4 adds the deterministic B01 preflight with no real upstream call, separate mode and actual_upstream_attempts fields. It exercises the native read/write loop and evaluator, not live model behavior. No task, oracle, file permission or request budget relaxation. Do not compare revised pilot measurements to older configurations as identical. Verify preflight before further live requests.

## Corrected B01 local preflight — 2026-12-16

Operator-reported terminal output, manifest UTC 04:18:00, repository revision c331673. Bun 1.4.4, Python 3.14.4, pinned upstream d98c6c183c72d0f9aa66108721b2a27c04936df2. Offline tests 18/18 PASS in 0.010 s. Isolation preflight PASS UID 1000; existing dependencies reused. Three catalog traces each showed originalCount=4, retained edit/read/write, removedCount=1. The name of the removed tool is not recorded. Three local fixture requests completed, no rejections, tool feedback seen. SDK COMPLETED, exit 0, two tool calls, zero tool failures, three blocked fetches (destinations unknown). Actual upstream attempts=0. Initial evaluator 510/855 FAIL; final 855/855 PASS. Final limits.py SHA-256 de031298cf324520768035ab6bf832f2a25c4a753d82ef2c4e25f86b0e4a51bc. Overall wall duration 3330.34 ms. Local fixture request durations 0.53, 0.48, 0.44 ms are not model performance measurements. No real API usage or model-generated solution. All original acceptance conditions retained.

Source hashes in receipt: coding_pilot.py 5035c30eba3495a41e0c38493dd7389863d57b725a83f39d797977f087a282a2; coding_pilot_probe.ts 36e67b6847fc041bb1005fa7d6b4b42aedbbfcbd6af492c3e25c380baaaa8bb5; coding_fixtures.py b7829f614dbf9ca2b58db17cfc63a9841faefdb4804d4b796ac64fef01ff6a08; live_sdk_relay.py 7cd940341ba4545d32beecf6992e863d2ce94894926267f8f38a6a1066c7aa47; run-sdk-probe.sh c35fdf0b8572091bf94d7edb63398d73fa2da49807942cfde249f693091889fa.

Conclusion: local preflight gate satisfied. The extra advertised tool is now observed in the revised request path before filtering, supporting the previous diagnosis; exact original failure reason remains unrecorded. Next: authorized live B01 with CODE, unchanged configuration and criteria, at most eight upstream attempts. Do not run additional live tasks until reviewed. This result is not a SOFIE coding score or formal baseline.

## First successful live B01 — SOFIE CODE — 2026-12-16

Operator-reported terminal evidence, manifest 04:19:30 UTC; repository revision cd6e89e. Pinned upstream d98c6c183c72d0f9aa66108721b2a27c04936df2, Bun 1.4.4, Python 3.14.4. All 18 offline tests passed (0.010 s); UID 1000 network isolation preflight passed. Source hashes match the successful local preflight as reported by the operator. Exact deployment revision and quantization remain unknown.

| Request | Prompt tokens | Completion tokens | Total tokens | Upstream elapsed ms |
|---|---:|---:|---:|---:|
| 1 | 1424 | 35 | 1459 | 767.60 |
| 2 | 1501 | 67 | 1568 | 1045.71 |
| 3 | 1586 | 36 | 1622 | 746.68 |
| 4 | 1667 | 156 | 1823 | 1996.75 |
| Total | 6178 | 294 | 6472 | 4556.74 |

Initial evaluator 510/855 FAIL; final 855/855 PASS. Actual upstream attempts 4/8, successful 4/4, rejected 0, feedback seen true, SDK exit 0. Three native tool calls and zero tool failures; three blocked SDK fetches, destinations unknown. All four requests returned the requested alias and usage. End-to-end wall duration 8009.51 ms (includes setup). Final limits.py SHA-256 04849c138beb1802b4bac6e677968ed524537c0d43e16e6eb1ef02eb622ad095; source content not retained in the supplied report. Every primary request narrowed four advertised tools to edit/read/write. No independent assistant rerun.

This is one successful live synthetic bug-fix task under the restricted pilot configuration, not 855 independent coding tasks or a formal performance baseline. The initial zero-request integration failure remains recorded separately. Input tokens represent 95.46% of provider-reported total; prompt tokens increased from 1424 to 1667 across requests. Investigate repeated context, tool schemas and system instructions through controlled ablations; no attribution of exact overhead, cache behavior, or measured improvement is yet supported. The final solution hash differs from the deterministic preflight reference; evaluation, not hash equality, determines correctness. No raw solution or credentials committed.

The matched THINK B01 result is recorded below. Next, extend the exploratory task coverage with B02/B03. Formal baseline, stronger sandbox, full model qualification and held-out evaluation remain open.

## Matched live B01 — SOFIE THINK — 2026-12-16

Operator-reported terminal evidence, manifest 04:20:45 UTC, repository revision db7d361. All five reported source hashes identical to the successful CODE B01 and local preflight. Pinned OpenCode, Bun 1.4.4, Python 3.14.4, network isolation UID 1000, and offline 18/18 PASS (0.009 s). Exact deployment revision and quantization unknown.

| Request | Prompt tokens | Completion tokens | Total tokens | Upstream elapsed ms |
|---|---:|---:|---:|---:|
| 1 | 1456 | 26 | 1482 | 849.07 |
| 2 | 1524 | 76 | 1600 | 1342.66 |
| 3 | 1618 | 66 | 1684 | 1212.41 |
| Total | 4598 | 168 | 4766 | 3404.14 |

Initial evaluator 510/855 FAIL; final 855/855 PASS. Actual upstream attempts 3/8, successful 3/3, rejected 0, feedback seen, SDK exit 0. Two native tool calls, zero tool failures, three blocked SDK fetches (destinations unknown). Each primary request narrowed four advertised tools to edit/read/write; all returned model aliases matched and usage was present. Overall elapsed 6311.49 ms, including setup. Final limits.py SHA-256 92712716ad57b7dbdd97566faf64dda7597f5a18baa297d3168bf6fc9cd9b199. Raw generated source not retained in supplied report. No independent assistant rerun.

### Matched descriptive comparison

| Metric | CODE | THINK |
|---|---:|---:|
| Verified task outcome | PASS | PASS |
| Input tokens | 6178 | 4598 |
| Output tokens | 294 | 168 |
| Total reported tokens | 6472 | 4766 |
| Overall elapsed ms | 8009.51 | 6311.49 |
| Upstream elapsed sum ms | 4556.74 | 3404.14 |
| Requests | 4 | 3 |
| Tool calls | 3 | 2 |
| Tool failures | 0 | 0 |

Relative to CODE, THINK consumed 26.36% fewer reported total tokens, 21.20% less overall wall time and 25% fewer API requests on this one matched task. The 855 vectors per solution are not independent tasks. The two models ran sequentially, not randomized; serving load and tokenizer/deployment identities are not controlled. Differences cannot establish inherent model superiority or predict other tasks. This suggests measuring task-specific model efficiency instead of routing by model name. It is not a harness improvement measurement.

Next: run B02 on both models with unchanged runner and fresh workspaces, subject to authorized quota, then review before B03. Each run has at most eight upstream requests; no additional repetitions merely to confirm B01 plumbing. Formal baseline, full qualification and stronger sandbox remain open.

## Matched live B02 — feature implementation — 2026-12-16

Operator-reported terminal evidence at repository revision ec41755; CODE manifest 04:21:58 UTC, THINK 04:22:13 UTC. All five reported source hashes match B01. Pinned upstream, Bun 1.4.4, Python 3.14.4, UID 1000 isolation preflight confirmed; 18/18 offline tests passed in each invocation. Initial evaluator 0/42 FAIL and final 42/42 PASS for each. Both SDK exits 0, three upstream attempts and successes each, two native tool calls each, zero tool failures and relay rejections, tool feedback seen, three blocked SDK fetches each (destinations unknown). Model aliases matched and all requests reported usage. Deployment identity and quantization remain unknown.

| Model | Request | Prompt tokens | Completion tokens | Total tokens | Upstream ms |
|---|---:|---:|---:|---:|---:|
| CODE | 1 | 1426 | 37 | 1463 | 897.58 |
| CODE | 2 | 1501 | 171 | 1672 | 2516.83 |
| CODE | 3 | 1690 | 219 | 1909 | 3128.65 |
| THINK | 1 | 1462 | 178 | 1640 | 2244.37 |
| THINK | 2 | 1678 | 83 | 1761 | 1230.82 |
| THINK | 3 | 1779 | 211 | 1990 | 2556.05 |

CODE totals: prompt 4617, completion 427, reported total 5044; upstream elapsed sum 6543.06 ms; overall elapsed 9670.60 ms. THINK totals: prompt 4919, completion 472, reported total 5391; upstream elapsed sum 6031.24 ms; overall elapsed 9255.64 ms. Both final shipping.py SHA-256 values equal 27a47a49a401236d323691d034d8e428424055852475685a33b465e7689821b3, consistent with byte-identical output; source itself not supplied. No independent assistant rerun.

### Cumulative exploratory B01–B02 comparison

| Metric | CODE | THINK |
|---|---:|---:|
| Verified tasks | 2/2 | 2/2 |
| Assertion vectors passed | 897/897 | 897/897 |
| Reported total tokens | 11516 | 10157 |
| Overall elapsed ms | 17680.11 | 15567.13 |
| Requests | 7 | 6 |
| Tool calls | 5 | 4 |
| Tool failures | 0 | 0 |

THINK used 11.80% fewer reported tokens across two tasks, but CODE used fewer on B02 (5044 vs 5391). This is exploratory descriptive evidence, not a statistically supported routing policy. Two tasks per model, sequential order, unknown server load and exact deployment identity; assertion vectors are not independent engineering tasks. The blocked initial B01 integration attempt remains documented separately. Next: B03 on both aliases with identical runner and budgets, subject to authorized quota. No formal baseline or harness improvement claim.

## Matched live B03 — multi-file editing — 2026-12-16

Operator-reported terminal evidence, repository revision a014a00; CODE manifest 04:25:00 UTC, THINK 04:25:17 UTC. All five reported source hashes match B01/B02. Pinned upstream d98c6c183c72d0f9aa66108721b2a27c04936df2, Bun 1.4.4, Python 3.14.4, UID 1000 isolation preflight PASS. Offline 18/18 PASS in both invocations (0.013 s and 0.009 s). Initial evaluator 34/99 FAIL; final 99/99 PASS for both. Each run: SDK exit 0, three successful upstream requests, zero relay rejections, feedback seen, four native tool calls, zero tool failures, three blocked SDK fetches (destinations unknown). All responses matched the selected alias and reported usage.

| Model | Request | Prompt tokens | Completion tokens | Total tokens | Upstream ms |
|---|---:|---:|---:|---:|---:|
| CODE | 1 | 1446 | 59 | 1505 | 1225.55 |
| CODE | 2 | 1574 | 139 | 1713 | 2142.81 |
| CODE | 3 | 1744 | 93 | 1837 | 1585.82 |
| THINK | 1 | 1476 | 75 | 1551 | 1340.67 |
| THINK | 2 | 1620 | 139 | 1759 | 2149.87 |
| THINK | 3 | 1790 | 128 | 1918 | 2120.88 |

CODE totals: 4764 prompt, 291 completion, 5055 total tokens, 4954.18 ms summed upstream, 8428.18 ms overall. THINK totals: 4886 prompt, 342 completion, 5228 total tokens, 5611.42 ms summed upstream, 8609.84 ms overall. Both generated pricing.py SHA-256 942394261d1ab761831c7aa44336c410e64f3a7535ed296046093c111f5fa464 and rewards.py SHA-256 49aad7988665d69b49141182a79dbaced289a2a6bcb8f98c2ee348e2191b6ff5, consistent with byte-identical files. No generated source or credentials supplied/committed. No independent assistant rerun.

## Initial pilot suite — completed

| Task | CODE outcome | THINK outcome | CODE tokens | THINK tokens | CODE wall ms | THINK wall ms |
|---|---|---|---:|---:|---:|---:|
| B01 | PASS 855/855 | PASS 855/855 | 6472 | 4766 | 8009.51 | 6311.49 |
| B02 | PASS 42/42 | PASS 42/42 | 5044 | 5391 | 9670.60 | 9255.64 |
| B03 | PASS 99/99 | PASS 99/99 | 5055 | 5228 | 8428.18 | 8609.84 |
| Total | 3/3 tasks | 3/3 tasks | 16571 | 15385 | 26108.29 | 24176.97 |

Per-model evaluator vectors: 996/996. Total model-task combinations: 6/6 successful after correction; one earlier zero-upstream integration failure retained separately. CODE: 15559 prompt and 1012 completion tokens, 10 successful requests, 9 tool calls. THINK: 14403 prompt and 982 completion tokens, 9 successful requests, 8 tool calls. No tool failures or relay rejections in six successful runs. Aggregate: 31956 reported tokens, 19 actual upstream requests, 17 tool calls, 50285.26 ms summed overall durations. THINK used 7.16% fewer reported tokens and 7.40% less overall wall time than CODE on this specific suite; CODE used fewer tokens on B02 and B03. These comparisons are descriptive only: three synthetic tasks, one observation per model-task pair, sequential execution, unknown underlying model revisions/quantization/tokenizer and server load. All 996 assertion vectors per model are checks within three tasks, not independent engineering tasks. No claim of general model superiority, production safety, or harness speedup.

### Next research gate

Stop spending quota on the identical elementary tasks. Prepare a separate repository-level pilot with protected independent tests and stronger filesystem/process/network isolation; verify the isolation and deterministic end-to-end evaluation without live inference before enabling shell or generated-code execution. Include cross-module bugs, regressions, refactors and test-driven changes. Freeze task revisions, test/evaluator versions, tool policy, budgets and repetition plan; resolve institution model deployment identity and remaining capability qualification before formal baseline. Keep this completed constrained pilot distinct from formal unmodified OpenCode evaluation. No implementation of adaptive optimization approved by these data alone.
