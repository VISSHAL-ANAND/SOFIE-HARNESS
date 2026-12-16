# SOFIE — Verified engineering execution and checkpoints

**Revision:** 0.2.0-proposal.2 | **Date:** 2026-12-16 | **Status:** self-reviewed proposal, awaiting operator review; no implementation or acceptance claimed.
**Base:** product 0.2.0-dev, main commit e64155856d3855b2d5c2c99ddf3a876dd4b92398.
**Authority:** [master requirements](requirements.md), [architecture](design.md), [delivery plan](tasks.md), [verification](verification.md). This is a bounded delivery slice for F3.4–F3.7, F4.6 and related CORE-07–11 requirements; it neither closes G0–G3 nor waives other release requirements.

## 1. Intent and current evidence

The developer should be able to approve a specification, provide independent acceptance criteria and run its tasks in dependency order against a reproducible workspace. SOFIE models propose code; OpenCode executes native tools; deterministic orchestration governs permissions, budgets, checkpoints and correctness. The framework must not become a collection of custom application demos or a replacement for OpenCode.

Known operator evidence: 44 offline tests passed at 8ee6a64. The REST profile passed nine independent HTTP checks and its generated unittest suite using three SOFIE CODE requests at caee798. The later 0.2.0-dev consolidation has 56 statically counted tests, not yet operator-confirmed in this conversation. Live existing-project editing, live context projection, generic verification and durable native session resumption are not demonstrated. Historical benchmark observations do not establish superiority over stock OpenCode.

Source audit at the base:
- sofie_engine.py centralizes model pin, native readiness, credentials and approved source disclosure, but delegates only review-only edits.
- sofie_spec.py validates graph structure and revision-bound approvals; task_ready deliberately blocks every dependent task. record_attempt cannot record verified completion. The local JSON attempt history is not a durable execution scheduler.
- sofie_repository.py snapshots explicit files, validates returned candidate hashes and creates review diffs, but never applies or verifies code.
- sofie_runtime.py and runtime/product_agent.ts reuse native OpenCode read/edit/write, currently capped at twelve existing source paths, 8 KiB/file, 64 KiB initial source. All admitted paths are currently writable. No general shell, arbitrary dependencies or full repository support.
- Existing REST verifier is task-specific; its child and wrapper share a UID, so it is functional, not adversarial grading. EC-01 is integrated; EC-03 duplicate read projection is opt-in; EC-05 routing remains fixture-only.

## 2. First-pass specification (superseded)

Draft A proposed a generic command runner for any repository, model-generated tests, a scheduler that advances when the test process exits zero, per-task checkpoints, automatic retries and an apply/rollback command. It intended to preserve existing SDK integration and add only one orchestrator.

This was not sufficient: its acceptance authority, working-tree semantics, crash behavior, cross-task regression handling, and scope/budget enforcement were underspecified. Do not implement Draft A.

## 3. Critical design review and resolutions

