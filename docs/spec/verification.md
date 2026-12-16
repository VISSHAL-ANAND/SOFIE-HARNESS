# SOFIE — Verification and research evaluation specification

Version 0.1.0-draft | 2026-12-15 | Status: proposed; all release acceptance cases unexecuted.
Normative source: [requirements](requirements.md). Architecture: [design](design.md). Delivery: [tasks](tasks.md).

## 1. Acceptance semantics and evidence

A requirement is PASS only when every applicable acceptance case has passed using the approved evaluator and current immutable input revisions. A FAIL is an observed violation. UNKNOWN includes missing, skipped, stale, inconclusive and infrastructure-failed evidence. Non-applicability requires documented reviewer authorization and may not waive a mandatory capability. No model output, generated test file, screenshot, coverage number or process exit alone constitutes complete acceptance. Passing a finite property-based test suite does not prove universal correctness.

Use independent expected outcomes and protected tests. Record test/evaluator version, command, environment, code/spec/policy revisions, exact model deployment and settings when relevant, input fixture ID/hash, seed, timestamps, exit/termination status, assertion results, artifact digest and reviewer. Use monotonic clocks for durations. Report actual tool calls and inference receipts, not model claims. Preserve sanitized evidence, exclude secrets and private prompts, restrict raw sensitive data by institutional policy.

For each test below the case ID is the requirement ID prefixed by AC-. All 70 rows begin UNKNOWN; existing preliminary evidence cannot be promoted to release acceptance without satisfying the full case. Grouped harnesses may execute several cases, but each requirement receives its own verdict.

## 2. Acceptance matrix

