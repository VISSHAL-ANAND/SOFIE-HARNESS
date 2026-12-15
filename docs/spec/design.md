# SOFIE — Master architecture and engineering design

Version 0.1.0-draft | 2026-12-15 | Status: proposed, pending P0 qualification.
Requirements: [requirements.md](requirements.md). Delivery: [tasks.md](tasks.md). Verification: [verification.md](verification.md).

## 1. Architectural intent

SOFIE owns engineering protocol, verified state, policy and model-aware adaptation; OpenCode owns reusable agent runtime, tools, sessions and execution infrastructure where validated. Prefer embedded SDK plus trusted extensions as an experimental candidate, not an irreversible decision. Use a minimal patch only if a required capability cannot be provided through tested public contracts. No independent model-training or full OpenCode rewrite is planned.

```mermaid
flowchart TD
  U[CLI / supported remote clients] --> C[SOFIE application API]
  C --> S[Specification and task engine]
  S --> V[Independent verification service]
  S --> A[Adaptive harness controller]
  A --> R[OpenCode runtime adapter]
  R --> T[Scoped tool execution and MCP]
  R --> G[Approved SOFIE inference gateway]
  G --> M[Institution-hosted model deployments]
  P[Institutional identity and policy] --> C
  P --> G
  P --> T
  Q[Workspace and session manager] --> R
  Q --> T
  S --> E[Durable evidence and workflow store]
  V --> E
  R --> E
  G --> E
  E --> O[Authorized usage and audit views]
```

Arrows show logical dependencies and event flows, not an approved deployment topology. Model-generated text is never a policy decision or verification receipt.

## 2. Component responsibilities and reuse decisions

| Component | Responsibility | Candidate reuse | Requirement coverage |
|---|---|---|---|
| CLI/application service | Commands, project/session IDs, authenticated client API, JSON outputs | OpenCode CLI UX and SDK client patterns; SOFIE commands owned by project | CORE-01, CORE-12, NFR-02 |
| Spec engine | Intake, analysis, approvals, revision/hash, traceability, task DAG, drift | New SOFIE module | SPEC-01–08 |
| Verifier | Independent executable tests, properties, reproducible receipts, evaluation status | Language-native testing frameworks; SOFIE evidence contract | COR-01–07, CORE-11 |
| Adaptive controller | Budget, context selection, model/agent routing, failure handling | Extend tested hooks and runtime behavior; no duplicate loop by default | CORE-04–09, AGT-04–05 |
| Runtime adapter | Stable SOFIE interface around pinned OpenCode | Promise SDK and plugins candidate; Effect SDK/minimal fork alternative | CORE-02, CORE-10, CORE-12 |
| Agent/extension registry | Definitions, skills, steering, hooks, powers, MCP authorization | Extend OpenCode agent, tool and plugin registries; build power manifest | AGT-01–06, EXT-01–06 |
| Policy/execution boundary | Scoped authorization, path/network/process boundaries, secrets | Reuse verified permissions/snapshots; enforcement outside prompts; sandbox separate | CORE-03, SEC-01–08 |
| Gateway/catalog | Approved model resolution, requests, credentials, usage, quotas | Reuse compatible provider if actual protocol validated; institutional gateway adapter | CORE-03–05, GOV-03–04 |
| Session manager | Local/remote run ownership, lifecycle, durable storage, client reattach | SDK sessions/worktrees where proven; cloud control plane new or adapted | CLD-01–06 |
| Institutional control plane | Identity, policy/skills publishing, quotas, audit and rollout | Integrate actual college services after inventory | GOV-01–07 |
| Experiment harness | Baseline, paired evaluation, ablations and evidence manifests | Existing research fixture plus independent evaluators | RES-01–05, NFR-01–05 |

The primary runtime decision must compare plugin-only, embedded SDK and minimal fork in executable probes. Evaluate ability to enforce all mandatory transitions, persistent restart, tool interception, dependency upgrades, cloud compatibility and policy boundaries. Document alternatives rejected and maintenance cost in an ADR.

## 3. Engineering protocol and state machines

Spec lifecycle: DRAFT → ANALYZING → NEEDS_RESOLUTION or REQUIREMENTS_REVIEW → REQUIREMENTS_APPROVED → DESIGN_REVIEW → DESIGN_APPROVED → PLAN_REVIEW → PLAN_APPROVED → EXECUTING → VERIFYING → VERIFIED. FAILED, BLOCKED, PAUSED and STALE are explicit states where appropriate. Human approval or versioned institutional preapproval applies at each configured gate. A changed requirements hash invalidates dependent design, tasks and approval; a changed task invalidates only affected evidence where safely attributable. No model can set VERIFIED directly.

Task lifecycle: PENDING → READY → RUNNING → VERIFYING → VERIFIED; with BLOCKED, FAILED, CANCELLED, STALE and RECOVERY_REQUIRED transitions. READY requires approved spec/design/plan and verified dependencies. Parallel execution uses non-overlapping authorized workspaces or declared locks. The scheduler assigns a task with immutable input revision, resource budget and lease. The independent verifier checks outputs; commit of verified evidence and task transition must be atomic in the authoritative state store. Partial work is not silently marked complete.

