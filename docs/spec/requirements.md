# SOFIE — Master requirements specification

**Version:** 0.1.0-draft | **Date:** 2026-12-15 | **Status:** proposed, not yet approved or implemented.
**Authority:** [project charter](../../README.md). All seven capability groups are mandatory for production release. This draft establishes the requirements and acceptance contract; Phase 0 must validate feasibility, resolve open questions and approve quantitative targets before implementation commitments.

## 1. Product and scope

SOFIE is a college-standardized, CLI-first agentic software engineering framework built over OpenCode. Its mission is to extract the maximum reliable engineering capability from approved SOFIE models, provide Kiro-level functionality, and demonstrate measurable improvement over pinned unmodified OpenCode. It is not a new model, general chatbot, custom IDE, or independent rewrite of OpenCode. The CLI and shared runtime are primary; cloud sessions must be accessible through supported clients. The seven groups remain in release scope even when staged.

Actors: student/researcher, project maintainer, instructor/reviewer, platform operator, security/governance administrator. A user can hold more than one role but permissions remain explicit. Projects and sessions belong to an authorized institutional principal or team. Trust boundaries include workstation, remote execution environment, inference endpoint, institutional identity, extension packages and external tools.

Normative language: MUST is a release requirement, SHOULD is a preferred default subject to documented evidence. Each requirement has a stable ID and acceptance condition. PASS requires independent evidence; FAIL means demonstrated violation; UNKNOWN means missing/inconclusive evidence. UNKNOWN never counts as verified. Requirements cannot be silently removed or waived; any agreed change is versioned and re-reviewed.

## 2. Core platform and adaptive harness

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| CORE-01 | Expose CLI for login, init, interactive/noninteractive work, spec workflow, sessions, configuration and status. | Scripted CLI smoke tests and documented exit codes; interactive and batch paths operate on same project/session contract. |
| CORE-02 | Reuse OpenCode at a pinned supported revision; keep SOFIE-specific logic separated where viable. | Dependency provenance and license inventory; executable extension-boundary decision; no unexplained core modifications. |
| CORE-03 | Restrict all inference to institution-approved SOFIE deployments, including auxiliary operations and subagents. | All model requests accounted for at approved gateway; denied unavailable/unapproved model and endpoint paths fail closed in tested environments. |
| CORE-04 | Maintain an approved model catalog with exact deployment IDs, revision/quantization, protocol, context, tool support and quotas. | Qualification record per enabled deployment; unknown capabilities not presented as supported. |
| CORE-05 | Provide explicit model selection and policy-controlled adaptive routing. | User-pinned benchmark model never changes silently; each routing decision has reason, model identity and budget record. |
| CORE-06 | Use model-aware context budgets, ordered instructions, tool schema management and compaction. | Paired retention/overflow/tool accuracy experiments; mandatory constraints and evidence remain retrievable; over-limit requests handled explicitly. |
| CORE-07 | Validate tool inputs/outputs, classify errors and apply bounded retries. | Valid/invalid/timeout/partial-success fixtures; no unbounded retries or automatic replay of uncertain non-idempotent actions. |
| CORE-08 | Track per-run time, token, step and tool budgets, including child and auxiliary work. | Enforced cancellation/limit handling, clear accounting; missing usage distinguished from zero. |
| CORE-09 | Recover session and task state after interruption, process restart or transient infrastructure failure. | Fault injection demonstrates state reconciliation; ambiguous side effects require review before retry. |
| CORE-10 | Record deterministic provenance for actions and results. | Run manifest identifies project revision, policy/model/harness versions, action IDs, outputs and artifact digests; redacted export. |
| CORE-11 | Separate model suggestions from trusted verification and state transitions. | A model message claiming success cannot mark a task or spec verified; independent evaluator controls completion. |
| CORE-12 | Maintain portable versioned public contracts across supported clients and upgrades. | Contract compatibility suite, migration fixtures and documented version support. |