| Finding | Severity | Correction in revision 2 |
|---|---|---|
| A model can weaken its own tests or print a fake PASS. Exit zero is not independent correctness. | Critical | Operator-owned declarative acceptance manifest, host-controlled oracle, candidate-only isolated worker. Model-written tests are supplementary, not promotion authority. |
| Shell commands from a model/spec would grant execution authority and create a new attack surface. | Critical | No model-selected command execution. First adapter uses fixed Python function-call protocol and finite structured data, no eval, arbitrary commands, network or host code execution. |
| A dependency can pass on an old tree and become wrong after a later task. | Critical | Every promotion rechecks current task plus all previously satisfied mandatory checks against the exact proposed cumulative checkpoint. Reject regressions without moving head. |
| Task-local inputs omit read-only dependency files; granting all files write access lets a task modify another task's scope. | High | Separate read scope (entire approved bounded workspace) and write scope (current task subset), enforce at SDK and host relay and independently compare exported bytes. |
| Multiple JSON histories, spec status and execution status can disagree after a crash. | Critical | One authoritative transactional workflow ledger in existing SQLite state; spec JSON remains immutable revision/approval input. Durable intent before model work; artifact preparation before atomic pointer/evidence commit; unknown operation is never silently replayed. |
| Automatic retries can repeat unknown side effects and exceed the overall quota. | High | Sequential execution, workflow-level durable admission with explicit total request budget; per-attempt cap; one bounded repair on known check failure only; unknown/infrastructure failure stops. |
| Automatic in-place apply/rollback is not atomic across files and may overwrite concurrent user edits. | Critical | Promote only private logical checkpoints. Rewind moves a private head pointer and invalidates subsequent evidence. Export review diff; host apply is deferred to a distinct reviewed transaction design. |
| General-purpose all-language verification would force dependency/shell/sandbox work before useful evidence. | High | First supported verifier: existing dependency-free Python modules with JSON-compatible functions and operator-owned examples/properties. Adapter interface is language-independent; no universal-support claim. |
| Reporting context compression or request reduction as improved model intelligence is not scientifically valid. | Medium | Keep verbatim/pinned defaults, collect bytes/usage/time separately, use frozen matched baseline and ablations later. |
| Repeated manual smoke tests waste operator time and quota. | High | One credential-free acceptance entry point covering all offline and isolated deterministic integration tests; one separately authorized live acceptance only after all gates pass. |
| Existing product state, accepted artifacts and research could be lost during refactoring. | High | Compatible migration, preserve legacy sessions/specs/receipts, no retroactive promotion, retain REST regression and frozen Phase 0 evidence. |
| A property suite can show counterexamples, not prove mathematical or production correctness. | High | Record generator, seed, case count, bounded shrink and replay; verdict limited to executed approved properties and environment. |

**Decision:** implement revision 2 below. Do not introduce a second agent loop, a new model provider, a separate application-specific orchestrator or a competing state authority.

## 4. Corrected normative scope

### V1 supported
- Local Linux single-operator projects, pinned existing OpenCode SDK and approved SOFIE CODE/THINK aliases. Explicit model selection, no external fallback; no fabricated inventory/quotas.
- Existing dependency-free Python source files and importable modules within the current bounded explicit source scope. No model access to acceptance manifest or unrelated source unless user separately authorizes disclosure. Task prompts can include approved acceptance descriptions; private expected cases remain outside inference.
- Versioned approved specification; independent operator-authored acceptance manifest; sequential task DAG; verified logical checkpoints; restart-safe state; bounded repairs; review diff export.
- Generic verifier interface with a first declarative Python adapter; not a profile per application.

### Deferred
Full repository discovery, new/delete/rename files, arbitrary shell/dependency installs, framework-specific test runners, multi-agent concurrency, unrestricted language support, automatic host apply/rollback, cross-tenant cloud, production installation image, native session resume, adaptive model routing, comparative performance claim. Preserve these as future requirements, not cancellations.

## 5. Corrected requirements and acceptance

All NEW acceptance IDs below initially UNKNOWN. Master IDs are traceability links, not release PASS claims.