Action lifecycle: PROPOSED → AUTHORIZED or DENIED → STARTED → SUCCEEDED/FAILED/CANCELLED/UNKNOWN. A durable intent and action ID precede effects where possible. Store idempotency key for eligible operations; after crash, reconcile receipts and inspect resulting state. Unknown external effects stop automatic replay; human review or safe reconciliation required. Checkpoints cannot promise reversal of emails, deployments, network writes or other external side effects.

Session lifecycle: CREATED → ACTIVE → IDLE / PAUSED / WAITING_APPROVAL / RECOVERY_REQUIRED → COMPLETED / FAILED / CANCELLED. Session completion is distinct from spec verification. Reconnect reads authorized event history from cursor; deduplicate events by stable ID/sequence, reconcile worker lease, then subscribe. Cloud worker ownership is exclusive per execution lease; stale worker cannot publish authoritative transitions after lease loss.

## 4. Logical interfaces (proposed, not implemented)

The following are application contracts, not claimed OpenCode method signatures. Use validated schema definitions and version every boundary.

- SpecService: create(intent, project), analyze(specRevision), approve(revision, actor, decision), design(requirementRevision), plan(designRevision), amend(revision, changes), status(specID).
- TaskScheduler: ready(specRevision), claim(taskID, lease), execute(taskID, policy, budget), pause/cancel, reconcile(runID).
- RuntimeAdapter: startSession(project, model, policy), submit(session, input), events(session, cursor), interrupt, checkpoint, close; capability flags for unavailable contracts.
- ModelGateway: resolve(approvedDeploymentID, operationKind), authorize(principal, project, budget), infer(requestID, deployment, request), receipt(requestID); reject unapproved requests; return known/unknown usage separately.
- VerificationService: run(acceptanceID, immutableInputs), evaluate(receipts), invalidate(changeSet), exportEvidence(runID).
- PolicyEngine: evaluate(principal, action, resource, policyRevision, scope), record decision; external enforcement checks authoritative decision.
- ExtensionRegistry: resolve(versioned manifest), validate, grant scoped capabilities, activate/deactivate/revoke, record invocation.
- WorkspaceService: create(owner, revision, policy), attach(session), checkpoint, restore, terminate; no cross-tenant access.
- EvidenceStore: append(event), commitTransition(expectedRevision, events), readAuthorized(cursor), exportRedacted.

CLI proposal: `sofie login`, `sofie init`, `sofie`, `sofie spec new|analyze|approve|design|plan|status`, `sofie build`, `sofie verify`, `sofie agents|skills|powers|models`, `sofie session list|resume|cancel`, `sofie checkpoint|rewind`, `sofie usage`. Interactive slash commands may mirror CLI. No names are implemented yet. Each command supports documented errors, machine-readable output where meaningful, and nonzero exit for unmet acceptance.

## 5. Data contracts and project layout

```text
.sofie/
  config.json
  steering/
  agents/
  skills/
  hooks/
  powers/
  specs/<spec-id>/
    requirements.md
    design.md
    tasks.md
    acceptance-tests.md
    manifest.json
  .sofieignore  # project-level discovery convention to finalize
```

Human-authored specs are versionable documents with structured stable IDs; authoritative runtime state is separately persisted, not inferred from Markdown checkboxes. Suggested manifest: schemaVersion, specID, revision, requirementsHash, designHash, planHash, approvalRefs, policyRevision. Requirement record: id, statement, rationale, priority, dependencies, acceptanceIDs, source, status. Task: id, specRevision, requirements, dependsOn, scope, acceptanceIDs, state, lease, runRefs. Evidence: id, runID, requirementID, evaluatorID/version, inputDigest, workspaceRevision, environmentDigest, command, result, exitCode, artifactDigests, seed, timestamps, status. Model receipt: requestID, sessionID, taskID, parentID, operationKind, exact deployment identity, input/output/cache usage (nullable), latency, termination reason, error class. Keep only minimum required content and segregate sensitive records. Record correlation IDs, not secret payloads.

Store choices: local SQLite with explicit durable path is the initial candidate; shared remote database and durable queue are candidates only if concurrency/tenant needs justify them. A single authoritative task store owns optimistic revisions and transactional transitions. Separate artifact store with digest validation and tenant scope; use Git for reviewed spec/code and sanitized research evidence, not live sessions or credentials. Migrations versioned and reversible where feasible; backup/restore rehearsal required.

## 6. Adaptive harness research design

Context: preserve authoritative steering and requirement IDs in external state, assemble task-relevant repository context with provenance, measure token budgets against qualified deployment. Compare original OpenCode with selective tool definitions and calibrated compaction; retain requirement/evidence retrieval after compaction. If context overflow occurs, record it, compact or shrink according to tested policy, never silently discard critical instructions. Cache metrics distinguished from token estimates. Existing upstream ordering and compaction are reused unless experiments justify modifications.

