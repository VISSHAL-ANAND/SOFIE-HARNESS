# SOFIE — Delivery roadmap and task dependency plan

Version 0.1.0-draft | 2026-12-15 | Status: proposed.
This is a gated work breakdown, not a promise of schedule or completion. Phase 0 research is underway. All production work remains pending. The mandatory seven capability groups are release requirements, not optional stretch goals. See [requirements](requirements.md), [design](design.md), [verification](verification.md).

## 1. Development rules

One task owns a scoped deliverable, named requirement IDs, dependencies and an independent acceptance receipt. Before coding: identify approved spec revision, authorized workspace, test plan and budget. During coding: use small commits, review upstream impact, record failures and decisions. After coding: run relevant unit/integration/negative checks, inspect diff, update traceability and record evidence; never mark a failed/unknown task verified. Parallelize independent work only; use isolated branches/worktrees and merge review. A blocked prerequisite blocks dependent tasks. Security and correctness gates cannot be overridden by a model or a schedule.

Task states: PENDING, READY, RUNNING, VERIFYING, VERIFIED, FAILED, BLOCKED, PAUSED, CANCELLED, STALE, RECOVERY_REQUIRED. Below, status is pending unless a research observation is expressly recorded. A phase gate requires its listed tasks and reviewed evidence, not merely generated code.

## 2. Phase 0 — Research and architecture validation

| Task | Deliverable | Depends on | Exit evidence |
|---|---|---|---|
| P0.1 | Pinned OpenCode source audit: lifecycle, providers, context, tools, SDK/plugin contracts, policy, persistence, license; execute SDK/HTTP mock probes and upstream smoke tests | — | Source-linked audit and actual runtime receipts; distinguish fixture tests from full integration |
| P0.2 | Detailed Kiro capability gap matrix for all seven groups, publicly documented behavior and acceptance scenarios | — | Reviewed reuse/extend/build mapping; no unsupported parity claim |
| P0.3 | Literature and related-harness review: Kiro, OpenCode, Freehand, Gas Town/Gas City, SWE-agent, OpenHands, Aider, Spec Kit and relevant papers | — | Primary-source references, comparable methods, research hypotheses, limitations; no novelty assertion without review |
| P0.4 | SOFIE deployment qualification per model/quantization (Q01–Q09) | Approved institutional details and access; P0.1 mock readiness | Actual protocol, token/context/tool/error measurements, authorized catalog |
| P0.5 | Unmodified OpenCode baseline, fixed tasks/evaluators/budgets, repeated runs | P0.1, P0.4 | RES-01/05 evidence, baseline distributions, all attempts |
| P0.6 | Compare plugin-only, embedded SDK and minimal patch/fork; prototype enforcement, state and restart | P0.1–P0.5 | ADR supported by executable tests and maintenance assessment |
| P0.7 | Review this master spec, resolve open questions, approve targets and implementation contracts | P0.1–P0.6 | Versioned approved spec/design/tasks/verification, reviewed threat model and traceability |

P0.2 and P0.3 can proceed while setup/qualification is blocked. P0.4 may proceed on a separate authorized endpoint-probe track before P0.1 fully closes; OpenCode-specific qualification requires runtime readiness. Current actual status: P0.1 ongoing; seven standalone mock tests previously reported passed, Linux operator confirmed Bun 1.4.4, isolated preflight UID 1000 and exact upstream checkout; dependency installation recovered and all seven SDK smoke checks passed on 2026-12-16 (operator-reported). Remaining audit and negative tests open. P0.7 draft authored, approval pending. No production implementation or live inference verified.

Gate G0: approved P0.1–P0.7 evidence; no unresolved critical feasibility/security questions. Do not treat the draft as an authorization to skip research.