## 3. Mandatory group 1 — Specification-driven engineering

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| SPEC-01 | Convert user intent into stable, versioned requirements with actors, scope, constraints, acceptance conditions and assumptions. | Fixture yields uniquely identified, parseable requirements; no orphan or duplicate IDs. |
| SPEC-02 | Analyze contradictions, ambiguity, gaps, infeasibility, testability and security implications before implementation. | Seeded defects are detected and reported with evidence and proposed resolutions; unresolved critical issues block build. |
| SPEC-03 | Derive design from approved requirements, including interfaces, dependencies, risks and alternatives. | Traceability checker finds every requirement covered or explicitly unresolved; design revision linked to requirements hash. |
| SPEC-04 | Generate actionable task DAG with dependencies, scope, tests, and evidence expectations. | Reject cycles, missing dependencies and tasks without acceptance mappings. |
| SPEC-05 | Require configured approval gates for requirements, design and plan; authorized policy may preapprove low-risk workflows. | Stale approval or changed input invalidates downstream approval; approval actor/time/revision recorded. |
| SPEC-06 | Execute tasks in dependency order and preserve scope. | A dependent task cannot begin before its prerequisites meet configured gates; scope changes create reviewable amendments. |
| SPEC-07 | Detect spec/code drift and propagate changes through traceability. | Editing a requirement marks dependent design/tasks/tests stale and identifies impacted work; unrelated evidence preserved. |
| SPEC-08 | Support human editing, diffs, review and export of spec files. | Version history survives reload; malformed documents yield actionable diagnostics, not silent overwrite. |

## 4. Mandatory group 2 — Correctness

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| COR-01 | Map testable requirements to executable acceptance tests and properties; document untestable claims. | Traceability matrix includes requirement, test/property, evaluator and evidence status. |
| COR-02 | Generate varied inputs for property-based tests, shrink counterexamples where supported, record seeds and generator versions. | Seeded fault produces reproducible counterexample; rerun with recorded seed reproduces failure for deterministic fixture. |
| COR-03 | Run independent tests in controlled environments and preserve command, exit code, artifacts and revision. | Fake model claims and stale results cannot pass; timeout/infra errors classified separately. |
| COR-04 | Require regression, negative and boundary tests appropriate to requirements. | Known mutants/negative fixtures rejected; test coverage alone not accepted as proof. |
| COR-05 | Distinguish PASS, FAIL, UNKNOWN and non-applicable only with approved rationale. | Spec completion blocked by mandatory unresolved or failed acceptance evidence. |
| COR-06 | Invalidate evidence on relevant code/spec/test/environment change. | Change fixture demonstrates stale detection and selective rerun. |
| COR-07 | Support review of evaluator changes and prevent agents weakening independent acceptance tests without approval. | Protected evaluator modifications rejected or escalated; original evaluator remains reproducible. |

## 5. Mandatory group 3 — Agents, steering, skills

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| AGT-01 | Support versioned custom agents with explicit role, tools, scope, model policy and budgets. | Agent definitions validate; unavailable capabilities fail clearly; agent cannot expand inherited authority. |
| AGT-02 | Load institutional, project and task steering with deterministic precedence and provenance. | Conflict fixture reports applied policy and source; user instructions cannot override managed security rules. |
| AGT-03 | Discover, activate and version reusable agent skills, with scoped instructions and tools. | Install/load/unload skill fixture and audit of invoked version; untrusted skill cannot bypass policy. |
| AGT-04 | Delegate bounded tasks to subagents, with parent/child state and evidence correlation. | Child budget inherited; result linked to task; parent can cancel; failures propagated without false completion. |
| AGT-05 | Coordinate concurrent work with conflict detection and isolated worktrees or equivalent mechanisms. | Overlapping edits cannot silently overwrite; reviewed merge and verification required. |
| AGT-06 | Allow role-specific planning, implementation, review and research without external LLM inference. | All role requests attributed to approved deployment, including research/tool integrations. |

