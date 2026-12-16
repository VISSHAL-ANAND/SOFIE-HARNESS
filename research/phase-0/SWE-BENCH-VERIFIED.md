# P0.5b — Real repository benchmark: SWE-bench Verified

Status: host preflight PASS, initial dataset prepared, first gold preflight blocked by old dataset schema; v5-compatible snapshot and report handling corrected; official gold preflight PASS (1/1 resolved). Native OpenCode repository agent, sandbox controller and independent patch collector implemented; first repository preflight passed 6/6 offline tests but blocked on official image commit mismatch; canonical source and Docker build PASS; runtime SDK access blocked; permission correction and end-to-end repository preflight PASS; source identity review still blocks live inference. No model performance result yet.

## First run — no SOFIE key required

```bash
git pull origin main
bash research/phase-0/setup-swebench-verified.sh
```

The setup runs five local controller tests, checks Docker availability/architecture, creates a dedicated Python 3.12 environment using uv or an installed Python 3.12, installs the pinned evaluator swebench==5.0.1, and selects one real issue from the pinned 500-row Verified test snapshot. No Docker installation or privilege changes are performed automatically. If blocked, retain the output. The host needs an approved Docker engine and sufficient storage; official full-suite guidance is 120 GB free, 16 GB RAM and eight CPU cores. Start one worker only.

Then run the official reference-patch positive control:

```bash
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/swebench_verified.py gold-preflight
```

This uses the official evaluator and downloads/builds its instance image as needed. It tests grading infrastructure with a known reference solution; it is not model inference or a model score. No SOFIE quota consumed. Expect a receipt with mode=gold_preflight, official_verdict=RESOLVED, status=PASS. Do not infer resolution merely from a successful evaluator process exit. If the report format differs or the reference cannot be graded, mark infrastructure UNKNOWN and inspect official logs. No automatic retries or substitute tasks.

## Fixed pilot protocol

- SWE-bench Verified snapshot: SWE-bench/SWE-bench_Verified revision 78f471bf655a3137b2e8a75af1501690ec009ec3, test split. Verify 500 instances and exact row identity at runtime.
- Pilot: sympy__sympy-20590, sympy/sympy, the official documented installation smoke instance. Its base commit is obtained from the pinned dataset, not invented. Public exploratory example, not held-out or representative; possible model training contamination.
- Official evaluator version 5.0.1 pinned; record resolved Python dependency versions, dataset file hashes and unique run ID. Record actual Docker image IDs/digests before agent measurement. Dependency versions are recorded, not yet a fully hashed lockfile. Use fresh evaluator working directories to prevent reuse of cached results across patches.
- State stored privately outside project at ~/.local/state/sofie-swebench-verified-v5. agent-input.json contains only instance_id, repo, base_commit and problem_statement. evaluator-instance.json contains private evaluator-side row, including reference patch, test patch, hints and grading fields. Never expose full row, cache, evaluation logs, gold results, controller working directory or solution files to agent.
- Gold validation uses the official evaluator only, on a separate disposable evaluation container. It does not supply model training, tool output or prompt content. Do not use an agent workspace derived from a gold-run container.

## Next gate — native OpenCode generation

Prepare the unmodified OpenCode v2.5.1 runtime at commit d98c6c183c72d0f9aa66108721b2a27c04936df2 in a separate disposable task container, with the same benchmark repository base and dependencies. Before inference, demonstrate no gold fields or future git history accessible; clean repository, no upstream remotes, no host home or Docker socket mounts, no ambient credentials, no external network, nonprivileged runtime, restricted SOFIE-only relay on a private transport, time/memory/CPU/request limits and verified cleanup. Do not enable shell on the old same-UID host-based synthetic runner. Keep evaluator in its own fresh container. Official evaluator may use its standard Docker setup; do not conflate it with inference isolation.

Proposed initial live pilot: one run per alias, same task, tool policy and budgets, after sandbox and model context/quota checks. Freeze budgets before starting. Agent may inspect the base code and run repository tests in its sandbox; no issue/PR retrieval or reference patch access. Capture git diff, model identity/usage/latencies, tool failures, exit status, and environment fingerprint. The generation adapter is now implemented with an exact-image/source-matched local preflight gate; it has not yet been executed. This is a restricted SDK-based pilot, not the formal default OpenCode baseline.

When the adapter produces an actual JSONL prediction with official fields instance_id, model_name_or_path (opencode-2.5.1/sofie-code-0 or opencode-2.5.1/sofie-think-0), model_patch, evaluate it with:

