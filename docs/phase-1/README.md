# Phase 1 — Core CLI, runtime and policy foundation

Started 2026-12-16 by operator direction. Status: EARLY DEVELOPMENT, not production-ready.

## Transition decision

The exploratory Phase 0 evidence is sufficient to justify a local prototype, not to close the formal G0 release/architecture gates. The operator approved starting product development and deferring the extended benchmark infrastructure. Preserve every research receipt, frozen experiment, candidate schedule, and unresolved requirement. The 96-run benchmark remains unapproved. Do not claim live superiority.

Pylint EC-06b.6b stopped before image build at run pylint-worker-preflight-2d16b828c53045b3ac3e801cc80844b4: three offline tests passed, canonical fetch succeeded, collector entry guard rejected the tree, no model calls, no worker created. Source SHA-256 217b14871c76f81993437a45ec210635fe9eafc9c2e5e8d476cbdf4ed1020ad9. Exact unsupported entry type not established. Defer to Phase 6 rather than weakening the collector.

## Architecture decision for this slice

Keep upstream OpenCode pinned at d98c6c183c72d0f9aa66108721b2a27c04936df2 (v2.5.1), reuse SDK/runtime as the preferred provisional integration path; no fork. The product CLI owns local project/session state. The text-only planning gateway is a deliberately narrow interim F1.3 slice; it talks directly to the previously smoke-tested institute endpoint, not through OpenCode. It cannot access files or tools. Do not describe it as coding execution, the complete runtime adapter, or spec-driven engineering. Actual SDK integration, license inventory and final extension-boundary decision remain open.

## Milestone F1-preview.1

- `sofie.py`: standard-library Linux CLI; private project state in .sofie/state.sqlite3 (0700/0600); project init, status, approved model aliases, doctor, session creation/list/show/recovery, text-only proposed engineering plan.
- Session states PENDING -> PLANNING -> PLAN_READY or FAILED/INTERRUPTED. Explicit recovery from abandoned PLANNING; per-session flock serializes recovery and planning. No automatic retries after an unknown request outcome. No completion/verified state.
- Fixed HTTPS SOFIE endpoint, two previously tested aliases, one request per planning attempt, response size/output bounds, 60-second socket timeout (not a hard total deadline), no proxy/redirect/fallback, masked interactive key, no saved credentials. User task sent to institute gateway only when explicitly invoking plan. Plan and task retained in private local SQLite; do not include secrets. Local state is not encrypted; do not manually commit it. The nested .gitignore is defense against accidental staging, not a security boundary.
- Model availability, identity/quantization/context limit and campus quotas not fully confirmed. Direct gateway's actual compatibility remains to be tested. No network request in offline tests.
- No filesystem execution, shell tools, automatic repo upload, cloud sessions, login, or independent verification in this slice. No production sandbox or cross-tenant security claim.

## How to use

From the repository root, using Python 3.12+ on Linux:

```bash
python3 -m unittest discover -s tests -p 'test_sofie_cli.py' -v
python3 sofie.py doctor
python3 sofie.py init
python3 sofie.py status
python3 sofie.py models
python3 sofie.py session new "Design a small Python CLI with tests" --model sofie-code-0
python3 sofie.py session list
```

Copy a returned session ID to inspect or optionally request a plan:

```bash
python3 sofie.py session show SESSION_ID
python3 sofie.py plan SESSION_ID
```

Enter an authorized SOFIE API key locally only for plan. Use `--project /path/to/project` before the subcommand to target a different directory. If a process was forcibly terminated, `session recover SESSION_ID` marks an abandoned planning operation interrupted once its lock is released; then a separate explicit plan command may retry. Never send the API key to chat or paste it into a command. A generated plan is a proposal, not executed code or correctness evidence.

Exit codes: 0 successful command, 2 invalid input or blocked operation, 130 interrupt. JSON output for successful commands; argparse handles argument errors.

## Delivery ledger

| Milestone | Status |
|---|---|
| F1.1 Runtime adapter and provenance | Prior prototypes available; product adapter and license inventory pending |
| F1.2 CLI and local project contract | Initial implementation, offline operator test pending |
| F1.3 SOFIE catalog and gateway | Initial text-only implementation, live qualification pending |
| F1.4 Durable session lifecycle | Local planning state implemented, execution resume pending |
| F1.5 Isolation and permissions | Pending; coding execution intentionally disabled |
| F1.6 Actual OpenCode-powered coding smoke | Pending |