## 3. Phase 1 — Core CLI, runtime and policy foundation

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F1.1 | Versioned runtime adapter, dependency pin, license inventory, development/test workspace | G0 | CORE-02, CORE-12, NFR-03/05 |
| F1.2 | CLI skeleton, project init, config/status, stable exit codes and JSON outputs | F1.1 | CORE-01, NFR-02 |
| F1.3 | Approved catalog and gateway adapter, credential isolation, explicit model selection and fail-closed policy | F1.1 | CORE-03/04/05, SEC-01/04 |
| F1.4 | Durable local session/run/evidence store, event receipts, migrations | F1.1 | CORE-09/10/12, NFR-04 |
| F1.5 | Scoped permissions, workspace/path/network policy, initial execution isolation | F1.1, F1.3 | SEC-01/02/03/04/06/07 |
| F1.6 | Local end-to-end CLI agent smoke test with approved SOFIE deployment and independent evaluator | F1.2–F1.5 | CORE-01/03/10/11, NFR-01 |

Gate G1: approved-model-only execution, no unauthorized tool access in tested boundaries, persistent state, deterministic smoke fixture. Basic framework operable, not release-ready.

## 4. Phase 2 — Adaptive harness reliability and optimization

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F2.1 | Instrument prompt/tool/context/token/latency accounting by operation kind | G1 | CORE-08/10, RES-03, NFR-04 |
| F2.2 | Qualified model-aware context policy, instruction preservation and bounded compaction | F2.1 | CORE-06, RES-02 |
| F2.3 | Typed tool schemas, repair policy, error taxonomy and measured tool selection/editing | F2.1 | CORE-07, RES-02 |
| F2.4 | Budgets, timeouts, interruption, durable action ledger and fault recovery | F2.1, F2.3 | CORE-07/08/09, NFR-01 |
| F2.5 | Policy-constrained model routing, pinned benchmark mode and routing receipts | F2.1, F2.2, F2.3 | CORE-04/05/08, AGT-06 |
| F2.6 | Paired pilot ablations and regression checks; retain only evidence-supported optimizations | F2.2–F2.5 | RES-02/03/04/05 |

Gate G2: bounded execution and recovery tests pass; preliminary optimization claims supported by controlled results. Failed hypotheses documented, not hidden. Avoid overfitting to holdout.

## 5. Phase 3 — Spec-driven engineering and correctness

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F3.1 | Versioned spec files, parser/schema, stable IDs, revisions and CLI commands | G2 | SPEC-01/08, CORE-12 |
| F3.2 | Requirements analysis workflow with seeded contradictions, ambiguity, gaps and approval gates | F3.1 | SPEC-02/05 |
| F3.3 | Design generation, traceability, task DAG, dependency and cycle validation | F3.1, F3.2 | SPEC-03/04 |
| F3.4 | Independent verifier, controlled test runner, PASS/FAIL/UNKNOWN and immutable evidence | F3.1, G1 | COR-01/03/05/07, CORE-11 |
| F3.5 | Property-based testing adapters, generators, seeds, shrinking and mutant/boundary fixtures | F3.4 | COR-02/04 |
| F3.6 | Task scheduler, approved transitions, drift detection and stale evidence invalidation | F3.3, F3.4 | SPEC-05/06/07, COR-06 |
| F3.7 | End-to-end intent → requirements → analysis → design → plan → implementation → independent verification; review/export | F3.2–F3.6 | SPEC-01–08, COR-01–07 |

Gate G3: complete spec workflow proven with passing and intentionally failing fixtures; no false completion.

## 6. Phase 4 — Agent ecosystem, automation and user controls

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F4.1 | Custom agent roles, steering precedence, skill discovery/versioning | G3 | AGT-01/02/03/06 |
| F4.2 | Child-agent orchestration, inherited budgets, cancellation and worktree conflict handling | F4.1 | AGT-04/05, CORE-08 |
| F4.3 | Hook registry, event ordering, limits and duplicate handling | F4.1, F3.6 | EXT-01/06 |
| F4.4 | Powers manifest, dependency resolution, approvals, version/rollback | F4.1, F4.3 | EXT-02/05, SEC-08 |
| F4.5 | Authorized MCP adapters and injection/tool-output trust tests | F4.1, F1.5 | EXT-03/04/05 |
| F4.6 | .sofieignore enforcement, checkpoint/diff/rewind, nonreversible effect warnings | F1.5, F2.4, F3.6 | SEC-02/03/05/06/07 |
| F4.7 | Combined extension, permission and multi-agent regression suite | F4.2–F4.6 | AGT-01–06, EXT-01–06, SEC-01–08 |