| ID | MUST | Independent acceptance |
|---|---|---|
| VE-01 | Admit only an approved spec revision, explicit pinned model, bounded source snapshot, and separately approved acceptance manifest. | Reject missing approval, stale hash, unknown model, invalid scope or missing mandatory check before any inference. |
| VE-02 | Expose a versioned verifier adapter contract independent of model and application. First adapter evaluates JSON-compatible function behavior with a host-side oracle. | Same adapter verifies two different Python modules without changing verifier source; wrong result rejected even if candidate prints PASS or exits zero. |
| VE-03 | Protect acceptance authority. Check manifest is operator-owned, immutable for a run, hashed and never writable by model. | Candidate tries to alter expected result or acceptance file; no promotion. Receipt records exact manifest and adapter identity. |
| VE-04 | Isolate candidate execution: no host mounts, key, external network, arbitrary shell or package installation; fixed worker entrypoint; resource/time/output bounds; inspect and cleanup. | Negative tests for missing isolation, timeout, oversized/malformed result and cleanup failure return UNKNOWN; no code executed on host. |
| VE-05 | Distinguish observed predicate FAIL from infrastructure/protocol UNKNOWN; mandatory UNKNOWN cannot verify. | Incorrect result, exception, timeout, malformed frame, missing test, fake status and partial output exercise distinct outcomes. |
| VE-06 | Require explicit coverage of every task requirement by approved check IDs; check cumulative regression set at each promotion. | Missing mapping blocks; task B breaks task A and is rejected; preserved head/evidence remain valid. |
| VE-07 | Schedule in deterministic topological order only after current-head prerequisites verified. | Cyclic graph refused; blocked dependency prevents model call; valid A->B workflow promotes both in order. |
| VE-08 | Read full approved snapshot, write only current task scope, preserve other bytes. | SDK and relay reject unauthorized edit; output comparison catches any modified read-only file even if model claims success. |
| VE-09 | Keep immutable-by-convention content-addressed snapshots and receipt linkage; private workspace head advances only with complete passing evidence. | Tamper/missing artifact rejects promotion and resume; no-op permitted only if all required checks actually pass; failed attempt leaves head unchanged. |
| VE-10 | Persist run/task transitions, durable attempt identity, admitted budget, evidence and head transactionally. | Fault injection before/after reservation, artifact write and commit; restart observes either old or fully committed head; unresolved attempt goes RECOVERY_REQUIRED. |
| VE-11 | Enforce whole-run request budget with per-attempt cap; at most one repair per task only after observed FAIL; never retry unknown operation automatically. | 16-request example cannot admit 17th, including repairs; no budget reset on restart; transport error stops and no silent model fallback. |
| VE-12 | Invalidate affected evidence when spec, manifest, source, evaluator or environment changes. | Modify any binding; old evidence cannot unlock work. V1 conservatively invalidates whole workflow rather than pretending precise impact analysis. |
| VE-13 | Support private checkpoint listing, review diff export and explicit rewind to an ancestor; do not mutate user working tree. | Rewind restores selected content hashes and dependency eligibility, preserves prior audit history, rejects unrelated checkpoint; original source bytes unchanged. |
| VE-14 | Provide deterministic property checks with recorded generator/seed/version/cases and bounded shrinking when supported. | A seeded defect produces a repeatable counterexample; replay matches; unsupported property operation blocked; finite tests do not prove universality. |
| VE-15 | Preserve existing product behavior and state with one consolidated acceptance command and readable failure summary. | Legacy DB migration, all 56 existing tests (subject to actual baseline), REST negative control, native tool regression and new lifecycle tests pass; no API credentials needed for deterministic acceptance. |
| VE-16 | Record exact model alias, request outcomes, known/complete/missing usage, context policy and verifier outcomes without keys/raw sensitive payloads in shared logs. | Audit a successful/failed run; incomplete usage remains null, context byte savings not labeled token savings, no credential canary in logs. |

Traceability: VE-01/07/08/12 -> SPEC-05/06/07; VE-02–06/12/14 -> COR-01–07, CORE-11; VE-09/10/13 -> CORE-09/10, SEC-05/07; VE-11/16 -> CORE-03/05/07/08/10; VE-04/08 -> SEC-01/02/04/06; VE-15 -> CORE-01/02/12 and NFR-01/04. Full master acceptance remains separate.

## 6. Architecture and contracts

Reuse current CLI, sofie_engine, repository snapshot, pinned SDK, product relay and EC controller. Refactor only seams required by new workflow. Proposed responsibilities (names illustrative, not permission to create redundant layers):

- Shared application service: admission, one task execution interface, model pin and context policy.
- Workflow scheduler/state: deterministic DAG selection, private head, transitions, budget reservations; no inference implementation.
- Verification interface: validated manifest -> immutable snapshot + approved adapter -> bounded observations -> host oracle -> per-check evidence.
- Workspace/checkpoint service: safe existing-source inventory, scoped candidate extraction, content hashes, checkpoint ancestry, diff; no host apply.
- OpenCode adapter: native tools and current request control. Extend read/write distinction without rebuilding native tools. Keep legacy review/REST commands as adapters and regression coverage.

Flow: approved spec + manifest + initial snapshot -> durable workflow admission -> next eligible task -> OpenCode candidate -> independent oracle -> atomic promotion or bounded failure -> next task. No model-generated status can directly change workflow state.

### 6.1 Manifest and verifier