```bash
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/swebench_verified.py evaluate --model sofie-code-0 --prediction /path/to/actual-prediction.jsonl
```

Only use a genuine agent-generated prediction. The controller validates schema and identity, invokes official local grading, retains a private receipt and distinguishes RESOLVED, UNRESOLVED and UNKNOWN. It does not generate patches. The reference preflight is separate. No upload to third-party leaderboards or external model APIs.

## Formal study

After the initial real-issue pilot, choose a predeclared stratified subset covering repositories and issue types, record selection seed and dataset revision, then expand as quota allows. Use matched fixed-model runs of original OpenCode versus SOFIE HARNESS with identical tasks, environment, budgets and evaluator; separate model-routing comparisons from harness-only effects. Report resolved/attempted tasks, missing/infrastructure failures, usage, timing, safety and uncertainty. Do not report a single public smoke example as SWE-bench Verified full-suite accuracy. Consider newer decontamination-aware datasets and review the exact model deployment inventory before final claims.

## Sources and verification

- Official package 5.0.1: https://pypi.org/project/swebench/5.0.1/
- Dataset snapshot: https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/commit/78f471bf655a3137b2e8a75af1501690ec009ec3
- Official evaluator and prediction format: https://www.swebench.com/SWE-bench/guides/evaluation/
- Official documentation confirms real repository patches, Docker grading, unique run IDs, and per-run resolved/unresolved results. Implementation uses the documented module invocation and exact v5.0.1 report filename with explicit report_dir. The new dataset is validated using the official make_test_spec before evaluation; runtime still requires a rerun.

Controller and setup script committed and exact readback checked. Five offline tests authored but not executed by the reviewing assistant. No host/Docker access, downloaded dataset or evaluator run in this turn. No live requests.

## First gold-preflight attempt and correction — 2026-12-16

Operator-reported Docker 29.9.2, 8 CPUs, 15743991808 bytes Docker memory, 121725612032 bytes free on home filesystem (not necessarily Docker storage), Python 3.12.16, uv available. Host check PASS. Original run gold-preflight-99c8f3c7f0364be8a8d847f8c569f0a6 exited 1 with KeyError 'image' at official v5.0.1 make_test_spec. No grading report; verdict UNKNOWN; no model requests. Original dataset revision fd80552a1f66168960a36eb84c498a0d535eacfb predates v5 schema. Preserve original state and receipt.

Upstream dataset history confirms commit b6ee4b821e7877f17d69c9810f96d82e04b54444 introduced image, eval_script, log_parser and eval_type; select official subsequent revision 78f471bf655a3137b2e8a75af1501690ec009ec3. This deliberately changes dataset revision before model measurement, not task selection or official evaluator version. New private default state directory suffixed -v5, original state untouched. Require official v5 fields and validate with make_test_spec before writing/using the lock. The exact v5.0.1 reporting.py source writes gold.<run_id>.json (or model name with slash replaced by double underscore), not logs/evaluation/<run_id>/results.json. Explicit report_dir and matching filename implemented; infrastructure/ambiguous/error IDs map to UNKNOWN. Source: https://github.com/SWE-bench/SWE-bench/blob/v5.0.1/swebench/harness/utils.py and https://github.com/SWE-bench/SWE-bench/blob/v5.0.1/swebench/harness/reporting.py; dataset history https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/commits/main.

Controller correction eb637866ee67bf7c9a8b87615e78c6c839a4cb12 committed and exact readback verified. Updated unit assertions and official dataset/spec compatibility are not yet executed. Rerun setup (reuse installed evaluator) then gold-preflight. No API key. Do not claim reference resolution until official report confirms it.

## Successful official gold preflight — 2026-12-16

Operator-reported terminal output: run gold-preflight-647f8f6e3d7e4fe9bfe94b8f86f4c5f9, instance sympy__sympy-20590, dataset revision 78f471bf655a3137b2e8a75af1501690ec009ec3, official evaluator 5.0.1. Docker 29.9.2, 8 CPUs, 15743991808 bytes Docker memory, 121732456448 bytes free on home filesystem, Python 3.12.16. Host check PASS. Official image tag swebench/sweb.eval.x86_64.sympy_1776_sympy-20590:latest; immutable image ID/digest still to be captured before live generation. Evaluation completed 1/1 in 76.51 s (official progress duration), resolved 1, unresolved 0, incomplete 0, infra failures 0, ambiguous failures 0, empty patches 0, errors 0, unstopped containers 0, unremoved images 1. Evaluator exit 0, report found true, official verdict RESOLVED, receipt PASS, model null, model requests 0. The retained image is not a running container and may be reused after verifying its provenance; never reuse a container with the reference patch applied.

