# Real repository engineering V1 — reviewed delivery specification

2026-12-16 | Status: reviewed proposal, implementation pending | Base code: ce98e6d (verified-execution V1).
The bounded W6 acceptance passed on that code; see the accepted branch's delivery ledger. This specification does not waive the master requirements, independent verification, or comparative benchmark gates.

## Objective

Run SOFIE on an actual existing Git repository, with the native OpenCode read/edit/write/glob/grep/shell capabilities, a reproducible private workspace, operator-owned acceptance, and a reviewable change set. Preserve the existing specification, scheduler, execution budget, evidence and recovery contracts. The goal is verified engineering on real code, not more tiny fixture profiles or an OpenCode rewrite.

## Evidence and criticism

Phase 0 already exercised native repository tooling on the public SymPy issue sympy__sympy-20590, using a canonical base tree and the official SWE-bench evaluator; both SOFIE aliases resolved that one smoke issue. Reuse the pinned SDK, tool catalog hook, relay, canonical tree and stopped-worker collection approach from research/phase-0/repository_agent.ts, repository_pilot.py and repository_container.py. Keep historical research files frozen. W6 proved two dependent tasks and cumulative checks in the bounded product runtime, not full repository engineering.

Initial proposal: lift file limits, enable shell, copy the user's working directory, run tests and apply a patch.
Critical review and corrections:
- Copying a working directory risks disclosing untracked secrets and unrelated changes. Start from an explicitly selected committed Git tree, no history or remotes; do not silently substitute dirty working-tree bytes. Explicit review of included paths and disclosure; name screening is not comprehensive secret detection.
- The research image contains task-specific dependencies and SymPy source. It is not a general distribution image. Qualify a clean, pinned runtime image and separately identified project test environment; no credential or project secrets in image build context. Reuse existing pinned OpenCode implementation instead of a second agent loop.
- Broad shell permission defeats fine-grained SDK file rules. Model shell runs only in a disposable repository worker; the worker is the isolation boundary, not a command-string denylist. No host mounts (apart from tightly scoped trusted runtime/relay inputs), network, keys, Docker socket, external resources or background shell jobs; limits for memory, CPU, process count, disk, wall time and output. Independently validate exported paths, modes, sizes and authorized change scope. If disk bounds or isolation cannot be established, block shell execution. Do not claim prevention of all writes inside a disposable workspace.
- Candidate code can edit tests or fake results. Keep independent acceptance inputs and evaluator outside model access; run the evaluator in a separate clean environment, not in the agent's workspace. Repository-authored tests supplement but do not replace protected checks. Verify cumulative requirements before promotion.
- Large snapshots cannot be put in the existing 64 KiB checkpoint JSON. Reuse one ledger, add a versioned content-addressed repository artifact representation with durable write-before-commit and hash verification. No second workflow-state authority. Review crash, migration and rewind before changing the existing schema.
- Uncontrolled output and tool retries can consume budget rapidly. Keep existing durable reservations, failure circuit, admission sealing and complete/missing accounting. Use native search and selective reads, not an entire-repository prompt. Default verbatim context and pinned alias; measure changes before enabling adaptive policies.
- Repeated custom demos and deferred comparison waste time. Use a real public repository task for first integration, then a matched stock-OpenCode baseline as soon as safe. One public task remains exploratory, not proof of superiority.
- Automated application can overwrite dirty user changes or partially apply files. Export a validated diff only; host application is a separate approved design. Do not require the operator to test intermediate commits or repeatedly spend live quota.

## Requirements and gates

| ID | Requirement | Acceptance |
|---|---|---|
| RE-01 | Exact committed source inventory, bounded export, explicit disclosure approval. | Verify commit/tree/blob identity, preserve regular modes, reject traversal, symlinks, gitlinks, secret-pattern paths, oversized/unsupported entries; no host mutation, network or hooks. Dirty/untracked source not included. |
| RE-02 | General qualified runtime image, pinned OpenCode and project environment. | Credential-free reproducible image identity; no residual research task source/solution in agent workspace; native catalog and worker isolation inspected. |
| RE-03 | Native repository tools via existing runtime interface. | Read/search/edit/foreground shell exercised on actual repository; unauthorized tool/path, network, credential, oversized output and cleanup controls; shell not treated as fine-grained path sandbox. |
| RE-04 | Attempt-bound candidate artifact and review diff. | Separate collector rejects links, special files, traversal, duplicates, unexpected paths/modes, unauthorized mutations; preserves baseline and limits; no host apply. |
| RE-05 | Independent repository evaluator adapter. | Known good and negative control; evaluator and expected evidence inaccessible to agent, independent verdict and exact source/environment binding. |
| RE-06 | Integrate repository artifact and evaluator with existing durable scheduler. | Cumulative verification, atomic pointer promotion, bounded repair, budget persistence, crash/rewind tests; retain W6 bounded adapter and offline tests. |
| RE-07 | One deterministic acceptance and one authorized real live repository run. | Native tools, independent evaluation and cleanup pass before live; complete receipts; no hidden external model or automatic apply. |
| RE-08 | Early matched comparison with stock OpenCode. | Same model alias/deployment where known, exact task, source, environment, permissions, request/output budgets and official evaluator. Report all outcomes, usage completeness and latency. Exploratory single pair first; later repeated held-out evaluation for superiority. |

Initial scope: Linux local operator, regular committed Git files, dependency-free or already provisioned Python repository environment, explicit bounded change scope, no new/deleted files initially unless later spec grants them. Git history, submodules, symlinks, uncommitted source capture, arbitrary package installation, network shell, host apply and multi-tenant cloud deferred. Proposed initial inventory limits: 10,000 tracked files, 64 MiB aggregate, 2 MiB/file; qualify these limits against the real target and do not silently truncate. No claims that these bounds suffice for all projects.

## Implementation order

1. RE-01: commit-bound inventory/export contract, use Git object bytes not worktree copying; offline tests including dirty tree and exclusion controls.
2. RE-02–04: consolidate reusable native execution and collector into existing runtime boundary; generic environment qualification, isolated native tool integration and candidate export. Use earlier repository research as reference, not a second research-only product.
3. RE-05–06: adapter for trusted repository acceptance, artifact-backed checkpoints in existing state ledger, atomic promotion and regression compatibility.
4. RE-07: consolidated deterministic gate (CI plus qualified local Docker only where necessary), then one real repository task. Do not run any SOFIE inference automatically.
5. RE-08: matched stock baseline immediately after first safe live run, before investing heavily in additional orchestration. Adaptive context, recovery and routing improvements then become measured experiments on real tasks.

Retain W6 accepted code separately. Work on repository-engineering-v1; do not merge incomplete changes into main. No version upgrade or implementation acceptance implied by this document. Continue periodic self-review and report blockers in evidence, rather than equating test count with capability.