Eleven offline test methods authored. GitHub exact readback is source verification only; runtime acceptance is pending. Next implement isolated native OpenCode runtime adapter with host credential relay, explicit task/workspace approval, read/write/shell controls and independent patch evidence. Then integrate Phase 0 execution control and context experiments. Keep the full 70-requirement specification and acceptance ledger authoritative; no acceptance status upgraded solely by this prototype.

## F1-preview.1 operator acceptance — PASS

Operator revision e616324, 2026-12-16: all 11 offline tests passed (0.030 s), project initialized with state schema 1; a real local session for a Python REST API task was created and retrieved via session list. No inference requested. Session identifiers and absolute workstation paths are not needed in shared research documentation. This establishes local CLI/state behavior, not live planning or coding success.

## F1-preview.2 — native OpenCode candidate builder

Implemented product adapter runtime/product_agent.ts and host sofie_runtime.py, wired through `sofie build ID --file NAME --mock|--live`. Version 0.1.1-dev, schema unchanged. Existing local sessions survive update. Reuses the retained immutable OpenCode runtime image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785 and bounded file-only Phase 0 relay validators; no image pull/rebuild or benchmark evaluator required. This is an interim local development runtime, not the distributable production image. Image inherited from research includes unrelated SymPy source; no host source or dataset rows are mounted. Dedicated scratch workspace and exact filename policy restrict intended tool access.

- One to five explicitly approved simple Python filenames, initially empty, native read/edit/write only; no shell, web, subagents, or execution of generated code.
- Fresh Docker worker, nonroot, network none, all capabilities dropped, no-new-privileges, private IPC, bounded memory/CPU/PIDs, no Docker socket, read-only mounts limited to private local relay and adapter. SDK context hook removes other tools; host relay independently validates exact output filenames and model alias. No host project contents copied or mounted. The model receives the explicitly supplied task text in live mode.
- Up to eight admitted requests, 1024 requested output tokens per call; request/response/file bounds inherited from qualified protocol; 180-second Docker attach deadline and cleanup. Native mock uses four scripted responses (read/write/read/final) with no upstream requests. Reported usage may be missing. Research relay is buffered and not a production scheduler.
- Candidate files exported from stopped worker as bounded single-file regular-file tar records, checked and written only under private .sofie/builds/<build-id>/candidate; receipt hashes and private worker log retained. No auto-apply. Generated code is untrusted and correctness UNKNOWN; mock marker is not a real solution.
- Live mode gated on successful mock for matching local session, ordered filenames, runtime image and source hashes, plus explicit operator quota confirmation and hidden credential entry. No claim of full security review, cryptographic attestation or robust process resumption; mock receipt is local evidence, not a security authority against a malicious local user. No live execution performed by assistant.
- Six new offline test methods (17 total expected). Source exact readback only; operator runtime pending. Next verify mock, then authorized live candidate generation, independently review/test outputs, then support existing-project snapshots and controlled shell execution. No automatic execution or overwriting project files until additional isolation and acceptance gates are implemented.

```bash
git pull origin main
python3 -m unittest discover -s tests -p 'test_sofie*.py' -v
python3 sofie.py build SESSION_ID --file app.py --file test_app.py --mock
```

If mock passes, the same command with --live instead of --mock can request a real candidate, with an authorized key and quota. Do not run unreviewed generated files. The session's planning state remains independent; build receipts persist separately under the local state directory. Full runtime installation, task application, checkpoint/rewind, durable native session resume, and independent correctness verification remain pending.

### F1-preview.2 first native build — execution PASS, export BLOCKED

Operator revision f739c44, 2026-12-16. All 17 offline tests PASS (0.018 s). Mock provider admitted/accepted four requests, zero rejections, actual upstream attempts zero. Native SDK exit 0, three tool calls, zero tool failures, three unrelated fetches blocked. Build 5864a06027e74d5daf07205932ca2a78 failed at candidate export; Docker container removed. The old docker cp exporter discarded stderr and reported only a generic failure; exact copy failure cause is unknown. No mock qualification or live permission granted by this run. Runtime source SHA-256 9ff88393176d22d9e31796653da9e4cf4be101e8456106866dcf47f0c3eb06d1; adapter 55bc0000abcde6de6e3a207eb828a0832c613a5db763f6dae6bc8701e321db15. Frozen Phase 0 relay log label "upstream" also appears for mock responses; actual_upstream_attempts=0 is the applicable metric.