Gate G4: extension and control capabilities verified in local scope. No unrestricted plugin execution or broad automatic approval.

## 7. Phase 5 — Institutional cloud sessions and governance

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F5.1 | Approved institutional identity, roles, project ownership, token lifecycle | G4; institutional approval | GOV-01, SEC-04 |
| F5.2 | Isolated remote workspace/worker control plane, resource policy, authenticated session APIs | F5.1, F1.5 | CLD-01/05, SEC-06 |
| F5.3 | Durable worker lease, remote event history, reconnect/pause/resume and crash reconciliation | F5.2, F2.4 | CLD-02/03/04/05/06 |
| F5.4 | Central policy/catalog/template/skills distribution with revision and revocation | F5.1, F5.2 | GOV-02, SEC-01/08 |
| F5.5 | Quota reservation, usage reporting, authorized audit/retention/export | F5.1–F5.4 | GOV-03/04/05, SEC-07, NFR-04 |
| F5.6 | Supported remote client compatibility, cross-client session continuity | F5.3 | CLD-03/06, CORE-12 |
| F5.7 | Tenant isolation, incident/backup/restore rehearsal and operator review | F5.2–F5.6 | CLD-01–06, SEC-01–08, GOV-01–05 |

Gate G5: no known critical isolation/auth failures in release scope; reviewed tenant, quota, recovery and usage evidence; institution approves operating model.

## 8. Phase 6 — Scientific evaluation and release hardening

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F6.1 | Freeze holdout task suite, evaluator, baseline pin, model identities, budgets and thresholds before final runs | G5; P0.5 | RES-01/02/05 |
| F6.2 | Run paired baseline vs SOFIE, component ablations and routing experiments with fixed rules | F6.1 | RES-02/03/04 |
| F6.3 | Analyze effect sizes/uncertainty, regression cases, cost/time/reliability tradeoffs and limitations | F6.2 | RES-03/04/05 |
| F6.4 | Complete all 70 requirement acceptance records, CI, upgrade/rollback, dependency/quality review | G5, F6.3 | All mandatory IDs; NFR-01–05 |
| F6.5 | Independent review of evaluation, security and release candidate; publish sanitized reproducibility bundle | F6.4 | RES-04/05, SEC-07/08 |

Gate G6: predeclared improvement target met without disallowed correctness/safety regression, all mandatory acceptance gates PASS, independent review. If unmet, return to appropriate phase or reject release; no benchmark inflation.

## 9. Phase 7 — Pilot and college standardization

| Task | Deliverable | Depends on | Requirement IDs / verification |
|---|---|---|---|
| F7.1 | Versioned install/onboarding, standard workflow templates, support and incident procedures | G6 | GOV-06, NFR-02/03 |
| F7.2 | Authorized limited pilot, real project workflows, feedback, access and quota checks | F7.1 | GOV-07, CORE-01/12 |
| F7.3 | Fix pilot issues, rerun affected regression and acceptance, migration rehearsal | F7.2 | GOV-07, NFR-05 |
| F7.4 | College approval, release notes, controlled rollout and rollback plan | F7.3 | GOV-06/07, all release gates |

Gate G7: institutional owner approves release; pilot issues resolved or documented nonblocking; all mandatory requirements remain satisfied. Monitor regressions and feedback during operation under institutional policy.

## 10. Milestones, sequencing and reporting

G0 research accepted → G1 safe local runtime → G2 validated adaptive harness → G3 spec/correctness workflows → G4 local ecosystem/control → G5 institutional cloud/governance → G6 measured release candidate → G7 college standardization. This is a dependency order, not a fixed calendar. Independent research, spec drafting, test fixture design and institutional coordination may proceed in parallel. Estimate time only after G0 confirms model access, extension boundary, resources and team capacity.

At each review report: current gate, completed tasks with exact evidence, blockers, risks, changed assumptions, next ready tasks, tests failed/skipped/unknown, commits and decisions. Track status in the phase ledger and a future machine-readable task store. Do not use percentages based solely on file counts. No implementation milestones have passed today.
