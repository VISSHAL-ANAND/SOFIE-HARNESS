# SOFIE HARNESS — Master execution plan
Revision 1.0 | 2026-12-16 | Proposed execution baseline for operator approval

## 1. Single source of truth and mission

Build a CLI-first, institution-standardized, SOFIE-only engineering framework on pinned OpenCode, with Kiro-level functional capability and independently measured improvement over stock OpenCode. No independent OpenCode rewrite, no external runtime model fallback, no automatic host application or uncontrolled side effects.

This document controls delivery order, scope, exit criteria and change control. [Master tracker](MASTER-TRACKER.json) is authoritative for current work-item status, evidence, dependencies and requirement ownership. The original [70 requirements](requirements.md), [49 delivery tasks](tasks.md), [acceptance matrix](verification.md), [architecture](design.md), [bounded execution specification](engineering-execution-v1.md) and [repository specification](repository-engineering-v1.md) remain normative scope references. This plan reconciles their sequencing; it does not delete any requirement or mark a formal release gate passed. Earlier phase ledgers are immutable evidence, not competing roadmaps. Update this plan only through change control. Start every development turn by reading the tracker and current work item's acceptance; finish by updating it with evidence and the next ready item.

## 2. Frozen starting point

| Evidence | Accepted scope | Not established |
|---|---|---|
| OpenCode Phase 0 research; SDK/relay and official SymPy pilot | Native tool feasibility and one resolved public issue per tested alias, exploratory controller/context experiments | Full provider inventory, supported runtime distribution, controlled comparative improvement, institutional approval |
| W1–W6 bounded verified execution; ce98e6d, evidence 464780d on verified-execution-v1 | 95 CI tests; actual W5 Docker PASS with 92 tests; operator W6 PASS, 2 dependent tasks, 6/6 final checks, 3 checkpoints, 6/16 requests, 12,214 tokens, original source preserved | General repository execution, live repair/restart/rewind, full isolation, general model competence |
| RE-01 at 7aa95fabe83ba55ca8613fd5a44288022d46e9b8 | 111/111 CI tests; actual 81-file / 1,032,914-byte committed tree captured and verified; private local export fixture | Max-scale proof, durable repository artifact publication, real repository worker and scheduler integration |

Evidence links: [W6 delivery ledger](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/blob/verified-execution-v1/docs/phase-1/VERIFIED-EXECUTION-STATUS.md), [W6 offline CI](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49759590093), [RE-01 CI](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49763812341), [repository ledger](../phase-1/REPOSITORY-ENGINEERING-STATUS.md). W5/W6 are operator-reported actual runs; do not imply the assistant independently reran them. Keep accepted revisions available. The existing main branch is not yet the new accepted development branch. All 70 full release verdicts remain UNKNOWN until their individual approved acceptance cases are met.

## 3. Architecture invariants

One application CLI/API and one authoritative workflow ledger. One native OpenCode execution boundary with versioned capability profiles, one SOFIE gateway/controller, one artifact interface, one policy layer and one independent verifier contract. The existing bounded Python verifier remains an adapter; repository tests are another adapter, not another agent engine. Large source artifacts live in private content-addressed storage with atomic ledger pointers, not in prompts or duplicate workflow databases. Native tools and sessions belong to OpenCode where qualified. Model suggestions cannot authorize operations, alter protected tests or set VERIFIED. Managed deny rules override project configuration and model instructions. Never expand permissions just to make a demo pass.

## 4. Fixed delivery order and acceptance gates

IDs in the tracker are permanent. A dependency can be satisfied only by accepted evidence, not an implementation claim. These packages refine the original G0–G7 roadmap into smaller exit gates; G0–G7 retain their original formal meanings, and exploratory work already done does not waive them. Work on local bounded milestones may proceed while institutional decisions are pending, but formal release gates remain blocked. Except the institutional prerequisites workstream M00, follow the dependency chain below. No calendar estimates until access, benchmark quota and operating constraints are known.