Versioned JSON manifest, operator edits and explicitly approves before run. Fields: schema_version, adapter ID/version, checks with stable IDs, requirement IDs, task IDs, module/function, input args/kwargs, expected JSON value or enumerated property predicate; optional generator parameters and seed. V1 supported predicates: exact typed JSON equality and named finite relation (e.g. idempotence or commutativity for applicable pure functions). No eval, dynamic expression language or arbitrary external command. Bounds proposed: 32 checks, 64 generated examples/check, max 1 MiB total protocol/log, 30 s per verifier job, 512 MiB RAM, 1 CPU, 64 PIDs; inspect actual container limits and choose fail-closed implementation. Check IDs, adapter schema, mapping, import/function names, input nesting, finite JSON, uniqueness, seed and resource limits validated before execution. Human must assess check adequacy; structural coverage is not semantic proof.

Trusted host runner sends only input to isolated fixed entrypoint; never sends expected outputs, check verdicts, credential or protected manifest. Candidate imports inside disposable network-none container, returns bounded typed JSON observations; host owns expected results and comparisons. One job per bounded check batch, fresh process between cases when necessary for deterministic isolation. Require exact case identities/cardinality; reject missing/extra/malformed observations. Candidate stdout cannot be accepted as an independent verdict. Candidate has control of its own result channel and can special-case inputs; this is black-box functional evaluation, not adversarial attestation or proof of source correctness. Infrastructure failure/timeout/protocol corruption -> UNKNOWN; well-formed observed wrong result or specified unexpected exception -> FAIL. Model-authored tests may be recorded separately but cannot replace operator checks. No candidate code executed on host.

Property checks use versioned deterministic generators (bounded integer/list/JSON primitives), seeded cases and a bounded deterministic shrink strategy, preserve original/minimized counterexample and seed in private evidence. Do not claim arbitrary property-based testing or shrinking support until each implemented predicate has a test.

### 6.2 Evidence and task states

Evidence binds workflow ID, approved spec revision/hash, acceptance manifest/hash, task ID, exact checkpoint manifest/hash, adapter source/version, runtime image ID, policy/model identity, case IDs/seeds, observations/verdicts, timestamps/durations and artifact hashes. Never trust arbitrary receipt paths; derive from private state and validate all references. No model-authored evidence accepted as trusted verifier output.

Task states: PENDING, READY, RUNNING, VERIFYING, VERIFIED, FAILED, BLOCKED, UNKNOWN, RECOVERY_REQUIRED, STALE. READY requires current revision/manifest/approval, verified prerequisites at current head, remaining budget. A candidate is not a checkpoint until atomic promotion. At promotion re-run mandatory checks for current and all previously verified tasks; bind refreshed evidence for those tasks to new head. Non-overlapping task assumptions are not enough to skip regression checks. If candidate fails, keep old head unchanged; failed receipt preserved. After rewind, determine eligible tasks from verified evidence on selected ancestor, preserve historical descendant receipts but exclude them from current authority. No automatic host apply. Spec-wide VERIFIED only when all required tasks and all mandatory checks pass on final current head; review/export separate.

### 6.3 Durable state, recovery and budgets

Use existing project SQLite database and explicit migration from schema 1, not an unrelated new database plus competing JSON status. Spec JSON remains revision/approval source; workflow admission snapshots its approved hashes and approval records. Use existing per-spec/project locking with revalidation before promotion; reject concurrent revision changes and stale live source. Workflow tables own run, task, attempt, reservation, checkpoint, evidence and transition records. Prepare private artifact bytes/content-addressed objects, fsync and verify before transaction commits head/evidence/status together; orphan artifacts are not accepted and can be collected only when unreferenced. For multi-file source no claim of atomic host writes.