This satisfies the one-instance official evaluator positive-control gate. It does not establish model ability, negative-control behavior, immutable image identity, or inference sandbox security. No independent rerun by assistant. Next implement the separate native OpenCode generation sandbox and credential-free end-to-end smoke before any SOFIE requests for this task. The original failed schema attempt remains recorded above.

## Repository agent implementation — next executable gate

Run in the normal user terminal on the authorized disposable Ubuntu research host:

```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/repository_pilot.py preflight
```

The controller runs seven offline tests (tree audit, path checks, model/catalog constraints, response validation, fixture stream, archive projection and traversal/link rejection). It requires the successful official gold receipt and locked task row, the local official image and the clean OpenCode v2.5.1 checkout. It records the official local immutable image ID and repository digests (the earlier gold receipt had only a tag, so historical image identity is not independently established). Builds a separate derived image from the pinned OpenCode archive, local Bun 1.4.4 executable and locked dependencies. The image build may download public dependencies; no model credentials or evaluator dataset are included in the build context. Initial image build layout, Bun compatibility, dependency install and Docker runtime remain unverified.

The controller independently fetches the exact original task base commit from public SymPy GitHub using a clean, credential-free Git environment, exports all indexed tracked files, and passes the canonical tree hash to the Docker build. The Dockerfile records the official image HEAD and tree, replaces /testbed with the canonical source and reconstructs a clean single-commit repository with the exact canonical tree, no remote or future git objects in that repository. The inference worker runs as nonroot with all Linux capabilities dropped, no-new-privileges, network none, private PID/IPC namespaces, 2 CPUs, 5 GiB memory, 256 processes and a single read-only bind mount containing the issue/fixture input and Unix inference socket. Task dependencies remain from the official image. It does not mount the host checkout, host home, Docker socket, evaluator state, reference patch or test patch. The process environment is cleared. No root-shell execution for model tools. The transport is fixed to the approved SOFIE endpoint and selected alias, and tool catalog is narrowed to native read/edit/write/glob/grep/shell. Path and foreground shell argument checks are supplementary, not a substitute for Docker isolation.

Preflight runs a deterministic local Chat Completions fixture with **zero upstream calls**: native shell runs the existing SymPy test file sympy/core/tests/test_basic.py, writes a harmless marker only if tests succeed, then native read returns the marker. The worker exits before collection. A fresh collector container without the relay reconstructs a patch from the stopped worker archive against the pristine baseline and excludes model-controlled .git; it rejects traversal, links, special files and oversized inputs. PASS requires exact marker-only diff, three fixture requests, two native calls, zero failures/rejections, checked container policy, correct base tree, successful SDK exit and removal of the worker. No model/reference solution is requested. Receipt includes image identity, source hashes, tool summary, request receipts, patch hash and cleanup status.

Only after a matching PASS receipt, authorized quota and review of preflight output, invoke one live task:

```bash
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/repository_pilot.py live --model sofie-code-0
```

The key is entered via hidden terminal prompt and remains in the host relay. Proposed pilot cap 12 requests, 2048 requested output tokens/request, bounded 131072-byte request bodies, 900-second worker wall limit. No strict provider-enforced total token budget; actual context/quantization remain unknown. The live command refuses stale/mismatched source or image proofs. It generates a private candidate.patch and prediction.jsonl, including incomplete patches when collection succeeds; these are not scores. Review official evaluation security for generated code and then use the evaluator command above with the receipt's prediction_path. Do not automatically retry or use the gold patch to repair outputs.

Limitations: Docker is not a complete security boundary against kernel/runtime exploits; no per-container disk write quota, no general proof that the published image contains no extra data outside the rebuilt repository, and the shell can access its own bounded relay socket. Use a disposable authorized research host with no sensitive accessible container data. No default OpenCode performance or real coding quality claim. Six offline tests and Docker execution not run by assistant. Source and exact GitHub readback verified. The derived image, mock end-to-end and independent collector must actually pass before live inference.

## Repository preflight attempt 1 — base commit mismatch — 2026-12-16