### M00 — Research closure and institutional prerequisites (parallel non-live workstream)
- M00.1: Inventory existing Phase 0 audit, SDK/CLI evidence, runtime choice and provenance; finish reuse-versus-extension ADR, related-work and Kiro capability mapping. Keep source pin and license inventory. Do not rerun valid frozen evidence unnecessarily.
- M00.2: Obtain institution-approved deployment catalog (IDs, serving revision, quantization, context, tool/streaming capability and quotas); define access, identity, roles, resource policy, retention, allowed clients, institutional rollout owner. Use existing alias observations as preliminary only. No guessed model inventory.
- M00.3: Freeze evaluation rules and initial exploratory baseline plan, review task/evaluator licenses, dataset splits and budget. Complete model qualification before enabling new aliases. Obtain sponsor review and resolve G0 open decisions; baseline experiments may be scheduled under M03.
Exit: explicit ADR, mapped gaps, approved catalog/policies and qualification receipts, reproducible evaluation plan, formal G0 decision after required baseline evidence. Until approvals are available, corresponding live/governance tasks are BLOCKED; offline local development may continue.

### M01 — Repository foundation hardening (next)
- M01.1: Preserve exact commit object proof with tree/blob identity; revalidate complete binding when loading/exporting artifacts. Add negative tests for changed commit, modes, bytes, path conflicts and malformed manifests. Keep full commit identity independent of a mutable ref.
- M01.2: Publish private content-addressed artifact atomically (bounded staging, fsync, same-filesystem atomic publication, validated manifests, readback, interrupted staging cleanup). Define artifact lifetime and ledger pointer contract; no second scheduler/state store. Test corruption, interrupted writes, existing identical artifact, conflicting hash/path and access permissions.
- M01.3: Define managed path exclusions, conservative content screening and separate source disclosure authorization. Before any inference, show exact manifest and policy, require explicit approval, fail closed on protected paths or unresolved findings. Screen without printing secret values; synthetic canary tests. Commit-only input remains intentional. No promise that scanning proves absence of all secrets.
- M01.4: Measure capture/export resource use on the actual repo and generated larger repositories; test file, directory, byte and time boundaries and graceful rejection. Simplify normal inspection to resolve HEAD once and display pinned commit; keep explicit full-ID option. Avoid unnecessary duplicate reads by reusing approved immutable artifact.
Exit: identity, durability and disclosure controls pass negative/positive CI, current accepted scope preserved, resource envelope measured and documented (actual test sizes and peak memory). Symlink/submodule/Unicode support, dirty capture and false-positive policy refinements are tracked compatibility work, not blockers for regular committed Linux files unless the selected real target requires them.

### M02 — Real repository engineering (RE-02–07)
- M02.1: Build/qualify clean general runtime and separate pinned project environment. Reuse native SDK adapter and upstream dependency lock; exclude prior task source, gold patches, evaluator, secrets. Record image, OS, interpreter, dependency and tool inventory. Read-only root, bounded writable storage, nonroot, no capabilities, no network except approved host relay mechanism; verify process, time, CPU, memory, disk and output limits, cleanup and canaries. Block shell if storage/cleanup cannot be bounded.
- M02.2: Enable native read/glob/grep/edit/write/foreground shell via the same runtime abstraction. Validate model/tool identities, typed arguments, timeouts, working directory and request admission. SDK permissions, relay guards and isolated worker enforce boundaries; shell is not a path-level sandbox. Run allowed and denied native controls, preserve approved change scope at export.
- M02.3: Collect only stopped-worker candidate through a trusted separate collector, not arbitrary extraction onto host. Verify exact inventory, types, modes, bytes, authorized changes and attempt binding; reject links, traversal, unexpected additions/deletions and oversized output. Produce review diff and immutable candidate artifact. No host apply.
- M02.4: Implement repository evaluator adapter using pinned commands and operator-owned acceptance inputs in a separate clean worker. Establish known-good and known-bad controls, classify timeout/infra UNKNOWN, protect independent tests, run cumulative requirements; authored tests are supplementary. Bind candidate, evaluator, environment and results to immutable digests.
- M02.5: Integrate repository artifact pointers and evaluator with existing scheduler and SQLite migration; dependency order, scoped changes, durable reservations, bounded repair, atomic promotion, stale checks, private rewind and review. Fault injection: kill, failed cleanup, corrupted artifact, budget exhaustion, competing admission, regression, migration/rollback. Retain bounded W1–W6 adapter tests.
- M02.6: One consolidated credential-free acceptance command, actual committed public project, native search/read/edit/shell, separate positive/negative evaluator, candidate collection and cleanup. CI first, local Docker only for missing qualified environment. On PASS, one separately authorized live public repository task using SOFIE; record all attempts and official/independent result.
Exit: repository task independently verified, exact immutable inputs, complete or explicitly incomplete accounting, original unchanged, no uncontrolled effect; accepted native negative controls. A failed live task is a result, not automatically a reason to expand scope. Repair only under declared policy.

