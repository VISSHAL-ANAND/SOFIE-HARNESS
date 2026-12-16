# Phase 0 — Research and architecture validation

Started: 2026-12-15. Status: IN PROGRESS. Scope: research, isolated experiments and specifications only; no production feature development.

## Work breakdown and gates

| ID | Work | Evidence required | Status |
|---|---|---|---|
| P0.1 | OpenCode source audit | Immutable revision, call graph, extension contracts, licensing, security boundaries, runnable smoke test | Started |
| P0.2 | Kiro capability mapping | All seven required groups mapped to reuse/extend/build; observable acceptance scenarios | Pending |
| P0.3 | Related work | Primary sources, comparison, hypotheses and limitations; no unverified novelty claims | Pending |
| P0.4 | SOFIE model qualification | Authorized endpoint inventory, protocol and capability probes, context limits, quantization, throughput, error and tool-call rates | [Repeated live smoke PASS: CODE 20/20, THINK 20/20; offline 4/4](../../research/phase-0/SOFIE-QUALIFICATION.md); full inventory and advanced qualification pending; [live SDK smoke PASS on both aliases](../../research/phase-0/LIVE-SDK.md), full qualification open |
| P0.5 | Baseline | Pinned unmodified OpenCode, same approved SOFIE models, locked task set and independent tests, repeated measurements | [Restricted coding pilot implemented](../../research/phase-0/CODING-PILOT.md); original offline 16/16 PASS; first live request blocked locally (zero upstream attempts); revised credential-free SDK preflight PASS (18/18 offline, 855/855 evaluator, zero upstream attempts); matched live B01 PASS on CODE and THINK (855/855 each; 6472 vs 4766 reported tokens); matched B02 PASS (42/42) and B03 PASS (99/99) on both aliases; initial pilot complete 6/6 model-task combinations; [SWE-bench Verified evaluator preparation implemented](../../research/phase-0/SWE-BENCH-VERIFIED.md); host PASS; initial gold preflight blocked by old dataset schema; v5-compatible revision corrected; official gold preflight PASS (1/1 resolved, zero model requests); native agent sandbox, gated live generator and independent patch collector implemented; repository preflight 6/6 offline PASS, Docker build blocked on image HEAD mismatch; canonical source and Docker build PASS; nonroot permission corrected; credential-free repository preflight PASS (7/7 offline, 3 local requests, 2 native calls, marker patch and cleanup); official source audit 1758/1828 entries differ, no added/removed; detailed audit PASS (2/2 tests; all 1828 path/blob IDs match, 1758 executable-bit-only differences); reviewed live gate 11/11 tests PASS, first tracked worktree check blocked before inference; raw worktree checks PASS (1828 entries each, zero mismatches), 12/12 tests; first real CODE pilot 12/12 upstream HTTP 200, 73030 tokens, request budget exhausted, incomplete candidate retained; official SWE-bench evaluation RESOLVED (1/1 public exploratory issue, 23.66 s, zero infrastructure failures); THINK matched generation completed (12 attempts, 10 accepted, 48411 known tokens with two missing usage counters, 131.86 s, identical patch hash to CODE); official THINK evaluation RESOLVED (1/1, 22.68 s); matched exploratory pilot closed, 2/2 model-task combinations on one unique public issue; next termination/telemetry prototype and predeclared formal benchmark design; formal baseline gated on P0.4 and stronger sandbox |
| P0.6 | Architecture decision | Plugin vs embedded SDK vs minimal fork tested with executable prototypes; maintenance and security tradeoffs | Pending |
| P0.7 | Master spec | Requirement IDs, analysis, design, task DAG, threat model, acceptance criteria, traceability and review | [Draft authored](../spec/README.md); approval pending P0.1–P0.6 |

Read [P0.1 initial audit](opencode-audit.md), [execution lifecycle](opencode-execution-lifecycle.md), [provider audit](opencode-model-provider-audit.md) and [SDK/plugin audit](opencode-sdk-plugin-audit.md). Current operator-reported SDK result (2026-12-16): 7/7 mock fixture tests and 7/7 SDK smoke checks PASS, including explicit/default inference, clean host reopen and direct tool feedback. Full upstream suite, negative-path tests and production security validation remain outstanding; P0.1 stays open. See the [research runner](../../research/phase-0/README.md). Use this file as the status ledger. Record exact source revision and evidence for every claimed finding. Mark an untested claim as a hypothesis, not PASS.

## Research method

- Inspect upstream source and tests at a pinned release; distinguish source inspection from documentation and executed evidence.
- Prefer extensions where they can satisfy enforceable requirements; fork only where a demonstrated limitation warrants it.
- Compare Kiro behavior from public documentation. Do not assume access to proprietary implementation.
- Benchmark unmodified OpenCode against changes using the identical SOFIE model/version/quantization, task inputs, token and time budgets, tool permissions, environments, and independent evaluator. Separate tuning and holdout tasks. Use repeated paired runs, report variability and failures, and log every attempted run.
- Primary outcome: independently verified task completion. Secondary outcomes: token consumption, wall time, tool failures, recovery, spec coverage and safety violations. Report resource constraints and tradeoffs; set quantitative targets after baseline and before final evaluation.
- No external LLM fallback in runtime or benchmark execution. Any external development assistance must not be confused with SOFIE-only evaluation.

## Phase exit

All seven work items have reviewed evidence; approved model inventory and policy boundaries are known; baseline is reproducible; architecture is justified by tests; master spec covers all seven capability groups; risks and unresolved issues are explicitly documented. Stop before Phase 1 if an essential gate fails. No live keys, private code, or raw sensitive logs in Git.