Correction d73338855519ea1b72ae879aefa4a2f5159834d5 replaces stopped-container docker cp with a bounded worker artifact envelope. Trusted Python wrapper waits for SDK process exit, opens the scratch directory and expected regular single-link files with no-follow flags, requires exact file inventory, bounded UTF-8 bytes, hashes and base64-encodes output into private worker.log. Host waits for stopped container, validates a single envelope with exact approved filenames, content sizes, UTF-8, no NUL, and matching SHA-256 before writing reviewable candidates. No additional mount, permission, network access, or runtime dependency. The host integrity check is not independent grading or cryptographic attestation against a compromised worker. Private worker.log now contains reversible candidate content; do not publish it. Historical tar helper remains covered by its old unit tests but is not used in the new export path. Three additional test methods (20 expected). Source exact GitHub readback only; operator runtime retest pending. Existing mock qualification remains required for live mode and binds changed source hashes.

### F1-preview.2 operator acceptance — PASS

Operator revision dc4a9bc, 2026-12-16: 20/20 offline tests passed (0.018 s); native mock build 9b272132bcea45c2b7b172ed417bf3f3 returned MOCK_PASS. Four admitted and accepted fixture responses, zero rejected and zero actual upstream attempts, native worker exit 0, three tool calls, zero tool failures, three unrelated fetches blocked. Bounded post-SDK envelope accepted, app.py marker SHA-256 300202b5c8725bf3dce10e24c3db3e4dd41e4981ea1e484329bb252daa979392, test_app.py empty SHA-256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855, cleanup true. Runtime source SHA-256 23d35cff87df9f6d5761e5f0bf147b5f59ef9e1494a6e38b038ac724a638aa97; product adapter unchanged. This proves a restricted native file workflow, not actual software correctness.

## F1-preview.3 — first real SOFIE engineering lifecycle

Version 0.1.2-dev, schema 1 retained. New sofie_engineering.py orchestrates the existing qualified native adapter without changing its source hashes. Operator approved moving to real product work with SOFIE only. First vertical slice is deliberately the existing Python REST API session, not a general-purpose repository agent. Chosen contract rest-api/v1 uses standard-library WSGI, in-memory items, JSON health/list/create/retrieve endpoints, validation and 404 cases, plus nonempty unittest suite. The CLI shows the explicit contract and maximum quota before the operator confirms; the contract is a project acceptance choice, not a claim that the user originally specified every endpoint.

Workflow:
1. Load existing session and require its matching native mock receipt. Do not repeat the accepted mock when unchanged.
2. Automatically run a credential-free negative-control verifier readiness check in two fresh isolated containers: intentionally failing HTTP service (503 on every route) and trivial nonempty unittest. Block before inference if the verifier cannot correctly distinguish failure.
3. Use selected SOFIE alias (existing session sofie-code-0) with the native OpenCode builder, explicit acceptance contract and fixed approved files app.py and test_app.py. Maximum eight upstream requests per round, 1024 requested output tokens each. No external model fallback or key in worker.
4. Bind candidate bytes to original live build receipt and SHA-256, then independently check nine HTTP observations in a disposable test container. A separate disposable container runs the model-authored unittest suite; its exit status is separately recorded, not independent correctness evidence. Host evaluator compares observed status/content against the fixed profile. Both need PASS for VERIFIED_PROFILE.
5. On explicit failing checks, allow at most one regeneration attempt using bounded failure labels and the same contract. No automatic retry on infrastructure UNKNOWN or blocked generation. Repair is from a fresh workspace, not persistent OpenCode session continuation or in-place repair. Max 16 admitted model requests for one repair, no claim of precise billing or hard total token accounting.
6. Preserve all candidate receipts, verification receipts, test logs and round evidence under private .sofie/engineering; no automatic changes to host project.

Generated code is untrusted. Verification workers have no host bind mounts, no external network, read-only root filesystem, bounded tmpfs, nonroot user, no capabilities, no-new-privileges, private IPC, CPU/RAM/PID limits and 60-second attach deadline. Code runs in child processes inside the disposable container; the verifier wrapper and child share a UID, so this is functional validation, not tamper-proof adversarial grading. Existing research image is still a transitional dependency; no dedicated production image, full repository snapshot/terminal access, generic spec engine, deployment, resumable native session, or adaptive execution/context/router integration in this slice. No live run by assistant; source exact readback only. Eight new offline test methods, 28 expected total; actual runtime pending.