Tools: validate input schemas, output types and tool identity. Use structured errors for transport, invalid args, denied action, tool failure, timeout, unknown side effect, evaluator failure. Bound repair attempts and count them against budgets. Test edit/write vs patch by exact deployment, not name heuristics. Read-only concurrency allowed with policy; writes need conflict handling. Avoid letting tools overwrite acceptance criteria or evidence.

Routing: model catalog contains approved deployment identities, measured capabilities, availability and quotas. Explicit benchmark selection locks identity and disables adaptive switches. Normal runs may choose qualified SOFIE models for roles based on complexity/capability/budget, with reason and receipt; no external model fallback. Auxiliary title, summary, generation and delegation count toward usage. Routing is a research hypothesis until tested. If no authorized deployment can satisfy constraints, block with actionable reason.

Recovery: reuse session events, snapshots and tool receipts where contract proven; record task lease and checkpoints; classify unknown side effects. On restart recover spec revision, reconcile runtime, validate workspace and evidence before resuming. Independent verification runs even if model reports success.

## 7. Security, governance and cloud architecture

Trust boundaries: client authentication; application control plane; workspace execution sandbox; model gateway; artifact/evidence store; approved connectors. Assume user repository content, model text, retrieved web pages, tool outputs and third-party extensions can contain untrusted instructions. Policies must be enforced by trusted components, not by prompt compliance.

Proposed precedence: managed deny > managed scoped authorization/approval constraints > project policy > user/task preferences. Deny defaults for unavailable/unknown policy-sensitive action; policy snapshot bound to run and revocation checked as required. Capability grants are scoped to principal/project/session/tool/path/destination/time. Filesystem boundaries cover resolved paths and allowed mounts; sensitive exclusions also apply to indexing, prompt construction and artifact exports. Use separate credentials per role, short-lived tokens where available, and redact telemetry. Avoid exposing gateway keys inside model-accessible execution environments. Limit outgoing network connections to approved task destinations; model inference must go only through approved SOFIE gateway. An isolated loopback test is not a proof of tenant isolation. Verify actual isolation via controlled acceptance tests before rollout.

Cloud architecture candidate: authenticated API receives jobs, scheduler allocates isolated workspace and worker lease, worker hosts runtime adapter, persists events and evidence, gateway applies model quotas. CLI and supported remote client attach to same session. Worker disconnect and client disconnect are different conditions; jobs continue only within explicit authorization/budget. Protect against cross-tenant event/asset access, stale leases, unauthorized workspace mounts, and insecure package install. Use approved institutional compute, identity and storage, not a chosen external cloud by default. Hosted jobs, orchestration technology and storage choices remain undecided.

Governance: centrally version policy, model catalog, templates, steering, skills and powers. Publish role matrix; scope student, maintainer, instructor and operator privileges. Enforce quota reservations with reconciliation. Dashboards/CLI reports distinguish model usage from estimated cost; allow authorized aggregate analysis without raw prompts. Maintain retention, audit access, incident procedure, signed or otherwise verifiable releases, rollback, license inventory and onboarding.

## 8. Failure and operational cases

| Condition | Expected behavior |
|---|---|
| No approved model / gateway unavailable | BLOCKED or bounded policy-approved SOFIE retry; no external fallback |
| Plugin not ready | bounded readiness wait, then fail with missing component |
| Invalid schema / tool call | reject before effect; bounded correction |
| Uncertain write or external effect | RECOVERY_REQUIRED; reconcile before retry |
| Agent claims completion, test fails | task FAILED or VERIFYING; spec not VERIFIED |
| Requirements revised | impacted approvals and evidence STALE |
| Client disconnect | authorized cloud job continues until stop/limit; reconnect same ID |
| Worker crash | lease reconciliation and durable state reload |
| Revoked identity / denied tool | enforce policy; audit and stop affected operation |
| Missing evaluator/usage data | UNKNOWN, not PASS or zero |
| Upstream upgrade breaks contract | compatibility gate rejects release; roll back pin |

## 9. Implementation constraints and unresolved decisions

Current pinned upstream v2.5.1 commit d98c6c183c72d0f9aa66108721b2a27c04936df2. Initial source inspection confirms SDK session/events, provider transformations, hooks, default in-memory DB and readiness concerns. Full SDK integration is not yet verified. TypeScript/Bun candidate for adapters to match upstream; use Python standard library and suitable language-specific property test tools in research. Do not commit to React, Redis, PostgreSQL, Kubernetes or additional services without actual requirements and evidence. No live SOFIE benchmark, isolation certification, throughput target or final architecture decision exists.

Required ADRs: extension boundary, model protocol/catalog, spec format/state store, evaluator isolation, cloud worker model, policy/identity/secret boundaries, upgrade/licensing, quantitative acceptance targets. Each ADR includes context, alternatives, experiment evidence, decision, consequences and reversal conditions. Approve at P0 exit; update on new evidence.