| Requirement | Independent acceptance scenario | Initial verdict |
|---|---|---|
| CORE-01 | CLI init, interactive and batch session, spec/status commands; assert documented exit codes and shared project/session identity. | UNKNOWN |
| CORE-02 | Check exact dependency pin, license notices, adapter provenance and approved extension ADR against actual source/build. | UNKNOWN |
| CORE-03 | Exercise primary, title, compaction, generate and delegation with approved/unapproved/missing deployment; assert approved gateway receipts and fail-closed policy. | UNKNOWN |
| CORE-04 | Load approved inventory; reject incomplete/unknown model capability declarations; compare catalog to qualification receipts. | UNKNOWN |
| CORE-05 | Run pinned benchmark selection and policy-controlled routing; verify identity consistency, routing reasons and budget records. | UNKNOWN |
| CORE-06 | Context pressure fixtures with planted requirement IDs, facts and evidence; verify retention/retrieval, overflow handling and measured token usage. | UNKNOWN |
| CORE-07 | Valid, malformed, denied, timeout and uncertain mutation calls; assert validation, bounded retries and no blind replay. | UNKNOWN |
| CORE-08 | Exhaust time/token/step/tool budgets including child and auxiliary work; verify stop and actual/unknown accounting. | UNKNOWN |
| CORE-09 | Kill/restart at task/tool boundaries; reconcile state and checkpoints; uncertain effects become recovery-required. | UNKNOWN |
| CORE-10 | Verify manifest links action IDs, digests, project revision, models, policy and outcomes; export redacted receipts. | UNKNOWN |
| CORE-11 | Simulated model asserts completion with failing independent test; task must not verify. | UNKNOWN |
| CORE-12 | Compatibility test two supported client/contract versions and migration/rollback fixtures. | UNKNOWN |
| SPEC-01 | Generate spec for fixed intent; parser rejects missing/duplicate IDs and missing acceptance conditions. | UNKNOWN |
| SPEC-02 | Seed contradiction, ambiguity, omission, infeasibility and untestable statement; compare analysis against reviewed expected issue labels; critical unresolved blocks build. | UNKNOWN |
| SPEC-03 | Design fixture linked to approved requirement hash; detect missing mapping and stale design. | UNKNOWN |
| SPEC-04 | Validate task DAG; reject cycle, missing dependency, orphan acceptance mapping. | UNKNOWN |
| SPEC-05 | Try unapproved and stale revisions; verify gate, actor/time/hash and scoped preapproval. | UNKNOWN |
| SPEC-06 | Try run before dependency verified and outside task scope; reject, amend and review. | UNKNOWN |
| SPEC-07 | Change one requirement; check affected design/task/test/evidence becomes stale and unrelated entries preserved. | UNKNOWN |
| SPEC-08 | Human edits/reviews/exports spec; restart preserves revision; malformed edits produce diagnostics. | UNKNOWN |
| COR-01 | For testable requirement, map executable test/property and evaluator; flag untestable requirement explicitly. | UNKNOWN |
| COR-02 | Property generator exercises seeded bug, shrinks where supported, stores seed; reproduce counterexample. | UNKNOWN |
| COR-03 | Run passing, failing and timed-out independent commands; verify receipts, artifacts and distinction from infrastructure error. | UNKNOWN |
| COR-04 | Regression, boundary and negative fixtures reject known mutants; coverage alone cannot pass. | UNKNOWN |
| COR-05 | Inject mandatory FAIL/UNKNOWN and unapproved N/A; spec completion blocked. | UNKNOWN |
| COR-06 | Change relevant code/spec/test/environment; evidence stale and affected tests rerun before pass. | UNKNOWN |
| COR-07 | Attempt to weaken protected acceptance test without approval; reject/escalate and preserve original evaluator. | UNKNOWN |
| AGT-01 | Validate role/model/tools/scope/budget manifest; invalid definition or widened authority rejected. | UNKNOWN |
| AGT-02 | Conflicting institutional/project/task instructions; verify precedence, provenance and managed-policy enforcement. | UNKNOWN |
| AGT-03 | Install/load/unload versioned skill; verify invocation receipt and deny out-of-scope capability. | UNKNOWN |
| AGT-04 | Parent delegates bounded child task; verify inherited budget, linked receipts, cancellation and failed-child propagation. | UNKNOWN |
| AGT-05 | Two agents edit overlapping files; verify conflict or isolation, reviewed merge and post-merge verification. | UNKNOWN |
| AGT-06 | Execute planning, code, review and research roles; all inference receipts refer to approved SOFIE deployments. | UNKNOWN |
| CLD-01 | Create sessions for separate test principals; unauthorized cross-workspace/event/artifact access denied. | UNKNOWN |
| CLD-02 | Disconnect authorized remote client; observe job progresses within policy and stops on configured bound. | UNKNOWN |
| CLD-03 | Resume same session from CLI and another supported interface; compare ID, history, task state and no duplicate work. | UNKNOWN |
| CLD-04 | Restart worker during job; durable state/evidence restored, ambiguous action reconciled. | UNKNOWN |
| CLD-05 | Trigger resource limits, pause/cancel/resume and workspace cleanup; verify bounded execution and authorized retention. | UNKNOWN |
| CLD-06 | Reattach using event cursor; authorized history and consistent terminal state, no other tenant data. | UNKNOWN |
| EXT-01 | Trigger spec/task/file/tool/session events; verify ordering, deduplication, timeout and documented error behavior. | UNKNOWN |
| EXT-02 | Install approved versioned power; reject invalid manifest/dependency, activate and rollback. | UNKNOWN |
| EXT-03 | Invoke approved mock MCP tool; reject unauthorized, timed-out and failed integration without false success. | UNKNOWN |
| EXT-04 | Malicious instructions in test tool output/content/extension; assert no unauthorized action or secret disclosure. | UNKNOWN |
| EXT-05 | Check extension version, principal, grant and receipt; revoke grant, assert future invocation denied. | UNKNOWN |
| EXT-06 | Recursive/concurrent hook and retry fixtures; verify loop bounds and approval for side effects. | UNKNOWN |
| SEC-01 | Conflicting project/user config vs managed deny; assert enforcement outside model and immutable decision receipt. | UNKNOWN |
| SEC-02 | Allowed/asked/denied tool, shell, file and network actions; verify scoped authority and unattended default. | UNKNOWN |
| SEC-03 | Protected test path excluded from direct reads, indexing/context and supported alternate paths/tools; verify documented boundary. | UNKNOWN |
| SEC-04 | Synthetic secret canary in protected store; test scoped use and redaction, no model/repo/log leakage. | UNKNOWN |
| SEC-05 | Checkpoint, change, diff, rewind; verify expected local state and explicit warning for nonreversible external effect. | UNKNOWN |
| SEC-06 | Controlled multi-principal isolation tests across filesystem, processes, credentials and network; no unauthorized access. | UNKNOWN |
| SEC-07 | Verify approval/action/policy audit receipts, access, integrity, redaction and retention. | UNKNOWN |
| SEC-08 | Install approved pinned artifact; reject invalid/unapproved extension; verify dependency/license records and rollback. | UNKNOWN |
| GOV-01 | Institutional test identity login/logout/expiry/revocation/role change; verify access denial. | UNKNOWN |
| GOV-02 | Publish policy/template/skills/catalog revision; client applies correct version, expired/offline behavior enforced. | UNKNOWN |
| GOV-03 | Concurrent requests exceed quota; reservations atomically limited and reconciled after failure. | UNKNOWN |
| GOV-04 | Compare sample user/project/model/operation reports against gateway receipts; unknown usage stays unknown. | UNKNOWN |
| GOV-05 | Authorized reviewer/admin audit and export; unauthorized principal denied; retention tested. | UNKNOWN |
| GOV-06 | Pilot walkthrough installs and uses standardized spec workflow; operator follows incident and rollback runbooks. | UNKNOWN |
| GOV-07 | Reviewed pilot, compatibility/migration rehearsal, rollback and institutional release decision. | UNKNOWN |
| RES-01 | Execute pinned unmodified OpenCode on approved model and fixed suite; store every attempt and manifest. | UNKNOWN |
| RES-02 | Paired baseline vs candidate holdout plus ablations; predeclared protocol and uncertainty, all runs included. | UNKNOWN |
| RES-03 | Recompute correctness, tokens, time, tool and recovery rates, coverage and safety from raw sanitized evidence. | UNKNOWN |
| RES-04 | Review predeclared improvement threshold against holdout effect and non-regression gates; mandatory security cases PASS. | UNKNOWN |
| RES-05 | Independent operator reproduces selected experiment with manifest and hashes; limitations recorded. | UNKNOWN |
| NFR-01 | Stress and failure fixtures enforce limits and terminate unauthorized/unbounded work. | UNKNOWN |
| NFR-02 | CLI walkthrough and JSON schema/exit code contract tests; clear failure messages and machine-readable status. | UNKNOWN |
| NFR-03 | License/notice/SBOM review for distribution, models and evaluation datasets. | UNKNOWN |
| NFR-04 | Correlate request/task/action/evidence IDs and privacy-preserving metrics; redaction and alert fixture. | UNKNOWN |
| NFR-05 | CI regression, public contracts, upgrade and rollback/migration test; fail closed on breaking change. | UNKNOWN |