Run with authorized campus quota:
```bash
git pull origin main
python3 -m unittest discover -s tests -p 'test_sofie*.py' -v
python3 sofie.py engineer SESSION_ID --profile rest-api
```

Confirm the displayed contract/quota with YES and enter the key locally at the masked prompt. Use --max-repairs 0 to limit to one build (eight requests). Report only sanitized receipt summaries; logs can include generated code. A VERIFIED_PROFILE result means the specific nine HTTP checks and generated unittest suite passed in this environment, not all requirements or production readiness. Next extend explicit repository snapshot/approval and safe patch application, independent user-defined acceptance, and integrate measured Phase 0 control mechanisms. Avoid conflating this narrow profile with completion of the larger milestone.

### F1-preview.3 first live workflow attempt — readiness BLOCKED

Operator revision 29e2119, 2026-12-16: all 28 offline tests PASS (0.025 s). Engineering run 61848c9e8859431a956ee86db22d4eb7 blocked during negative-control HTTP verifier startup, container exit 1 and cleanup true. No engineering rounds or upstream requests. Exact private log: Docker daemon rejected the local logging driver configuration because compression cannot be enabled with max file count 1. Source SHA-256 8851e8a0ae96773c43f31d53c2f2c01d7e73a387871c9f82998517170647ff5e. Not a model failure.

Correction 265f28a45936d68ff102a3aa839b661894997157 explicitly sets compress=false while retaining the single 1 MiB Docker log limit and existing 256 KiB host acceptance bound. Adds private log path and fixed diagnostic labels distinguishing nonzero container exit from log limit. Regression test 4f24a0c1dcbe5ae4eb268c789a9522049e3bb42b; 29 offline tests expected. No change to accepted product-agent/relay source hashes, sandbox permissions, task, quota, or model. Exact GitHub source readback verified; Docker retest pending. No API key or Docker rebuild required for readiness-only retry.

### F1-preview.3 live run — verifier PASS, generation BLOCKED

Operator revision e04186d, 2026-12-16: all 29 offline tests PASS (0.024 s). Engineering run 43bd16465ee04470acb2d68816a31b13. Both isolated verifier controls worked: all nine intentionally failing HTTP checks observed 503, and the trivial authored unittest passed. Both verifier containers removed. First native live build fe4fb3fdd15b43508b69e8f6fd276641 admitted eight requests; three accepted HTTP 200 responses and five rejected/unknown JSONDecodeError responses (requests 1,3,5,7,8), six local budget 429s. Known usage 7952 prompt + 2915 completion = 10867 total tokens; complete total unknown. Accepted responses 2 and 4 reached 1024 completion tokens, request 6 used 867. No accepted request contained tool feedback. Native build failed; no candidate evaluation or repair, no project modification, no external fallback. The exact JSON failure stage and finish reasons were not captured; incomplete tool arguments due to output ceiling are a hypothesis, not confirmed. Engineering source SHA-256 604b96a2bddcb92f117aaab5458adbb0074ace5437c220d17efc69f191ba4536.

## F1-preview.4 — product execution reliability (0.1.3-dev)

Integrates previously researched EC-01 request admission/settlement and supervisor stop into product runtime. New runtime/product_relay.py distinguishes malformed outer SSE/JSON, missing stream terminator, wrong model alias, malformed assembled tool argument JSON, tool policy rejection, content filter and length finish. Sanitized response metadata is collected before strict tool validation; valid framed rejected responses may now retain reported usage. No response repair or tool/path validation relaxation. Keeps provider endpoint/model fixed and disables external fallback. Request budget remains eight per round, sixteen for at most one repair; new ceiling of 4096 requested output tokens per call (up to 65536 requested output tokens across 16 admitted calls, not a total-token/billing cap). Model's actual context/output support remains unconfirmed. Single-file tool calls and concise prose requested. Transport socket timeout 90 seconds, worker supervisor deadline 420 seconds per round; on first over-budget request or two consecutive rejected/transport responses, supervisor stops worker instead of allowing retry storms. In-flight or missing usage remains explicitly unknown. No claim of improved model capability until live retest.

The source changes invalidate old mock qualification; engineer now automatically runs the local native mock if needed before prompting for credentials, then existing verifier readiness and authorized live generation. No separate user-driven mock step or image rebuild. Round receipts now include sanitized failure reasons and known/complete/missing usage. Seven regression tests added (36 total expected). Source readback verified; operator execution pending. Existing narrow REST profile, file scope, independent HTTP checks and no host mutation unchanged. General repository engineering and security review remain open.