### M03 — Early baseline and comparative research (RE-08)
- M03.1: Freeze matched exploratory task, evaluator, OpenCode pin, exact approved model configuration, sampling, environment, tool permissions and budgets. Use prior SymPy evidence only if compatible; otherwise prepare a fresh public task, no gold or holdout leakage.
- M03.2: Run stock OpenCode and SOFIE using identical conditions (randomized/alternating order), no hidden retries or fallback. Record correctness, total token/request usage including auxiliary calls, wall time, tool failures, cleanup, resource ceilings and unknowns. Publish exploratory comparison, including negative outcomes.
- M03.3: Freeze disjoint tuning/holdout split, repeat count and quantitative targets/non-regression conditions after baseline, before holdout. Fix statistical method and invalid-run handling. Close relevant research/ADR decisions with M00.
Exit: reproducible baseline and one valid matched comparison, approved experiment protocol and budget. No superiority claim from a single pair. If model revision is unknown, explicitly qualify comparability or block the strong conclusion. This happens before major adaptive engineering.

2026-12-17 local scope clarification (operator deferred further live benchmarking): [M03 methodology](M03-EVALUATION-METHODOLOGY.md) freezes partition/measurement rules and local exploratory defaults without retrieving a holdout or claiming final statistical power. Local M04 may proceed on scoped M03 evidence. M00.1–3 and M10.1 still require institutional decisions, exact sealed task/evaluator manifests, justified final sample size, approved thresholds and quota before formal evaluation. No release verdict is advanced.

### M04 — Adaptive intelligence and reliability
- M04.1: Unify request/tool/verification/child operation telemetry, time/token/step budgets and error taxonomy. Keep missing usage null; use provider accounting separately from estimates; fail closed on unqualified constraints.
- M04.2: Context selection with provenance, mandatory instruction/requirement retention, native compaction integration, overflow recovery and token measurements. Compare verbatim and selective context; do not silently drop relevant evidence.
- M04.3: Model-aware tool selection/schema strategy, bounded repair, evidence-directed diagnosis and hypothesis testing. Reuse native tools, do not implement a second agent loop. Measure valid vs semantically correct calls, repair success and cost.
- M04.4: Qualified SOFIE catalog, explicit pins, policy routing for planning/code/review roles, no external fallback. Child and auxiliary budget accounting; routing receipts and circuit-breaker. Live routing stays off until catalog authorized.
- M04.5: Durable action/lease recovery, cancel/pause/timeout, no replay uncertain side effects; checkpoint recovery. Compare component ablations on development tasks, retain improvements only with evidence. 
Exit: controlled reliability and context/cost evidence, budget/recovery acceptance, no correctness/safety regressions within approved thresholds. G2 is decided only after prerequisites including G1/G0 are met.

### M05 — Complete specification-driven engineering and correctness
- M05.1: Interactive intake and requirements analysis (ambiguity, contradictions, feasibility, security, gaps, testability); structured human clarification and issue resolution before critical approval.
- M05.2: Human-editable versioned requirements/design/tasks and stable traceability; review/diffs and configurable approval gates. Selective impact analysis, stale propagation and preservation of unrelated evidence.
- M05.3: Repository-aware task planning, dependency/scope constraints, autonomous execution, repair and review. End-to-end intent to verified change on real code.
- M05.4: Independent acceptance manifest, native test adapters, property generators (integer/list/JSON plus justified language-native adapters), seeds and bounded shrinking/replay; protected tests, negative, mutation, boundary and regression checks. Untestable claims explicitly unresolved.
- M05.5: Integrated acceptance including requirement change during work, missing/failed checks, unapproved evaluator edits, conflicting specs, interruption and cumulative verification.
Exit: all SPEC and COR requirements evaluated against actual product, G3 gate reviewed; no false completion. Bounded W6 evidence is retained, not replaced.

### M06 — Unified local product interface and secure lifecycle
- M06.1: CLI login/configuration/init, interactive console, spec/build/status/review/session commands and batch JSON using the same application API. Consistent exit codes, clear failure diagnostics; single normal workflow rather than scattered demo scripts.
- M06.2: Session persistence, authorized resume, cancellation, progress and evidence navigation. Reuse native session contract where qualified, distinguish checkpoint restart from native session continuation.
- M06.3: Managed permissions/exclusions (.sofieignore), policy precedence, secret canaries/redaction, private artifact retention and review. Checkpoints, diff and authorized rewind; design host application separately with explicit approval, conflict detection, rollback and tests if in approved scope.
- M06.4: Reproducible installer/update, pin verification, licenses, SBOM, migration/rollback and user walkthrough. Retain existing CLI compatibility where feasible.
Exit: one usable Linux local product with documented setup, bounded workflow, policy and upgrade acceptance. No bespoke IDE required here; cross-client contract remains.