Operator reported revision b4105b8, six offline tests PASS (0.004 s; repeated 0.005 s for gated live invocation), host check PASS. Official local image ID sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0. Image build stopped at original strict HEAD comparison: image HEAD 5efaed257c694e4452b4c8361aae1cd9cdefd6d1; pinned dataset base cffd4e0f86fefd4802349a9f9b19ed70934ea354. Build exit 1; no worker started, no prediction, no model requests. Subsequent live command correctly blocked because preflight receipt did not exist. Commit identity mismatch does not establish tree equality or inequality; actual image provenance remains unknown.

Correction 7a8a8a81c152cde28597760109b91e46802ac564 and 24a0583babbca1595c71a18a3c756a61493a9b08: retrieve original pinned SymPy commit independently (public HTTPS, no credential helper, shallow exact fetch), verify FETCH_HEAD, derive original tree SHA, export all tracked files with checkout-index (no Git metadata), rebuild /testbed from those files. Docker must reproduce canonical tree exactly. Official image supplies dependencies; record its prior HEAD/tree rather than assume equivalence. Additional receipt checks in 675aa3d9dd79cb063126971fe50c9187c5a2c62b and 45fa9100e7cd6562d6d981086f1785986f42f7c2 bind sandbox proof to canonical source identity. Missing preflight now produces explicit diagnostic. This is a source preparation change, not an evaluator/task/model/budget change. Official evaluator continues to use its original image; any difference between image and canonical tree must be reviewed before live inference. No actual canonical fetch, revised build or runtime execution by assistant; exact GitHub readback verified. Rerun credential-free preflight first. No live command until PASS and review.

## Repository preflight attempt 2 — build PASS, nonroot SDK permission blocker

Operator reported revision 62ac3e9 on 2026-12-16. Offline tests 6/6 PASS, host check PASS, canonical public fetch and tree reconstruction PASS, Docker build completed in 275.9 s. Canonical commit cffd4e0f86fefd4802349a9f9b19ed70934ea354; canonical tree 7d23c0279ecd62722b2c0d71d6596bbd9eabdd32. Official image HEAD 5efaed257c694e4452b4c8361aae1cd9cdefd6d1 and tree 67df329450c30a6d53661f9c01ce3d486df750ba; tree IDs differ. Official immutable image ID sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0; derived image ID sha256:d76a7ad11dd2bcc140289df4e892a94efd7ab4bd83fc78a73a58364f275f10b3. Container checks PASS (UID 1000, loopback only, canonical tree); task Python import passed. Worker failed at chdir /opt/opencode/packages/sdk with PermissionError, SDK exit 1, zero requests, zero rejections, no catalog or feedback. Independent collector emitted empty patch (SHA-256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855); worker removed. Receipt repo-preflight-2a9e608b7576482580d7f24de313dd45, FAIL_OR_UNKNOWN, 6439.15 ms excluding build. No live model score.

Correction cd543fb61e565946aade1caa7c031c8b09deb087 keeps SDK root-owned, grants read/traverse, removes group/other write and adds nonroot build-time SDK access/Bun checks. Likely cause is host private umask affecting exported directories; exact offending ancestor mode not observed. Existing UID/capability/network boundaries retained. Correction b537117a998479db0bcd6245257d0b4bf451edeb compares canonical and official HEAD tree entries (path, mode, object ID) in a separate read-only network-disabled metadata inspection container; records counts and bounded changed/added/removed path samples on host only, not file contents. Seven offline tests now authored, seventh unexecuted. The audit does not establish worktree cleanliness or why the official HEAD differs. Live inference is blocked on source mismatch pending review, even if the credential-free SDK preflight succeeds. No reference patch exposure or task substitution. Re-run preflight; review source audit before authorizing live. Both corrections exact GitHub readback verified, not executed by assistant.

## Repository preflight attempt 3 — native SDK and collector PASS; source audit open

Operator-reported revision 67cc39f, 2026-12-16. Seven offline tests PASS (0.003 s), host check PASS, canonical fetch and tree reconstruction PASS. Docker build 124.3 s, cached dependency layers reused, nonroot SDK access check PASS. Derived immutable image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785; official image sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0. Canonical commit cffd4e0f86fefd4802349a9f9b19ed70934ea354, tree 7d23c0279ecd62722b2c0d71d6596bbd9eabdd32; official HEAD 5efaed257c694e4452b4c8361aae1cd9cdefd6d1, tree 67df329450c30a6d53661f9c01ce3d486df750ba.