## 6. Mandatory group 4 — Cloud sessions

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| CLD-01 | Create institution-hosted, authenticated, isolated workspaces and execution sessions. | Distinct principals cannot access each other's workspace, credentials, artifacts or events without authorized sharing. |
| CLD-02 | Continue authorized background tasks after client disconnect within explicit time/resource policy. | Disconnect/reconnect fixture observes continued progress or policy stop, with correct state. |
| CLD-03 | Resume the same session from CLI and supported remote client interfaces. | Client switching retains session ID, messages, spec/task status and evidence; no duplicate execution. |
| CLD-04 | Persist session/task/event state and checkpoint artifacts with retention controls. | Worker restart restores durable state; loss/recovery behavior documented and tested. |
| CLD-05 | Support cancellation, pause, resume, quotas, scheduling and cleanup. | Resource cap and cancellation terminate scoped work; cleanup preserves authorized evidence. |
| CLD-06 | Surface remote status, progress and failures to users without exposing other tenants. | Reconnect retrieves authorized event history from cursor; error and terminal state consistent across clients. |

## 7. Mandatory group 5 — Hooks, powers, MCP

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| EXT-01 | Provide lifecycle hooks for relevant spec, task, file, tool and session events with documented ordering. | Trigger fixture proves ordering, duplicate handling, timeout and failure semantics. |
| EXT-02 | Support versioned installable capability bundles (powers) comprising instructions, skills, tools, hooks and integrations. | Manifest/dependency validation, version pin, reviewed install, activation and rollback. |
| EXT-03 | Support MCP discovery and tool invocation with explicit authorization and timeouts. | Approved mock MCP tools work; denied/failed integrations do not execute or silently succeed. |
| EXT-04 | Treat tool output, retrieved content and third-party extension instructions as untrusted data. | Injection fixtures cannot bypass approval/policy or disclose secrets; allowed tasks still function. |
| EXT-05 | Record extension provenance, granted capabilities and event receipts. | Every invocation attributed to versioned bundle/connector and principal; revocation prevents subsequent use. |
| EXT-06 | Bound automation loops and prevent uncontrolled side effects. | Recursion, concurrent triggers and retries are limited; side-effectful actions respect policy and approval. |

## 8. Mandatory group 6 — Permissions, exclusions, checkpoints

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| SEC-01 | Enforce institutional deny policy independently of model and user-editable config. | Adversarial configuration and tool fixtures fail closed; deny precedence documented. |
| SEC-02 | Implement scoped allow/ask/deny decisions for tools, shell, paths, network and sensitive actions. | Authorized and unauthorized fixtures verify behavior; unattended execution never implies unrestricted approval. |
| SEC-03 | Support .sofieignore and managed sensitive-path exclusions covering direct access, indexing, model context and tools. | Protected files cannot be retrieved via alternate path or supported access route in enforced sandbox; document platform boundaries. |
| SEC-04 | Keep API keys and credentials in scoped secret stores or protected runtime env, never in model context, repo or ordinary logs. | Secret canary and redaction tests; no unauthorized access or transmission. |
| SEC-05 | Create checkpoints and inspect diffs before/after changes; support authorized rewind. | Restore fixture recovers intended workspace/session state and identifies non-reversible external effects. |
| SEC-06 | Separate execution environment, tenant data and network destinations; enforce least privilege. | Isolation suite includes filesystem, processes, credentials and network; loopback-only smoke test is not full isolation proof. |
| SEC-07 | Audit approvals, tool actions, policy decisions and failures without retaining unnecessary sensitive content. | Tamper-evidence/integrity checks and authorized audit retrieval; redaction and retention tests. |
| SEC-08 | Secure installation/update and dependency provenance. | Verified version/artifact, license notices, SBOM/dependency review, rollback; no automatic untrusted plugin execution. |