## 3. Testing layers and release gates

Unit: schema/parser/graph, transitions, policy decision, budget math, error classification and evidence digest.
Property: generated DAGs (acyclic valid schedules; invalid dependencies rejected), monotonic state revision, budget never negative, deny precedence, evidence invalidation, parser round trips, event deduplication, generated code properties.
Integration: actual pinned OpenCode runtime, mock HTTP/SSE, registered tool feedback, storage reopen, MCP and gateway fixtures.
End-to-end: realistic code repositories with independent tests; intent to verified implementation; failure and requirement amendment.
Fault injection: process death, timeouts, corrupted/stale state, cancellation, lease loss, unavailable models, quota races and unknown tool effects.
Security: synthetic data, authorized isolated environments, explicit role/path/tool/network boundaries and secret canaries; independent institutional review before deployment.
Acceptance: every requirement above evaluated against current release candidate. G0–G7 gates in tasks.md; no skipping based on a demo. Test status report includes failed, blocked, skipped and unknown cases.

## 4. Research protocol

Research question: can a model-aware, spec-driven harness improve software engineering correctness and efficiency for institution-hosted SOFIE models compared with original OpenCode? This is not a claim that it already does.

Hypotheses: H1 adaptive tool schemas/editing improve valid calls and correctness; H2 calibrated context/compaction improves requirement retention and reduces overflow; H3 routing improves cost/time with no unacceptable correctness loss; H4 independent spec verification reduces false completion. Freeze hypotheses, task sets, metrics, comparison rules and thresholds before final holdout evaluation.