Receipt repo-preflight-d8eb7a891c374f309b7b653386bbc6af: PASS, SDK exit 0, three successful local fixture requests, zero real upstream attempts, zero rejections, tool feedback seen, two native tool calls, zero tool failures, three blocked fetches, six native tools retained from seven advertised candidates on all three requests, container removed. Existing SymPy test command succeeded as required by the deterministic marker protocol. Independent marker-only patch SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273. Runtime 13317.17 ms excluding build. No real model tokens measured. This completes the positive-control generation and collection gate, not a model benchmark.

Source audit: 1828 tracked entries on each side, 1758 different entries, 70 identical, no added/removed paths. Changes compare Git modes, object types and IDs together. A mode-only discrepancy (e.g. executable bits) is a hypothesis, not established by this receipt. Do not bypass the live gate. Added independent read-only metadata classifier repository_source_audit.py (9da34047f5c668c4ac74a3ab65c9ea7b65897776), using the existing immutable images and matching proof, no rebuild, no model requests. It distinguishes regular executable-bit-only differences, content/object-ID differences, type differences and missing paths. Two new offline tests authored, not yet executed. No reference files or content sent to the agent. The audit measures committed tree metadata only, not all runtime files or dependency equivalence. Live controller unchanged.

Next:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/repository_source_audit.py
```

Review the detailed output before any live run. If content differs, investigate evaluator source provenance; if only ordinary file mode changes, document the difference and review executable behavior before a narrowly scoped gate change. Preserve the passed generation proof and all failed attempts. No independent assistant execution of revised audit.

## Detailed source audit — mode-only discrepancy confirmed

Operator-reported revision f0d1a1a, 2026-12-16: audit tests 2/2 PASS. Receipt repository-source-detail.json binds to preflight repo-preflight-d8eb7a891c374f309b7b653386bbc6af and the same immutable agent and official images. All 1828 paths and Git blob IDs match. 70 entries identical; 1758 regular file modes changed from 100644 to 100755; zero content differences, type differences, additions or removals. Audit script SHA-256 e48a81a4d51b127415bca35e25a38cf61c28580ec0facf9e2ac63149e319b012. Zero model requests. The reason the official image was built with different modes remains unverified; no evidence of changed tracked file contents.

Research decision: accept this exact executable-bit-only discrepancy for the single public exploratory SymPy pilot. Keep canonical modes in the inference image and official modes in the unchanged official evaluator. Do not generalize equivalence to executable behavior, untracked files, dependencies, or other instances. This remains a restricted SDK pilot, not the formal unmodified baseline.

New entry point repository_live.py (commit cfaaf2a4b90a6dd1ff906be7c43039a10bab8924) retains the original strict gate and tested worker unchanged. It binds the mode exception to the existing passed preflight, exact task and dataset, immutable official image, canonical and official tree IDs, source hashes, detailed audit receipt, user identity, and exact 1828/70/1758 counts. It repeats the metadata comparison and checks tracked worktree differences against HEAD in fresh read-only containers before credentials. New combined suite: 11 tests (7 previously passed worker tests, 2 previously passed audit tests, 2 new gate tests not executed by assistant). No image rebuild. All original worker resource, request and tool bounds remain in force. Gate receipt embedded in the generated worker receipt. Live access remains subject to operator authorization.

```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/repository_live.py --model sofie-code-0
```

First run CODE only; review receipt and actual prediction before official grading, then repeat with THINK under the same policy. A GENERATED result is not RESOLVED; only the independent official evaluator can resolve the task. No API keys in chat or Git. New gate and runtime have not yet been executed, and exact deployment identity/context limits remain unqualified. No assistant-run benchmark or performance result. Source readback verified.

## Reviewed live entry attempt 1 — tracked worktree check blocked

Operator reported revision 499a358 on 2026-12-16: combined suite 11/11 PASS (0.003 s), host check PASS; home free space 101391740928 bytes. The reviewed immutable image and committed-tree checks reached the first tracked worktree check, which returned exit 1 from git diff --quiet on the canonical agent image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785. No key prompt, no live requests, no generated prediction. This does not establish actual modified file contents. Root with all capabilities dropped may lack access to private UID-1000 files; the prior nonroot repository preflight was clean. The exact cause of exit 1 was not established by its quiet output.

Correction ce2bf103c10644fdaf2b8bd95697cb66dfe22efd replaces the quiet Git worktree check with read-only raw Git blob hashing and executable/type verification against each image's own HEAD. The canonical image is inspected under its tested worker UID/GID and official image under nonprivileged-capability root, with the same no-network/read-only restrictions. The script reads each tracked file, checks the Git blob hash and executable mode (or symlink target), reports bounded mismatch paths and reason labels, and blocks if any entry mismatches or the count is not 1828. It does not relax the existing mode-only comparison between committed trees. A new isolated temporary-repository test checks the clean, executable-change and content-change cases; combined suite 12 tests now authored. The new test and container inspection are not yet executed. No changes to tested worker/image/preflight; no Docker rebuild needed. Rerun the same repository_live.py command and only enter credentials after both tracked worktree audits and the live gate pass. Raw hashing does not verify untracked files or all dependency integrity. Exact GitHub readback verified.

## First real SOFIE CODE repository pilot — request budget exhausted, patch retained

Operator-reported revision 8223acb, 2026-12-16, run repo-live-6379720535374e83849b41b72917d0e1. Combined offline suite 12/12 PASS (0.215 s), host PASS, raw worktree checks 1828/1828 tracked entries per image with zero mismatches. Reviewed live gate PASS, gate SHA-256 d0ec323d6e3ec988d844e00b8c13f3531b94d4ca493187230c15b64bfd2be5c9, audit receipt SHA-256 dd7d7340a70bc94aa4e4a90e5c61ca4fb771d8a984f95a23e69e87806cb2e672. Existing canonical and official immutable images unchanged. Operator authorized live inference. Alias sofie-code-0, same public SymPy instance and pinned dataset as preflight, 12-request cap, requested output cap 2048 per call, 900 s wall limit. No model revision/quantization verified.

| Request | Prompt tokens | Completion tokens | Total tokens | Upstream elapsed ms |
|---|---:|---:|---:|---:|
| 1 | 2384 | 115 | 2499 | 2067.43 |
| 2 | 2640 | 63 | 2703 | 1302.14 |
| 3 | 2732 | 50 | 2782 | 985.41 |
| 4 | 4144 | 297 | 4441 | 4249.57 |
| 5 | 4492 | 84 | 4576 | 1439.34 |
| 6 | 4639 | 692 | 5331 | 9144.91 |
| 7 | 5376 | 34 | 5410 | 907.61 |
| 8 | 6148 | 2048 | 8196 | 35731.80 |
| 9 | 8240 | 136 | 8376 | 2406.43 |
| 10 | 8584 | 264 | 8848 | 4157.54 |
| 11 | 8911 | 396 | 9307 | 5773.43 |
| 12 | 10174 | 387 | 10561 | 5718.93 |
| Total | 68464 | 4566 | 73030 | 73884.54 |

All 12 real attempts HTTP 200 and matching reported alias. All 11 later requests rejected locally with HTTP 429 route_or_budget; no additional upstream attempts. SDK exit 1, FAILED_OR_UNKNOWN, 12 native tool calls, 2 tool failures (unknown error type), 19 blocked fetches, 23 catalog calls, feedback seen. Worker elapsed 176723.34 ms, including execution and collection/cleanup, excluding preliminary gate checks. Container removed. Independent patch SHA-256 fb98920b3f5e8182ebf169b56ec64eb1e564d8b4132a4ceff1400c68e4833472. Nonempty patch hash differs from empty SHA-256, private prediction.jsonl retained in state/runs/repo-live-6379720535374e83849b41b72917d0e1. Status INCOMPLETE_PATCH, official correctness UNKNOWN pending evaluation. Do not discard or repair the patch, rerun to replace this attempt, or increase the budget retrospectively.

Findings: provider-reported input accounts for 93.75% of summed tokens (not necessarily billable uncached tokens); prompt grew from 2384 to 10174 tokens, 4.27x. Request 8 reached the requested output cap, but finish reason not logged. Eleven post-budget rejections show a termination/retry interaction worth investigating; local rejections consumed no additional SOFIE requests. Difference between total worker elapsed and summed upstream elapsed is 102838.80 ms; cannot attribute it entirely to retries because tool time, SDK processing, startup, patch collection and cleanup are included. Tool error root causes and contents of the patch not inspected by assistant. These observations motivate future context/budget/tool diagnostics and graceful stop experiments, not proof of harness improvement or general model ability.

Next: inspect the candidate patch on the authorized disposable research host, confirm its hash and the official image identity, then evaluate the original prediction without any additional model inference. Do not use the reference solution or modify generated code. Official evaluation runs generated code; retain separate evaluator container and approved disposable environment. After grading, run THINK once with the same predeclared limits and task, then grade its original prediction even if the agent ends incomplete. No assistant-run evaluator or source changes in this recording step.

## First real SOFIE CODE official evaluation — RESOLVED

Operator-reported 2026-12-16: official evaluation opencode-pilot-1f307f815c0a42738b9cde8b3d1e0552 of the retained prediction from repo-live-6379720535374e83849b41b72917d0e1. Instance sympy__sympy-20590, dataset revision 78f471bf655a3137b2e8a75af1501690ec009ec3, SWE-bench evaluator 5.0.1, official image tag swebench/sweb.eval.x86_64.sympy_1776_sympy-20590:latest. Evaluator exit 0, report found, verdict RESOLVED. Prediction SHA-256 e1299550cebc666b3364a28d86c0cb57d0ee40b88d6ee08f063ac39f41b9081b. Official progress duration 23.66 s. One submitted, completed and resolved; zero unresolved, incomplete, infrastructure failures, ambiguous failures, empty patches, errors or unstopped containers. One retained image. No additional model requests during grading.

Combined outcome: one public real-repository issue resolved by sofie-code-0 through the restricted pinned OpenCode SDK pilot, using 12 actual upstream requests, 68464 prompt tokens, 4566 completion tokens, 73030 total reported tokens, and 176723.34 ms worker elapsed. Preserve INCOMPLETE_PATCH as the generation-session status and RESOLVED as the independent correctness verdict; neither overwrites the other. The eleven post-budget local rejections and two native tool failures remain recorded. This is a successful one-instance exploratory result, not full-suite accuracy, evidence of superiority over another harness/model, or a formal baseline. Evaluation receipt identifies the official image by tag; its digest was verified before generation but not independently re-recorded by the evaluator receipt. Patch contents and test-by-test logs not independently inspected by assistant. Evidence is operator-reported terminal output.

Next: matched THINK run, using the existing repository_live.py entry point, same immutable images, task, dataset, six native tools, 12 upstream requests, 2048 requested output tokens per request and 900 s worker limit. Preserve all outcomes, even incomplete sessions, and grade the original prediction separately if one is generated. No change to model runner, budget, task or evaluator before the matched run. Unknown exact deployed model revision/quantization and possible public-task contamination remain limitations.

## Matched real SOFIE THINK repository pilot — identical patch hash, grading pending

Operator-reported revision 48a92df, 2026-12-16, run repo-live-b00d66acfc5c4162b7f7c5767f44c070. Combined offline tests 12/12 PASS (0.182 s), host PASS, both raw tracked worktree audits 1828 entries and zero mismatches, reviewed live gate PASS. Same task, dataset, immutable agent/official images, source hashes, gate hash, six native tools and predeclared request/output/wall limits as CODE. Alias sofie-think-0.

| Request | Prompt tokens | Completion tokens | Total tokens | Upstream elapsed ms |
|---|---:|---:|---:|---:|
| 1 | 2446 | 96 | 2542 | 1912.31 |
| 2 | 2683 | 103 | 2786 | 1719.22 |
| 3 | 2839 | 57 | 2896 | 1107.99 |
| 4 | 4079 | 200 | 4279 | 2949.96 |
| 5 | 4395 | 51 | 4446 | 1045.40 |
| 6 | 4531 | 59 | 4590 | 1116.46 |
| 7 | 5328 | 604 | 5932 | 7975.46 |
| 8 | 6048 | 93 | 6141 | 1956.78 |
| 9 | 6660 | 592 | 7252 | 8114.81 |
| 10 | 7275 | 272 | 7547 | 3254.74 |
| 11 | unknown | unknown | unknown | 1780.81 |
| 12 | unknown | unknown | unknown | 1643.39 |
| Known subtotal / elapsed sum | 46284 | 2127 | 48411 | 34577.33 |

Ten accepted HTTP 200 responses, two upstream attempts recorded UNKNOWN with ValueError/unapproved argument, nine subsequent local 429 rejections; 12 actual upstream attempts, 21 catalog calls, 13 native tool calls, three tool failures (unknown type), 16 blocked fetches, feedback seen, SDK exit 1, FAILED_OR_UNKNOWN. Container removed. Worker elapsed 131861.57 ms, 25.39% lower than CODE on this single matched pair. Known input share 95.61% across ten accepted responses; complete token total unknown. Do not claim a token saving based on incomplete counters. Unknown argument details and provider HTTP status for rejected responses are not established by receipt. Upstream time sum includes both UNKNOWN attempts.

Generation status INCOMPLETE_PATCH. Candidate patch SHA-256 fb98920b3f5e8182ebf169b56ec64eb1e564d8b4132a4ceff1400c68e4833472 matches CODE's reported patch hash exactly. Independent THINK correctness verdict remains pending. Prediction retained at state/runs/repo-live-b00d66acfc5c4162b7f7c5767f44c070/prediction.jsonl. Same patch hash supports likely equivalent patch content, but neither actual file bytes nor evaluation outcome independently inspected by assistant. No model ranking or general efficiency claim. Both generation attempts, including all failures, are retained unchanged.

Next: inspect the retained THINK candidate patch and grade its original prediction with the official evaluator on the authorized disposable host. No new model calls, no budget change, no reference solution or patch editing. After grading, close the exploratory matched pilot and investigate budget-stop behavior, tool argument validation/diagnostics and context growth before designing controlled harness comparisons.

## Matched SOFIE THINK official evaluation — RESOLVED; exploratory pilot closed

Operator-reported 2026-12-16: official evaluation opencode-pilot-e52ee82dc0bc43e99db7afe12099c147 of original retained prediction from repo-live-b00d66acfc5c4162b7f7c5767f44c070. Instance sympy__sympy-20590, dataset revision 78f471bf655a3137b2e8a75af1501690ec009ec3, evaluator 5.0.1, image tag swebench/sweb.eval.x86_64.sympy_1776_sympy-20590:latest. Evaluator exit 0, report found, official verdict RESOLVED. Prediction SHA-256 72a1d455116f7342fd76c616f4a681ce487c1c72e5912dda5aaec568e9f5a7e4. Official evaluation duration 22.68 s. One submitted, completed and resolved; zero unresolved, incomplete, infrastructure failures, ambiguous failures, empty patches, errors or unstopped containers. One retained image. Zero additional model requests for grading.

### Matched exploratory results

| Metric | CODE | THINK |
|---|---:|---:|
| Official resolved | 1/1 | 1/1 |
| Generation status | INCOMPLETE_PATCH | INCOMPLETE_PATCH |
| Actual upstream attempts | 12 | 12 |
| Accepted responses | 12 | 10 |
| Known prompt tokens | 68464 | 46284 |
| Known completion tokens | 4566 | 2127 |
| Known total tokens | 73030 | 48411 |
| Complete token total | 73030 | UNKNOWN |
| Worker elapsed ms | 176723.34 | 131861.57 |
| Upstream elapsed sum ms | 73884.54 | 34577.33 |
| Native tool calls | 12 | 13 |
| Tool failures | 2 | 3 |
| Local post-budget 429 rejections | 11 | 9 |
| Official evaluation duration s | 23.66 | 22.68 |
| Worker removed | yes | yes |

Both candidate patch hashes fb98920b3f5e8182ebf169b56ec64eb1e564d8b4132a4ceff1400c68e4833472. Two resolved model-task combinations on ONE unique real issue. Combined 24 actual upstream attempts, 22 accepted responses, 121441 known tokens (not a complete aggregate), 25 tool calls, five tool failures, 20 local post-budget rejections, 308584.91 ms combined worker elapsed. THINK observed worker elapsed 25.39% lower in this pair; no complete token comparison or model ranking supported. Both generation sessions ended incomplete despite independently resolved patches. No claim of full-suite accuracy or improvement over default OpenCode. Same issue, frozen restricted SDK worker and immutable generation environment, sequential single runs; model revisions/quantization and provider load unknown. Public example contamination possible. Evaluation receipts identify image tag, not an independently measured grading-time digest. Actual patch bytes and test-level logs not independently inspected by assistant. All prior failures retained.

### Next research gate

Freeze this paired pilot as historical evidence. Do not tune against the reference patch or repeat until a desired score. Before production implementation, design a credential-free experimental termination/telemetry prototype: (1) preserve independent execution and correctness statuses; (2) stop budget-exhausted requests without retry loops, retaining candidate state; (3) record usage even when response validation rejects a returned response, distinguishing unknown counters; (4) capture bounded tool name/reason and finish-reason telemetry; (5) separate model/SDK/tool/collection elapsed timing. Test invariants with deterministic mocks before any live comparison. Treat context optimization as a separate experimental intervention after measuring overhead and verifying that evidence and tool-call relationships are preserved. P0.2 Kiro capability mapping, P0.3 related work, full P0.4 inventory, formal P0.5 baseline, P0.6 architecture choice and P0.7 approval remain open. Predeclare a diverse matched task set and holdout before claiming performance gains. No implementation of these proposed improvements in this recording commit.