Reserve an attempt's maximum permitted requests transactionally before dispatch; runtime cap = min(configured per-attempt cap, remaining workflow allowance). Return unused reservation only with complete settled evidence and confirmed cleanup; ambiguous reservation remains charged until explicit operator reconciliation. Default proposed whole-workflow budget 16 requests, max 8 per attempt, 4096 requested output tokens/request, 1 repair per task. User may choose lower or explicitly approve higher bounded budget; total input/billing tokens not guaranteed by request cap. No automatic replay on restart, no automatic retry for unknown/transport failure. Durable intent and attempt ID precede execution. Kill/restart/cleanup uncertain -> RECOVERY_REQUIRED and no further model calls until operator reconciliation; do not claim native SDK session continuation. Re-check approved original working tree before run/resume/export; mismatch -> STALE and new approval/rebase workflow, not overwrite.

### 6.4 Checkpoint and scope

Initial head is exact approved existing source snapshot; current task sees cumulative source but writes only its approved task files. Runtime verifies catalog and exact read/write paths independently, worker exporter compares all nonwritable files to baseline hashes. No symlinks, hardlinks, hidden/dependency paths, special files, path traversal or implicit scope expansion. Keep 12-file/8 KiB/64 KiB bounds initially. Checkpoint manifest contains sorted relative paths, bytes hashes, parent checkpoint and provenance. Review diff between initial and selected head, with hash and stale-source flag. Rewind is a private pointer operation only; cannot reverse external effects, and none are authorized in this slice.

## 7. Implementation order and gates

| Work ID | Deliverable | Depends | Stop/go acceptance |
|---|---|---|---|
| W1 | Freeze shared contracts, migration, durable state and budget reservation; retain current commands. | Reviewed spec | Migration, failure/unknown, concurrent reservation and restart unit tests. |
| W2 | Implement generic verifier interface and first Python oracle adapter, protected manifest, bounded worker and property support. | W1 | Passing/failing/unknown and malicious-output controls, deterministic seed replay. No API. |
| W3 | Extend existing runtime snapshot adapter with full read scope and narrow write scope; private checkpoint store and evidence binding. | W1 | Unauthorized edit and artifact tamper controls; native fixture using retained SDK, no API. |
| W4 | Implement sequential DAG scheduler on shared engine; cumulative regression, repair policy, atomic promote, rewind/export. | W2,W3 | Two-task deterministic integration: pass chain, predecessor regression, budget/circuit stop, crash recovery, rewind. |
| W5 | Consolidated acceptance runner, concise evidence summary, regression and compatibility; document commands. | W4 | Single offline + isolated deterministic command passes, no credentials; optional CI for offline only, no automatic live inference. |
| W6 | One authorized live multi-task existing-project acceptance, after W5 and operator approves manifest/quota. | W5 | Actual SOFIE receipts; no external model; independent checks at every promotion; final report and unchanged host source. No causal performance claim. |

W2/W3 may be developed independently after contracts freeze, but merge only with shared contract tests. Keep repository updates coherent; prefer one reviewable milestone over a new user command after each internal edit. Do not execute W6 automatically on push. If W5 blocks, fix using logs and repeat the deterministic gate, not repeated live quota consumption.

## 8. Proposed user experience (not implemented)

One local acceptance entry point (name to be finalized): `python3 -m unittest discover -s tests -p 'test_sofie*.py'` plus a consolidated runner that executes credential-free native/verifier/workflow acceptance and prints a compact summary. The user should only run the consolidated gate for this milestone.

Operational flow: existing `spec new/show/approve` -> prepare/check/approve acceptance manifest -> one `spec execute` operation with model/budget/scope confirmation -> `spec status`/checkpoint list -> review diff/export/rewind. Exact CLI spelling finalized at W1; avoid breaking existing commands. No placeholder paths in operator acceptance instructions. Future host apply must have separate spec, conflict and crash review.

## 9. Release decision and remaining risks

Proceed to W1 after operator reviews this corrected spec. Acceptance is not merely test count. Exit requires W1–W5 deterministic gates, then one explicitly authorized W6 live demonstration. Independent oracle adequacy remains a human responsibility. Python candidate may behave adversarially or exploit a container/runtime flaw; functional test evidence is not a hardened tenant boundary. Dedicated runtime distribution, general repository shell/test support, precise drift analysis, institutional deployment and full adaptive routing remain open. The original G0/G1/G2/G3 release gates remain unclosed. Do not report Kiro parity, improved SWE-bench score, or production readiness. No application source code modified by this specification document.