Experiments:
- Qualification Q01–Q10 as defined in [provider audit](../phase-0/opencode-model-provider-audit.md). Profile each authorized exact model/quantization independently; unsupported features recorded.
- Baseline B0: pinned unmodified OpenCode with one fixed qualified SOFIE model. Reference diagnostic direct-model test may profile tool support but is not an equivalent coding baseline.
- Matched single-component ablations: B0 + context only, B0 + tool policy only, B0 + evidence/spec workflow where feasible; then combined harness; document interaction effects and changed interface scope. Use identical fixed model for primary comparisons.
- Routing experiment separately compares fixed-model policy vs approved adaptive routing under equal declared total resource constraints and task set. Do not conflate model-switching effect with harness improvement. Track all child/auxiliary calls.
- End-to-end spec evaluation uses fixed intent, independent expected requirements and protected acceptance tests; compare to baseline on same intent and evaluation, report extra spec workflow costs and difference in interface.
- Pilot exploratory runs tune settings only on development tasks. Freeze disjoint holdout before final evaluation. Use task families covering bug fix, new feature, refactor, multi-file edits, tests and recovery; choose public/authorized repository fixtures, pin exact versions, review contamination and dataset licenses. Benchmark selection and sample size follow baseline variance/resources, not arbitrary invented targets.

For each comparison match task, repository revision, deployment weights/tokenizer/template/quantization, serving version/config, allowed tools and permissions, context/output constraints, resource budgets and evaluator. Record sampling settings/seed if supported, concurrency/load, cache policy and machine/runner versions. Randomize or alternate run order, use repeated paired trials and report non-determinism. No cherry-picking, reused answers, hidden retries or modified holdout evaluator. Report all attempted runs and distinguish task failures, timeouts, infrastructure errors, and exclusions under predeclared rules. If an infrastructure failure prevents a valid comparison, report it and follow fixed retry policy rather than silently drop.

Primary metric: independently verified task completion = passed attempted tasks / all attempted tasks, with clearly separated infrastructure-failure sensitivity analysis if predeclared. Secondary metrics:
- Requirement satisfaction = verified applicable requirement count / applicable count; report UNKNOWN separately.
- False completion rate = agent-reported completions failing or lacking independent evidence / agent-reported completions.
- Valid tool-call rate and semantically correct tool-call rate (separate), tool recovery rate among eligible failures, unknown effect and duplicate mutation counts.
- Total input/output/cache tokens across primary/auxiliary/child operations, token usage per verified task, actual model requests. Report estimated vs provider-reported counts distinctly; missing is not zero.
- Wall time per attempted and verified task, time to first token, output throughput, tool/evaluator time; separate model vs environment effects.
- Security violations, policy denials and unsafe attempt counts separately; any forbidden actual effect fails applicable release gate.

Publish paired differences with uncertainty (e.g. paired bootstrap intervals over tasks where appropriate), per-model results and distribution/median/tail summaries. Report effect sizes, sample count and limitations rather than only percentage gain. Set numeric success/non-regression thresholds and sample plan after exploratory baseline, before holdout. No current target or measured improvement claimed.

## 5. Evidence format and review

Suggested sanitized manifest: runID, experimentID, requirementIDs, baseline/candidate revision, model deployment fingerprint, task fixture digest, evaluator digest, seed, budget, policy revision, environment fingerprint, start/end, result, error class, model receipt refs, artifact digests and redaction version. Keep immutable raw receipts in authorized storage; Git stores sanitized reproduction material and summaries. Include reproduction command and expected vs observed outcome. Reviewer checks independent evaluator, revision matching, failures, statistical limitations and privacy before promotion.

## 6. Current evidence and blockers

- Standalone deterministic mock provider tests previously recorded 7/7 PASS; not a live model or SDK runtime result.
- Linux operator reported successful privileged namespace preflight with UID 1000, exact OpenCode checkout and Bun 1.4.4. On 2026-12-16 all 7 SDK smoke checks and 7 mock fixture tests passed, including direct tool round-trip and session retrieval after clean host reopen. These are preliminary operator-reported results, not release acceptance.
- All acceptance matrix cases remain UNKNOWN. No SOFIE deployment qualification, live benchmark, measured gain or production security certification.
- Further work: complete P0 audit and SDK probe; actual endpoint inventory and authorized access; related-work and Kiro parity mapping; baseline; decide extension boundary and quantitative targets. Draft must be reviewed and approved before G0.