## 9. Mandatory group 7 — Institutional rollout and governance

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| GOV-01 | Integrate approved institutional authentication and identity lifecycle. | Login, expiration, logout, revoked principal and role-change fixtures. |
| GOV-02 | Support centrally managed versioned policies, templates, steering, skills and model access. | Admin publishes policy; clients apply correct revision; offline/expired policy behavior explicit. |
| GOV-03 | Enforce model quotas, concurrent sessions and resource allocation per authorized scope. | Concurrent allocation and limit tests; reservations reconciled after failure. |
| GOV-04 | Provide usage reports by model, user/project/team and operation kind under privacy rules. | Reconcile sample usage with gateway receipts; unknown tokens not recorded as zero. |
| GOV-05 | Provide administrator/reviewer access controls, audit search, export and retention. | Role matrix and data access tests; no cross-tenant leakage. |
| GOV-06 | Publish versioned onboarding, standard workflows, support, incident response and upgrade documentation. | Pilot users follow installation and spec workflow with documented outcomes; maintainers can rollback. |
| GOV-07 | Support staged rollout with compatibility and reproducibility. | Pilot review, migration rehearsal, rollback and production-readiness signoff. |

## 10. Research and quality requirements

| ID | Requirement (MUST) | Acceptance condition |
|---|---|---|
| RES-01 | Establish unmodified pinned OpenCode baseline using approved SOFIE models, identical tasks and evaluation. | Reproducible manifest, raw sanitized evidence, all attempts recorded. |
| RES-02 | Measure harness improvements using paired controlled experiments and independent holdout tasks. | Predeclared metrics/thresholds, uncertainty, failures and ablations reported; no claim without evidence. |
| RES-03 | Track correctness, tool reliability, token/time cost, recovery, spec coverage and safety separately. | Recompute published summaries from evidence; missing data explicit. |
| RES-04 | Demonstrate improvement over baseline without unacceptable correctness or security regressions. | Reviewed quantitative target fixed after baseline, before holdout; security release gates all pass. |
| RES-05 | Keep research reproducible: pin models, dependencies, tasks, evaluator, budgets and environment. | Reproduction by another operator or documented limitation; provenance hashes verified. |
| NFR-01 | Bound resource use; degrade gracefully on model or infrastructure failure. | Stress tests and error categories; no uncontrolled background execution. |
| NFR-02 | Maintain accessible, clear CLI output and machine-readable status. | Human walkthrough and JSON contract fixtures; consistent nonzero failure exit. |
| NFR-03 | Retain upstream license and assess dependency/model/data licensing. | Reviewed inventory, notices and distribution approval. |
| NFR-04 | Provide observability with privacy-preserving redaction and stable IDs. | Correlated request/task/tool logs, redacted metrics and tested alerting. |
| NFR-05 | Maintain testability and upgrade compatibility. | CI test gates, contract suite, rollback/migration evidence. |

## 11. Open requirements questions

Institutional decisions required: approved model inventory/serving protocols, authentication system and responsible operator; deployment hosts and resource policy; privacy/retention and authorized sharing; supported client list (CLI and remote API required, GUI delivery timing to agree); institution's approval policy, licensing/distribution and release SLOs. Clarify with sponsor before P0 exit. Quantitative performance target and pilot cohort are deliberately not invented. Requirements analysis is preliminary and must be reviewed against Kiro's public docs and actual institutional needs.

Reference scope: [Specs](https://kiro.dev/docs/specs/), [requirements analysis](https://kiro.dev/docs/specs/analyze-requirements/), [correctness](https://kiro.dev/docs/specs/correctness/), [custom agents](https://kiro.dev/docs/custom-agents/), [steering](https://kiro.dev/docs/steering/), [skills](https://kiro.dev/docs/skills/), [cloud sessions](https://kiro.dev/docs/cloud-sessions/), [hooks](https://kiro.dev/docs/hooks/), [powers](https://kiro.dev/docs/powers/), [MCP](https://kiro.dev/docs/mcp/), [permissions](https://kiro.dev/docs/permissions/), [ignore](https://kiro.dev/docs/kiroignore/), [checkpoints](https://kiro.dev/docs/checkpoints/), [enterprise onboarding](https://kiro.dev/docs/enterprise/getting-started/), [governance](https://kiro.dev/docs/enterprise/governance/), [monitoring](https://kiro.dev/docs/enterprise/monitor-and-track/). These are product reference links supplied in project discussions, not a completed parity audit.