### M07 — Agents and extension ecosystem
- M07.1: Versioned custom agents, roles, tool grants, SOFIE-only model policies, institutional/project/task steering precedence and skills lifecycle. Provenance and no privilege expansion.
- M07.2: Parent/child orchestration with inherited budgets, evidence, cancellation, conflict detection, isolated worktrees and verified merges; sequential default until parallel correctness established.
- M07.3: Hooks registry with event ordering, deduplication, limits, timeouts, side-effect authorization and failure handling. Powers manifests with versioned dependencies, reviewed install, activation, revoke/rollback.
- M07.4: MCP discovery and explicit connector authorization, bounded tool calls, untrusted-output handling, injection canaries, attribution and revocation. No automatic execution of untrusted plugins.
- M07.5: Combined extension/permissions regression, denied and overlapping actions, recursive hook/cancellation tests.
Exit: AGT, EXT and applicable SEC local cases pass; G4 review.

### M08 — Institution-hosted cloud sessions
- M08.1: Approved institutional identity and role/ownership lifecycle. Authenticate API, authorize workspace/session/artifact/event access, revocation and expiry.
- M08.2: Isolated remote workers, scheduler leases, resource quotas, network and credential boundary, scoped workspace artifacts. No background job beyond authorized policy.
- M08.3: Durable event stream with sequence/cursor, client disconnect/reconnect, worker restart reconciliation, pause/cancel/resume, cleanup and retention.
- M08.4: Shared session continuity across CLI, IDE integration, web and mobile supported interfaces; no duplicate execution on switch. Prove authorized reattach and status/history continuity. Decide client implementation with institutional owner; no unnecessary custom IDE.
Exit: CLD acceptance including cross-principal negative tests, recovery, leases and cancellation. Block deployment until approved infrastructure/access; no mock-only claim of cloud readiness.

### M09 — Institutional governance and security
- M09.1: Managed policy/catalog/template/steering/skill distribution, signed or otherwise verified revisions, expiry, revocation and client compatibility.
- M09.2: Atomic per-principal/project/team quota and concurrency control, usage reconciliation with gateway, privacy-preserving admin reports.
- M09.3: Role-restricted audit/search/export, retention, deletion/backup/restore, incident response and operational monitoring. Tenant isolation and independent security review.
- M09.4: Operational ownership, deployment approval, resource policy and recovery/rollback rehearsal with institution.
Exit: GOV and SEC governance cases, G5 operating-model and isolation approval. Never claim production tenant security from a local Docker smoke.

### M10 — Final scientific evaluation and release candidate
- M10.1: Freeze baseline/candidate versions, holdout tasks, evaluator versions, model deployment/quantization, environment, budgets, targets, sample plan and statistical analysis; no tuning on holdout.
- M10.2: Run paired repeated comparisons on held-out real tasks; component ablations and separate routing experiment. Report all attempts, missing telemetry and infrastructure sensitivity under predeclared rules.
- M10.3: Analyze correctness, false completion, token/time efficiency, recovery, tool quality, safety, uncertainty and effect sizes. Reject unsupported gains; improve on tuning only if needed, then use a new approved untouched holdout.
- M10.4: Verify all 70 AC cases individually against immutable release candidate; dependency/license review, compatibility, fault injection, stress, security and independent reproduction. Publish sanitized evidence and rollback plan.
Exit: formal G6 quantitative improvement/non-regression and all mandatory acceptance gates passed, independent review. If evidence does not support improvement, do not claim it or release as meeting the mission.

### M11 — College pilot and standardization
- M11.1: Institutional onboarding, versioned install, standard spec workflows, support, templates, operator runbooks, training and incident/upgrade docs.
- M11.2: Approved small pilot across representative users and project types; usage/privacy and support feedback, real outcomes, quota and role controls.
- M11.3: Fix pilot release-blocking defects, rerun impacted acceptance, migration/rollback rehearsal and obtain institutional signoff.
- M11.4: Staged rollout, monitored regressions, rollback thresholds, ownership and maintained release/evidence process.
Exit: formal G7, college owner signs off; all mandatory groups remain in scope.

## 5. Mandatory execution procedure for every work item