Run:
```bash
git pull origin main
python3 -m unittest discover -s tests -p 'test_sofie*.py' -v && python3 sofie.py engineer SESSION_ID --profile rest-api
```
The operator should review the increased per-response token ceiling before accepting the displayed quota. Report the engineering receipt; never disclose key or raw generated private logs. 

### F1-preview.4 live operator acceptance — VERIFIED_PROFILE

Operator revision caee798, 2026-12-16. 36/36 offline tests PASS (0.025 s); automatic native mock qualification PASS (four local responses, no inference). Engineering run 1a2b15a5653845df8a83cfb2f8f0e71b; accepted build 3b5f3be3f4604332a6f522fe6636d5fe. SOFIE CODE: three admitted, accepted and settled live responses, zero rejected/transport errors/denied/in-flight, no circuit stop. Two native write calls followed by final stop. Reported usage complete: 9664 prompt + 3144 completion = 12808 tokens; upstream request elapsed sum 34647.69 ms, not total wall time. Negative control PASS (nine expected 503 responses and nonempty authored-test fixture). All nine independent HTTP checks PASS and generated unittest suite PASS; both verifier containers removed. First round accepted, no repair, no host modification or external fallback. Candidate app.py SHA-256 22373b4e8f41ecf87d1d841b1822d549225d0be7bb3238049c684402e507a864; test_app.py SHA-256 2e0c5d0302c79a3b3d70f29ac96bc4c2b98e5e503b8d30c5f05c3e270089c8ef. Engineering source SHA-256 b376fb6d306806ff123f2fb227378384bf1cc23ef8d0cc2412bf3e48409656c9. Operator receipt is reported evidence; assistant did not inspect source artifacts or rerun Docker.

Compared with the preceding unsuccessful exploratory run, eight vs three admitted requests (-62.5%), five vs zero rejected responses, six vs zero local denials, blocked vs verified profile. Higher output ceiling, changed prompt, relay control, and stochastic inference are confounded. Two successful tool calls used 1891 and 1015 completion tokens; the first exceeds the old 1024 ceiling. This supports the output-budget hypothesis without establishing the exact historical JSON error or a causal effect. Previous total usage was incomplete, so no token-saving claim. One task, no repeated matched baseline, no production/security or general coding superiority claim. Retain as first successful product vertical slice; move to existing-project snapshots and reviewable changes.

## F1-preview.5 — approved existing-source editing (0.1.4-dev)

New sofie_repository.py and sofie edit command: create a local engineering session, capture explicitly selected existing UTF-8 source, confirm names/hashes/disclosure and quota, automatically qualify the changed native runtime without inference, then submit the task to the selected approved SOFIE alias. No project directory mount; only approved snapshot bytes in the private relay manifest. Model may read/edit/write selected scratch files; no shell. Expanded supported source paths include nested Python, JS/TS, Go, Rust, Java, C/C++, Markdown, HTML and CSS. Maximum twelve files, 8192 bytes each, 64 KiB initial aggregate. Hidden path components, known sensitive names and common dependency/build directories excluded; no-follow directory traversal, regular single-link checks and byte hashes. These checks are not a comprehensive secret scanner. Review contents and institutional disclosure authorization before approval. Model receives no credential. Eight admitted requests, 4096 requested output tokens per call; existing failure circuit and worker limits retained.

The edit workflow saves original bytes, candidate hashes, human-readable review.diff, receipt and a stale-source indicator under private .sofie state. It never writes changes to the original source files, never executes generated code, and never claims correctness. Local project initialization and evidence directories are expected side effects. REVIEW_READY is not VERIFIED_PROFILE. No auto-apply or rollback, general user-defined tests, full repository discovery, dependency installation, or arbitrary shell support yet. General repository verification and controlled apply/rollback are next. Existing REST acceptance profile remains available, but changed runtime source requires automatic mock requalification.

Eight offline regression tests authored (44 total expected); source exact readback verified, operator runtime pending. Prior successful REST candidate should be preserved unchanged. Example (replace project/file/task with actual approved target):
```bash
python3 sofie.py --project /path/to/project edit "Fix the bug described here" --file src/app.py --file tests/test_app.py
```
Use --model sofie-think-0 only if explicitly desired; default sofie-code-0. Review the generated diff and test using the project's existing trusted workflow. Do not publish private receipts, source snapshots or logs. No live inference executed by assistant.

### F1-preview.5 offline operator acceptance