1. Read tracker; pick the single next ready item, check dependencies, exact base commit, requirement IDs, scope and exit gate. Record IN_PROGRESS. Do not invent another milestone.
2. Reuse existing qualified code/evidence before adding modules. Make one scoped design/implementation proposal; review correctness, security, concurrency, resource bounds, failure/recovery and compatibility against defined acceptance. Record design decision and risks.
3. Specify independent positive, negative, boundary and failure controls before changing behavior. Define expected result and relevant evidence. Use fake credentials and synthetic secrets for tests.
4. Implement small reviewable commits on development branch. No unrelated refactor or arbitrary tool expansion. Preserve accepted code and previous test suite.
5. Run lowest-cost meaningful tests first (static/targeted), then consolidated CI; run actual environment/integration only when needed, live SOFIE only with separately authorized quota after deterministic readiness. Review failures and fix root causes, not expected outcomes. Do not assert tests ran without receipts.
6. Review actual diff and acceptance results against original work item; classify findings by severity and scope. Fix release-blocking defects in current gate. Record nonblocking planned improvements in tracker with owner/milestone, not a new ad-hoc phase. Missing evidence remains UNKNOWN.
7. Gate decision: ACCEPTED_SCOPE only when the specified exit evidence passes; otherwise BLOCKED/FAILED with exact reason, next recovery action, consumed budget. Preserve historical evidence; only a material invalidation creates STALE, with affected dependencies identified. Never silently downgrade earlier truthful scoped acceptance just because future capabilities aren't done.
8. Record code revision, test run links, result, actual test count, failures/skips, cost, limitations, and next ready item. Update tracker at the same review. Give operator concise report: done / evidence / blocker / next action. Ask for one consolidated local gate only if CI cannot exercise the qualified environment.

## 6. Review and scope-change rules

Self-criticism must test the agreed acceptance criteria, not move them. Class A: actual violation of current mandatory requirement, security/integrity issue, incorrect evidence or regression; block dependent work and repair. Class B: missing capability assigned to a future milestone; record it there, keep current accepted result. Class C: optional compatibility, performance or UX improvement; track with trigger and owner, do not derail current work. Class D: new product direction or expanded requirement; propose versioned plan amendment, impact on dependencies, acceptance and cost, obtain operator approval before implementation. New findings cannot create unlimited self-review loops. If the same acceptance failure remains after two targeted correction cycles, stop and record root-cause investigation/blocker; no blind retries, budget increases or test weakening.

Current RE-01 review disposition: commit proof and artifact publication -> M01.1–2 (integration prerequisites); source screening/disclosure -> M01.3; memory/scale and normal inspect UX -> M01.4; scheduler integration -> M02.5 (not a failure of RE-01); wider path/submodule/dirty support -> M06 backlog only if accepted scope expands. Existing snapshot CI result stays accepted for that specific implementation and test scope.

## 7. Resource policy and operator decisions

Default resource order: existing source/evidence and local reasoning -> GitHub connector/CI or available local deterministic tests -> cloud/Work computer when actual isolation/build/browser work requires it -> Codex for difficult implementation/debugging where the above is insufficient. Evaluate need, incremental value, access and quota before use. Use minimal focused tasks; no parallel duplicate execution. SOFIE API only for qualified live/benchmark tasks, never for deterministic tests. Request budget is not a token budget. Before live run record model, caps, expected checks and authorization. Do not invent a fixed cost or assume credits/reset access; cannot automatically switch tools or use Codex, Dots or Cloud Computer without supported access. No background work is promised. Dots, if configured, can be used for coordination within authorized preferences; no unsolicited notifications beyond user settings. Never commit keys or raw private logs. Benchmarks are first-class tasks, not deferred indefinitely.

Operator input required only for material direction/scope changes, access/credentials, real runtime environment not available to CI, separately authorized inference budget, institutional governance and final release signoff. Group decisions, no repetitive approval for small authorized internal edits. All other work follows tracker.

## 8. Immediate work and stopping rule

Original starting work item was M01.1, followed by M01.2–4 as a consolidated hardening gate. Consult the master tracker for the current next item. Do not start native shell implementation before this boundary and the RE-02 isolation contract are accepted. Once M01 gate passes, advance to M02, not another open-ended critique of RE-01. No implementation starts as part of publishing this plan. No new live requests. The tracker records pending institutional questions and future work. The release is not complete until formal G0–G7 and all 70 mandatory AC cases are PASS on the approved candidate, not when a count of tests is high.