Operator revision 8ee6a64, 2026-12-16: all 44 offline tests PASS (0.031 s). The subsequent edit invocation used the literal example /path/to/project, which does not exist; it stopped before model inference. This is not a live nested-source editing acceptance result. The operator approved the architectural correction: stop one-off demos, reuse OpenCode, prioritize intelligence and specification workflows, consolidate acceptance.

## Consolidation milestone 0.2.0-dev (P0/P1/P2 foundation)

The master 70-requirement spec remains authoritative; no release gate is waived. Existing verified REST run is preserved as a regression profile, not a template for adding task-specific orchestrators. New shared application service sofie_engine.py centralizes native readiness, hidden key entry, exact-source approval and pinned execution policy. CLI edit and spec run share the existing repository snapshot/receipt and OpenCode adapter; build/engineer share native readiness/credential entry. The existing native runtime, repository review and REST verification modules are retained to avoid rewriting verified code. The consolidation is incremental, not a fully unified general engineering scheduler.

Intelligence: EC-01 already integrated; EC-03 duplicate-read projection now available in product relay via explicit --compact-context on edit/spec run. Original SDK history unchanged; only exact repeated large read outputs within same read epoch may be replaced with a reference to earlier full content. Mutation/instruction/ambiguous history resets projection or returns verbatim. Default verbatim until live controlled equivalence measured. Record per-request serialized JSON bytes saved and duplicate count in build/edit receipts; not tokenizer savings. Policy records explicit model pin, no fallback, unknown deployment revision/context/quotas. EC-05 synthetic routing is NOT enabled for live selection without qualified inventory. Error recovery beyond existing failure circuit and narrow REST repair remains pending.

Specification engine sofie_spec.py:
- One authorized SOFIE-only planning call (up to 4096 requested output tokens), existing HTTPS gateway, explicit approved source paths only, no source contents. Strict JSON proposal includes requirements (actors, acceptance), assumptions, categorized analysis issues, design traceability, task graph and check descriptions.
- Deterministic structural checks enforce IDs, complete design/task coverage, explicit file scope, complete task check mappings, references and acyclic dependencies. Model findings are proposals; semantic ambiguity/security detection and test adequacy are not guaranteed. Any reported critical issue blocks approval.
- Local immutable-by-convention revision files and hash-bound state under private .sofie/specs; separate ordered human approval records for requirements/design/tasks. --stage all explicitly presents entire revision and remaining stages, records each approval. Revisions clear approvals and preserve old history. Local user owns state, not tamper-proof against that user.
- Approved dependency-free task delegates to shared edit engine with requirements/design/checks and approved source scope. Model cannot mark task verified; review result remains correctness UNKNOWN. Dependent tasks are blocked until general independent evidence binding and task verification are implemented. Attempts persist; ambiguous RUNNING attempts block retry. No auto-apply, generic verifier, property testing, shell, arbitrary repository discovery, or general autonomous DAG scheduler yet. Not Kiro parity.
- Draft requests can fail on malformed or incomplete model JSON; no automatic model retries. Existing plan command preserved. Spec revisions are JSON rather than Kiro's three editable Markdown files; human-readable Markdown export is pending. Run from initialized project or new explicit project directory. Task execution only supports existing files, up to runtime byte/scope caps.

Usage (actual repository file path, no placeholder):
```bash
git pull origin main && python3 -m unittest discover -s tests -p 'test_sofie*.py'
python3 sofie.py spec new "Define a reusable independent verification workflow for existing project edits, with operator-owned acceptance tests, bounded isolation and revision-bound evidence." --file sofie_engine.py --file sofie_repository.py
```
The second command is an optional real planning milestone, not an implementation or verified result. Use the returned spec_id for spec show, spec approve --stage requirements|design|tasks|all, spec revise --from <local edited revision JSON>, and spec run <id> <task ID>. Do not execute scope beyond approved existing files. Use --compact-context only if intentionally testing that policy. Plan and edit require separate explicit authorized quota approvals. No new external dependencies or Docker image rebuild.

Twelve additional offline test methods (56 expected total) cover traceability, duplicate/unknown IDs, cycles, stale approvals, critical issues, proposal routing and strict JSON, review/verification separation, shared admission, compact context and mutation reset. Static source readback and test method count checked; execution by operator pending. Next consolidated implementation milestone: shared independent evaluator contract, operator-owned generic tests and evidence binding, then dependency-ready task scheduling and controlled checkpoints. Do not repeat fixed REST demos or claim performance gains without controlled comparison.
