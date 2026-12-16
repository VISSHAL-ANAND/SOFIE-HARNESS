# EC-06 — integration and comparative benchmark protocol

Status: EC-06a PASS in deterministic native integration (operator-reported 2026-12-16). EC-06b candidate manifest planner implemented; live runs NOT approved or implemented. This does not close Phase 0.

## EC-06a: integrated native fixture

Use integrated_harness_probe.py with the same immutable agent image, original task projection, sandbox, native tools and existing local-only relay. Pinned CODE fixture profile (synthetic only). All sessions receive the same prompt and scripted tool actions: intentionally missing read, two identical source-page reads, shell test and marker creation, marker read, final response. Validate real native error feedback and tool-call identities before continuing; check exact duplicate projection preserves the first full result and error. Independently hash the exported candidate against the historical marker.

Three fresh worker runs:
1. Projection off, request cap 6; complete.
2. Projection on, request cap 6; complete, strictly positive serialized request byte savings.
3. Projection on, request cap 5; stop on first denied sixth continuation and preserve the same marker patch. The final marker-read feedback is not delivered to the fixture in this arm because that continuation is denied; the separate collector checks actual patch bytes.

All three must pass, settle every admitted request, preserve identical marker hashes, clean up and consume zero SOFIE requests. Both normal arms require five tool calls, one intentional failure, six accepted local calls, SDK completion. Stop arm requires five accepted calls, exactly one denied continuation, explicit budget-stop status. Five offline test methods. The control arm here is projection-off within the experimental controller, NOT stock OpenCode. The third arm uses a different budget and is a safety boundary test, not an efficiency comparison. Official SWE-bench verdict remains UNKNOWN for these fixtures. No live model behavior inferred.

Run on the same approved disposable host:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/integrated_harness_probe.py
```
Expected integrated_harness_summary PASS. No API key or rebuild. Private receipts retained separately.

## EC-06b: proposed real comparative experiment

Hypothesis: a separately versioned execution-control intervention can reduce wasted requests and serialized context while maintaining independently verified task resolution under identical hard bounds. A context-only intervention may reduce input usage but harm reasoning; test separately before combining. Routing is excluded from fixed-model comparisons. No model ranking is established by the exploratory SymPy issue.

### Experimental arms

- A: pinned stock OpenCode v2.5.1 execution policy with minimal common isolation, approved provider adapter and independent patch collector. Qualify its executable path and document all deviations from stock before labeling it a baseline.
- B: same model revision, prompts, tool schemas, permissions, repository snapshot, hardware and evaluator, with EC-01 budget-stop/telemetry intervention. No context rewriting.
- C: optional paired context-only or combined arm after B has passed its safety gates. Preregister as a new experiment, not a replacement for failed B runs.
- EC-02 observed native error feedback and EC-04 independent grading are common measurement/verification infrastructure where possible, not automatically performance interventions. EC-05 routing is tested separately with actual approved inventory.

### Proposed initial task sample and cost envelope

12 unique public SWE-bench Verified tasks from pinned revision 78f471bf655a3137b2e8a75af1501690ec009ec3, excluding sympy__sympy-20590 and any other previously inspected/tuned instances. Four tuning tasks and eight untouched evaluation tasks, with repository diversity. Before live inference: freeze exact IDs, dataset hash, base commit, official image digest, deterministic seeded selection procedure, exclusion reasons, task splits, arm source hashes, evaluator version, model deployment identity and quotas in a signed-off manifest. A suggested selection method is sort eligible instances by SHA-256 of a recorded seed plus instance ID, apply a predeclared per-repository cap, choose four tuning and eight holdout without seeing solutions. If insufficient eligible tasks, block and revise the design explicitly, never silently substitute. The precise IDs are not yet selected or locked. Public benchmark contamination remains possible.

Two models x two arms x twelve tasks x two repetitions = 96 planned generation runs (32 tuning, 64 holdout). With 12 requests per run, maximum 1152 upstream attempts for these two arms, excluding qualification/preflight; requested output cap 2048 per attempt, not a guarantee of provider token cost. Fixed 900 s worker limit as an initial proposal, subject to operator approval before locking. No external models. Run sequentially or on independently qualified equal hardware with balanced randomized arm order; record model endpoint load/time and deployment drift. Do not execute until quota/storage/host isolation/model inventory gates pass. This small sample is exploratory; it cannot establish statistical noninferiority or general superiority.

### Outcomes and reporting

Primary: official resolved fraction over all scheduled runs, with unresolved/unknown/infrastructure failures and missing attempts explicitly counted and reported. Report paired per-task wins/ties/losses and uncertainty grouped by task (repetitions not independent tasks). Secondary: prompt/completion/total reported usage with completeness flags, worker/evaluator duration, upstream attempts, post-budget denials, tool failures, termination status, patch preservation and permission violations. Unknown usage never zero; do not compare incomplete totals as complete. Report latency and usage for all runs and separately for mutually resolved pairs, avoiding selection-bias claims. Compare at equal budgets. No extra retries to cherry-pick successful patches. Include exact source/input/output hashes, run IDs and independent evaluator receipts; store private raw logs/patches outside Git. No reference patch or test labels exposed to inference.

Predeclared acceptance gates: no unauthorized tool/model/route, no request-cap overrun, reproducible isolation and evidence chain, no missing or ambiguous evaluator evidence silently accepted. Descriptive target for later review: maintain or improve observed held-out resolution and reduce post-budget denials; do not declare a statistically proven improvement from a small sample. Quantitative token/latency targets and any noninferiority margin require a justified sample-size design and approved baseline, before holdout execution.

### Blockers before live comparison

- Exact SOFIE deployment revisions, quantization, context limits and authorized quota inventory are unknown.
- Stock OpenCode baseline path versus restricted SDK pilot is not yet qualified.
- Multi-instance immutable build/evaluation pipeline, positive/negative controls and stronger isolation must be validated; current runner is hard-bound to one public issue.
- Actual task manifest, source freeze, approval and capacity checks pending. Existing host has roughly 101 GB home free space; full-suite guidance 120 GB free storage, Docker root capacity separate.
- Cooperative cancellation, safe concurrent in-flight shutdown and live transport integration still open. Fixture policy is not production routing.
- Remaining P0.1–P0.7 research/spec gates must be reviewed before production implementation.

## EC-06a operator acceptance — PASS

Revision c549809, 2026-12-16; five offline tests PASS (0.002 s). Host and immutable canonical worktree audit PASS, 1828 entries and zero mismatches. All three native fixtures PASS, same immutable image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785.

| Metric | Original | Projected | Budget stop |
|---|---:|---:|---:|
| Run | integrated-mock-41f1821c517841918289484f61fcbabf | integrated-mock-78a73a0f9bec48d69621f3489e515293 | integrated-mock-b436b98b04e340f18695dbc0a657f5db |
| Accepted / settled | 6 / 6 | 6 / 6 | 5 / 5 |
| Denied | 0 | 0 | 1 |
| Original serialized bytes | 75239 | 75235 | 59959 |
| Fixture bytes | 75239 | 69964 | 56445 |
| Saved bytes | 0 | 5271 | 3514 |
| Saved percent of same run | 0 | 7.01 | 5.86 |
| SDK exit | 0 | 0 | 143 |
| Execution | COMPLETED | COMPLETED | BUDGET_STOPPED |
| Elapsed ms | 11256.41 | 11235.60 | 11460.76 |

Normal arms each reported five native tools and one intentional failure. Stopped arm had no final marker feedback delivered to fixture; collector independently verified patch. All had error and duplicate feedback, zero in-flight requests, container removed, identical historical marker SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273. All official correctness statuses UNKNOWN (no grading of mock marker as solution); zero upstream attempts. Source integrated_harness_probe.py SHA-256 97e61dac6472019b66dca918b722b0f4b9dde2179e184b1e50c033540090e513. Summary PASS. This establishes tested integration, not actual token saving, speed improvement, production routing or superiority to stock OpenCode. The projected full-budget run's own before/after byte totals are the denominator, not the original control's slightly different request history.

## EC-06b.1 — candidate manifest and paired schedule

Implemented benchmark_plan.py at 84c5b51bde27eae092f9398cb197de62fedfb324. Seven offline tests authored, runtime pending. From the existing pinned dataset cache (default offline), project only instance ID, repository, base commit and official image reference for 500 rows. No problem statements, reference patches, test labels or solution fields used for selection. Sort by SHA-256 using fixed seed sofie-ec06b-v1-20261216; exclude prior public smoke instance, accept additional operator prior exposure exclusions before creating candidate. Four tuning tasks from four distinct repositories, eight holdout tasks from eight distinct repositories, at most two issues per repository across splits. Fail closed if insufficient; do not silently change seed or cap. Selection uses no scores/difficulty or labels, and is not representative stratification.

Create 96 unique scheduled jobs, 32 tuning then 64 holdout. Two fixed model aliases, two unqualified arms, two repetitions. Pair arms adjacent per task/model/repetition and reverse their order between repetitions; deterministic shuffled block order. Proposed request cap 12, requested output 2048, worker time 900 s. Maximum 1152 scheduled upstream attempts, not an allocation or guarantee of provider token costs. Manifest hashes canonical projected metadata catalog (not full dataset content) and candidate body; records dataset library fingerprint and revision. Image tags and model aliases are NOT immutable deployment digests. Candidate stored privately at state/comparative-candidate-v1.json, cannot be overwritten by a changed selection; identical rerun allowed. Status CANDIDATE_NOT_APPROVED, live_execution_authorized false. Prior exposure review required before treating holdout as untouched. No Docker work, actual inference or evaluation. Remaining gates include exact images, stock baseline, model deployment inventory, quotas, isolation and operator approval.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/benchmark_plan.py
```
Use --exclude INSTANCE_ID for any additional issues previously inspected before initial candidate creation. If cache missing, rerun with --allow-download for the pinned public dataset only. Use --self-test for offline tests alone. Exact GitHub source readback verified; actual catalog availability/diversity and script tests not executed by assistant.

## EC-06b.1 operator acceptance — PASS

Revision 79828d7, 2026-12-16. Seven offline tests PASS (0.006 s). Offline dataset cache selected at the expected pinned revision 78f471bf655a3137b2e8a75af1501690ec009ec3. Candidate CREATED, CANDIDATE_NOT_APPROVED, live_execution_authorized false. Candidate body SHA-256 8630487dbbb28e4ba271210fb8fdcca17c7bb51dd386c80338b08d09d9e77d1f, projected metadata catalog SHA-256 d6e667e8892ce1b173739be5a6419f768ef65455a7404baf98cf09a332d087e5. 96 scheduled runs, 1152 maximum planned requests, zero actual upstream attempts. Nine unique repositories total; four tuning and eight holdout repositories, with three overlapping repositories but no overlapping issues.

| Split | Instance | Base commit |
|---|---|---|
| tuning | pylint-dev__pylint-7080 | 3c5eca2ded3dd2b59ebaf23eb289453b5d2930f0 |
| tuning | scikit-learn__scikit-learn-13135 | a061ada48efccf0845acae17009553e01764452b |
| tuning | django__django-10880 | 838e432e3e5519c5383d12018e6c78f8ec7833c1 |
| tuning | pytest-dev__pytest-10356 | 3c1534944cbd34e8a41bc9e76818018fadefc9a1 |
| holdout | django__django-15916 | 88e67a54b7ed0210c11523a337b498aadb2f5187 |
| holdout | sympy__sympy-20428 | c0e85160406f9bf2bcaa2992138587668a1cd0bc |
| holdout | sphinx-doc__sphinx-9461 | 939c7bb7ff7c53a4d27df067cea637540f0e1dad |
| holdout | astropy__astropy-14365 | 7269fa3e33e8d02485a647da91a5a2a60a06af61 |
| holdout | matplotlib__matplotlib-24870 | 6091437be9776139d3672cde28a19cbe6c09dcd5 |
| holdout | pydata__xarray-2905 | 7c4e2ac83f7b4306296ff9b7b51aaf016e5ad614 |
| holdout | scikit-learn__scikit-learn-25973 | 10dbc142bd17ccf7bd38eec2ac04b52ce0d1009e |
| holdout | pytest-dev__pytest-7982 | a7e38c5c61928033a2dc1915cbee8caa8544a4d0 |

Operator-reported terminal output only; full private candidate not inspected by assistant. Exact model/arm/source/image bindings, prior exposure review and approval remain outstanding. Holdout problem statements, patches and test labels not inspected for this recording.

## EC-06b.2 — second-repository evaluator qualification

Implemented multi_repo_preflight.py (1bbb958445c413cdec0066ddbb49a63ebc19cffc), four offline tests authored. Restricts scope to first tuning issue Pylint #7080; validates frozen candidate body/hash, recomputes exact metadata and schedule from pinned cache, then reads only this full evaluator row and separates a four-field agent projection. Official v5.0.1 make_test_spec and run_evaluation entry point checked against pinned source. No agent launched; no model quota. Requires local Unix Docker endpoint and measurable free storage (local conservative minimum 20 GiB before image acquisition, 10 GiB afterwards; not an official full-suite requirement). Pull exactly one official linux/amd64 image if absent only with explicit --allow-image-pull. Record image ID and repository digests and compare identity before/after each control. Require gold patch RESOLVED and independently generated non-solution marker-only patch UNRESOLVED, strict report schema, no ambiguous/infra/error/empty failures or unstopped containers. Stop on failed positive control; private per-attempt evidence retained. No source changes to baseline, no all-image download, no auto deletion or sudo. New evaluator runs use official containers on the disposable research host, not a strengthened agent sandbox. Successful controls qualify this evaluator instance only; general multi-repo agent pipeline and stock baseline remain unqualified. Source exact readback verified; no assistant-run runtime tests.

Run on authorized disposable host:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/multi_repo_preflight.py --allow-image-pull
```
Downloads the Pylint evaluator image if absent; no API key. If blocked, retain receipt and diagnose rather than change task or score. No live execution authorization.

## EC-06b.2 operator acceptance — PASS

Revision 0b85556, 2026-12-16. Four offline tests PASS. Candidate/metadata revalidation and Pylint #7080 projection PASS. Run multi-repo-preflight-76e7afebc8c44609a838d939c6039287. Official image pulled linux/amd64, ID and matching repository digest sha256:3389f0d1319ca611d04a209fc30990c131e0bae9acfeb2163938c75ad23479fe, reported size 4044724631 bytes. Docker and state on same measured storage: 100599500800 bytes free before pull, 98798260224 after pull, 98764697600 after controls. No storage cleanup performed. Single-task conservative minimum passed; full benchmark capacity remains unqualified.

| Control | Verdict | Evaluator progress s | Controller elapsed ms |
|---|---|---:|---:|
| Gold | RESOLVED | 29.14 | 30373.65 |
| Non-solution marker | UNRESOLVED | 29.16 | 30195.99 |

Both evaluator exits 0, one submitted/completed each, zero infrastructure/ambiguous/empty/error/incomplete failures or unstopped containers, one retained image each. Image identity unchanged before/after both controls. Gold report SHA-256 cf2d008ae9f965cc866329d8f5035973558644b8904a1b3ad87b226d442d2474; negative report 9ce07c453e69cac43679037b0289f00ad06d0aefcb89a7114def839d39a21c53; negative prediction a6796e2b9f1b7f1f1e00e2a99d7c83cfebe748817d28367bba204250ce70edef. Dataset SHA-256 31e946c5df47442227c1e3c97b4ba82e1d5582a6142791192db920288d195cdc; agent projection SHA-256 7ed93b68711f54c6d6faad883302cefa90a7219c006f1bb983c1410b43edee6b. Source multi_repo_preflight.py SHA-256 82f0b428209078655225be341f18b713f7427bbcd5ae77bbdb233016aeca9f35. Receipt PASS, zero model requests, live execution not authorized. Pylint evaluator qualified, not Pylint agent source/environment isolation or SOFIE issue resolution. Operator-reported terminal evidence, private raw files not independently inspected by assistant.

## EC-06b.3 — stock CLI entrypoint smoke gate

Implemented stock_cli_probe.py at 143b1e9abc27dcfe1e6f0ff8e90381a51d9f8869. Static inspection of pinned upstream packages/cli package.json, src/index.ts, version.ts, commands/commands.ts, handlers/run.ts, services/server-connection.ts, services/standalone.ts, server-process.ts, util/process.ts, handlers/models.ts, run/run.ts and run/noninteractive.ts confirms native CLI source entrypoint, local source version fallback, private standalone server, explicit model selection, JSON text/step/tool/error events, and CLI cancellation path. Source package bunfig uses OpenTUI Solid preload; direct source invocation in /testbed may require further upstream build/runtime qualification. No assumption that source entrypoint is a released binary.

Four offline methods cover SSE and nonstream fixture responses, alias/feedback rejection, and JSON event parsing. On the previously proven immutable SymPy worker image, create fresh nonroot network-none container with no host mounts or real keys, same resource bounds, source entrypoint unmodified. Run version, run help, standalone model catalog, and one standalone native text-only prompt; local in-container loopback provider emits only predetermined text, maximum four mock requests, no tool calls. Require CLI output text event matching marker, step-finish event, zero error/tool events, clean repository, allowed alias/prompt feedback, all checks pass and cleanup. Record advertised catalog names, not raw messages or tool arguments; store diagnostic stdout/stderr privately. No reference data or live model requests. Version "local" is expected from unbundled pinned source and not proof of release binary packaging. This is startup/text transport smoke only; no stock coding tool path or stock-vs-intervention comparison yet. Baseline arm still unqualified. Do not run live benchmark on this result alone. Native tool fixture, matching policy and transport, exact revision/deployment and multi-repo agent construction remain next gates.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/stock_cli_probe.py
```
No image rebuild or API key. Four authored offline tests and four CLI smoke checks pending runtime. On failure inspect private stderr.log; retain receipt, no edits to pinned upstream. GitHub exact readback verified; assistant did not execute tests.

### EC-06b.3 first startup attempt — blocked; preload correction

Operator revision 12e0514, 2026-12-16. Four offline tests PASS, host and canonical worktree audit PASS (1828 entries, zero mismatches). Run stock-cli-preflight-2a85a8ea87f54cdb8698f3da2b7615d7, version check exit 1 after 235.92 ms, clean worktree, container removed, zero fixture/upstream requests. Private diagnostic: Bun 1.4.4 failed to resolve react/jsx-dev-runtime from packages/tui/src/config/v1/index.tsx. Original source SHA-256 bbd1f1de441bb987d06fcb3fc5483c390bd454effa4ffda033a2d2c2cd3aca48; upstream entrypoint SHA-256 11ee6891e259f71c16aab50a32b50eb15a75df136a4b05d06afc976f1692202c.

Pinned CLI bunfig.toml declares @opentui/solid/preload; CLI/TUI tsconfig sets jsx preserve and jsxImportSource @opentui/solid. Our direct entrypoint starts from /testbed instead of the CLI package directory. Missing JSX transform/preload is the leading explanation, not yet runtime-confirmed. Upstream standalone selfCommand relaunches Bun without forwarding Bun flags; inherited BUN_OPTIONS is therefore used to apply the installed preload to both processes, preserving /testbed cwd. Bun runtime documentation confirms --preload and BUN_OPTIONS support. Correction commit 89d3054e7334a38b48b8a55df4f883dd1eaaf711 resolves installed preload with Bun.resolveSync from CLI package, checks path, records hash and uses inherited --preload=absolute-path. Adds one offline test for rejected paths. No React installation, upstream changes, new container image, keys or increased permissions. Prior failure retained. Five offline tests and four CLI smoke checks pending operator rerun; source exact readback only. If still blocked, inspect new diagnostics and consider qualifying upstream release packaging separately.

### EC-06b.3 second startup attempt — version validator false negative

Operator revision 4244f2c, 2026-12-16. Five offline tests PASS; host and raw worktree audit PASS (1828 entries, zero mismatches). Run stock-cli-preflight-8b98d40c91ff4edc978abeedc2e8e147. Installed Solid preload resolved at /opt/opencode/node_modules/.bun/@opentui+solid@0.9.13+955bd0e0a59cdfb4/node_modules/@opentui/solid/scripts/preload.js, SHA-256 11b79b276fd38ba95b2763aa4cb3af093a04f52e65617fd95d77c59a03e145e3. CLI version exit 0 after 752.44 ms, stdout exact banner "opencode vlocal", stderr empty. Previous missing React JSX runtime error absent. Probe incorrectly expected bare local or 2.5.1. Clean worktree, container removed, zero fixture/upstream requests. Probe source SHA-256 feaf09198c81f8745712ca60eb36cef56ce7e4a1e00d1c2c554c702834d23b2a.

Correction 2c4d10c8eff7c568aea0d8dd796474b03c4b647b accepts exact upstream banner variants, records reported version and adds positive/negative version parser tests. Does not relax immutable source/image binding or accept arbitrary output. Six offline tests and four CLI checks pending rerun. Startup version command success established; standalone server, catalog and text path not yet established. No new image or live inference.

### EC-06b.3 third startup attempt — PASS

Operator revision bb2e841, 2026-12-16. Six offline tests PASS; host and raw worktree audit PASS (1828 entries, zero mismatches). Run stock-cli-preflight-4bb51cd36495491897e2d878a2ec0549. Immutable worker sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785, pinned upstream d98c6c183c72d0f9aa66108721b2a27c04936df2. Version banner opencode vlocal, 726.09 ms; run help 536.07 ms; model catalog 2816.73 ms; standalone text 2821.35 ms. All exit 0. Text marker true, one step finish, zero tool/error events. One accepted local SSE request, alias and prompt matched, zero denied. Repository clean, container removed, zero live requests. Source SHA-256 a28492784c6e693cfced22f65abf22b054792a6e8f6667205a020f709fb12cef. Entrypoint and Solid preload hashes unchanged from prior attempt. Catalog 12 names: edit, execute, glob, grep, question, read, shell, skill, subagent, webfetch, websearch, write. This is basic unmodified upstream source CLI compatibility, not release binary provenance or complete coding baseline. The CLI catalog differs from the SDK six-tool catalog, an explicit potential confound.

## EC-06b.4 — native CLI tool workflow qualification

Implemented stock_cli_tool_probe.py at e8b67baa4157b59abeafa71ebd8a56d307514313, separate from accepted text-only probe. Static pinned schema inspection confirms config.permissions is an ordered Permission.Ruleset array with action/resource/effect, and whole-tool filtering uses actions rather than names. Apply same intended deny-all then explicit read/edit/glob/grep/shell allowances and external_directory deny as the restricted SDK pilot, through native CLI configuration (SDK used session-level rules and catalog hook; actual equivalence not presumed). Native CLI remains unmodified, no catalog-hook intervention. Fixture emits only the original harmless shell test/marker command and read, then final text after matched tool feedback. Same immutable SymPy source worker, no mounts, keys or external network, three-request local cap, checks version/help/catalog/native tool execution, two successful native tool events, marker-only worktree, independent collector and exact historical marker patch hash. Five offline tests authored. Record actual advertised catalog and whether every request matches six SDK names; extra advertised names do not invalidate this harmless workflow smoke but do block a claim of equivalent tool exposure. No inference, no live benchmark permission. Not a fully matched arm comparison: same prompt/tool schemas/config/transport, actual permissions, budget control behavior, task isolation and model deployment identities still require qualification. Source exact GitHub readback, runtime pending.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/stock_cli_tool_probe.py
```
No rebuild or SOFIE API key. Inspect new private receipt and diagnostics on failure.

## EC-06b.4 operator acceptance — PASS

Revision c497e74, 2026-12-16. Five offline tests PASS. Host and canonical worktree audit PASS (1828 entries, zero mismatches). Native run stock-cli-tool-preflight-7c1c74b072b148c5adb5e18fa9a145a0, immutable image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785. All four CLI checks exit 0: version 715.38 ms, help 554.61 ms, catalog 2740.25 ms, tool run 4495.02 ms. Three accepted local SSE requests; two completed native tool events (shell, read), three step finishes, no error events or denied fixture calls, marker-only worktree and independent patch SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273 matches historical marker. Container removed, zero actual upstream attempts. Source SHA-256 900dbff0ac8f0839f194709d8e1614d81fe70aa200feec74104fc489ad096bf9. Every request advertised seven tools (edit, glob, grep, opencode_worktree_remove, read, shell, write); catalog_matches_sdk_six false. Extra tool not invoked. The intended restrictive policy did not establish identical catalog exposure to the SDK. No claim of permission bypass or safety of the extra tool from this evidence.

## EC-06b.5 — matched native CLI budget-control experiment

Implemented matched_cli_budget_probe.py at 1d5c7d12b2f2fface466f8391814f317fc717e04. Methodology decision: use the same unmodified upstream source CLI, common deny-by-default configuration, provider adapter, local endpoint implementation, prompt, model alias, tool catalog, immutable image, collector and hard request cap in both arms. Do not compare stock CLI with the six-tool SDK as though only one intervention differed. A rejects excess valid requests with HTTP 429 and permits native CLI settlement, bounded by a common 20-second post-denial watchdog. B sends the same rejection then requests CLI SIGTERM immediately; if grace expires, SIGKILL is a failed treatment boundary. Common 90-second outer worker deadline; fixture only. Both arms use the same EC Controller for atomic admission/telemetry, so the intervention under test is timing of supervised stopping, not all EC features. No claim that the constrained control is a default unrestricted stock product.

Four fresh runs: A/B at cap 3 (normal completion) and A/B at cap 2 (marker preserved after denial). Same scripted shell/read/final sequence from accepted CLI probe. Validate exact seven advertised names and hash canonical tool schemas on each admitted request; require paired hashes equal. Extra worktree tool remains advertised in both arms but is never emitted by the fixed fixture. No live approval; before live use it must be removed or explicitly governed and tested. Four offline tests cover schema matching, rejection and cap. For normal pair require complete CLI outcome, zero denial; for exhausted pair require both admitted requests settled, one or more denials, B budget-triggered SIGTERM, no final response marker, independent patch hash match in every arm and cleanup. Record denied attempts and elapsed time without claiming improvement in advance. Equal caps within each pair; the cap-2 and cap-3 runs are different tests, not an efficiency comparison. Actual inference zero; synthetic fixture usage is not model usage. No changes to frozen source, image, accepted probes, or candidate task schedule; candidate arm definitions require explicit revised binding before any live runs.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/matched_cli_budget_probe.py
```
No API key or rebuild. Source exact readback verified, runtime not yet executed. Multi-repo agent environment and live provider transport, security of remaining tool exposure, deployment identities, quota and benchmark authorization still gated.

## EC-06b.5 operator acceptance — PASS

Revision 558cde0, 2026-12-16. Four offline tests PASS; host and canonical worktree audit PASS (1828 entries, zero mismatches). Four fresh native fixtures on image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785. All PASS, same canonical catalog hash 59a11720255ad74fe2b64220fb086a428d5f19b2da60c2d73126ba8cbb023935, matching prompt flags, same marker patch SHA-256 3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273, two completed native tools each, zero invalid requests, all admitted requests settled, cleanup true, zero upstream attempts.

| Arm / cap | Run ID | Accepted | Denied | Worker elapsed ms | Stop trigger |
|---|---|---:|---:|---:|---|
| A / 3 | matched-cli-e301ef13d814400999ed6337f1f094e5 | 3 | 0 | 5189.70 | none |
| B / 3 | matched-cli-c40f75a3a78643bf860ff2fd9cbb54c3 | 3 | 0 | 5227.45 | none |
| A / 2 | matched-cli-2f7b96a706924acc8e9861cd0383a54f | 2 | 4 | 25150.58 | COMMON_DENIAL_WATCHDOG |
| B / 2 | matched-cli-80bae59f0d484befb1f503e2971ab6b9 | 2 | 1 | 5508.05 | BUDGET_DENIAL |

Cap-3 both CLI exit 0 and final marker seen. Cap-2 both SIGTERM, CLI exit 143, final response not seen, independently preserved patch. Worker elapsed reduction at cap 2 = (25150.58 - 5508.05)/25150.58 = 78.10%, absolute 19642.53 ms; denied continuation reduction 75% (4 to 1). At cap 3 B took 37.75 ms longer (~0.73%). One pair per cap, scripted local fixture, not repeated statistical evidence. A has a configured 20-second denial watchdog and B stops on first denial; elapsed reduction is conditional on this design. Same accepted requests and synthetic token counters in each pair; no measured reduction in billed tokens or accepted model calls. No official grading of marker as solution. The seven advertised tools are matched between arms, not qualified for arbitrary model execution. Source SHA-256 matched_cli_budget_probe.py 37eaa3229b2f8ab747f08ac8c4de394e9b813d82fee878f32dccb073087ab78c, execution_control.py 6f7a629bfbab7bd69878df6a21fc2af25f099dd7ceb0dcf4888ea59773f19870, stock_cli_tool_probe.py 900dbff0ac8f0839f194709d8e1614d81fe70aa200feec74104fc489ad096bf9. Eight checks PASS (four offline and four native). Operator-reported receipts, no assistant rerun. Live execution remains unauthorized.

## EC-06b.6a — Pylint canonical source gate

Implemented pylint_source_gate.py at a8170387187aa3150348d420dbb3be5ddb796302. Bind frozen candidate and prior Pylint evaluator receipt to exact agent input hash and both independent official report hashes; recheck verdicts and current official image identity. Fetch only the candidate's Pylint base commit by HTTPS in a temporary credential-free Git repository, with no checkout or reference solution access. Inspect read-only official image tracked Git metadata without mounts or network. Compare path/blob/type/mode metadata using accepted audit classifier; report counts only (no differing path samples or file contents). Explicit outcomes EXACT_TRACKED_TREE_MATCH, MODE_ONLY_REVIEW_REQUIRED or CONTENT_OR_STRUCTURE_REVIEW_REQUIRED. AUDIT_COMPLETE means metadata comparison completed, not that mismatches are approved or live worker is ready. This is not a raw on-disk worktree audit; untracked files, installed environment and image layers require separate review. No new image build, inference, agent launch, or holdout row access. Four offline tests authored, runtime pending. No implicit expansion of the historical SymPy mode-only exception to Pylint.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/pylint_source_gate.py
```
Requires network access to fetch the exact public Git base commit, not SOFIE credentials. Source exact GitHub readback verified. Next gate canonical source reconstruction and isolated native CLI worker on Pylint; also common provider transport and extra-tool restrictions before live execution. No performance claim or Phase 0 exit on this audit alone.

## EC-06b.6a operator acceptance — AUDIT_COMPLETE

Revision e2e9cb1, 2026-12-16. Four offline tests PASS; host/storage check PASS, Docker and state free 98478473216 bytes. Run pylint-source-gate-64e6a80c0f0e4603899fb37372587138, candidate and Pylint evaluator evidence bound. Canonical commit 3c5eca2ded3dd2b59ebaf23eb289453b5d2930f0, tree bd33b01d14be515d58ff55cb4877e04682a81a94; official image sha256:3389f0d1319ca611d04a209fc30990c131e0bae9acfeb2163938c75ad23479fe, HEAD 64e918f89c57906880665890f779c2d82a694ef4, tree 3a55ae29baa8adf26e0f8211d621806f435f1580. Both trees 3323 entries, 8 exact and 3315 mode-only 100644->100755, zero content/type/add/remove differences, same paths/blob IDs. Decision MODE_ONLY_REVIEW_REQUIRED. Source SHA-256 8114544b2453f1ffed9dc8a083a8c1cb01bebc3d08031e56c4fa1af4366cddaa. Zero model requests. This is tracked-tree metadata, not raw disk or proof that file modes cannot affect behavior. Operator-reported evidence; no live approval.

## EC-06b.6b — canonical Pylint worker and native mock CLI

Implemented pylint_worker_preflight.py at 2d1382f1b7d1fdc94734564901b7158c424ad3a9. Narrow review decision: allow reconstruction and credential-free testing for this exact Pylint task/image/tree pair only, preserving canonical permissions; no live mode exception granted. Bind the prior candidate, evaluator controls and exact source audit evidence. Fetch only canonical base commit in temporary credential-free checkout, export tracked files without history, reject unsupported symlink/submodule entries for existing collector. Build from retained Pylint official image and copy only pinned Bun, OpenCode dependency tree and trusted collector/checks from immutable previously accepted SymPy worker. No package install, Docker build network disabled, no evaluator input, reference patch or real key copied. Restore original tracked source modes, require exact reconstructed Git tree and raw tracked-file audit of all 3323 entries. Fresh nonroot worker with network none, no host mounts, capability drop, memory/CPU/PID bounds and no-new-privileges. Check Pylint import originates from /testbed. Reuse hash-bound accepted CLI fixture with only fixed shell command adapted from SymPy test invocation to Pylint import smoke; native shell/read/marker sequence and independent collector remain. Require same marker patch hash, cleanup and zero inference. Three offline test methods authored, runtime pending. This is a Pylint import and CLI smoke test, not a Pylint repository test-suite pass or live coding solution. Copying runtime across task images may reveal native library compatibility issues; original official base layers and installed environment are not fully audited for leakage. Agent isolation/security and live provider transport remain gated.

Run:
```bash
git pull origin main
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/pylint_worker_preflight.py
```
Fetches public base commit and builds one local worker image from existing images; no reinstall or model API key. Requires 20 GiB measured free before build and 10 GiB after, conservative local thresholds only. Preserve original images and private receipts. Exact source readback verified; no assistant-run runtime test.

### EC-06b.6b operator result — deferred

Revision 953859e, 2026-12-16. Three offline tests PASS, host/storage checks PASS (98396762112 bytes measured free), canonical Git fetch completed. Run pylint-worker-preflight-2d16b828c53045b3ac3e801cc80844b4 blocked at unsupported canonical entries for this collector before image build or agent launch. Exact unsupported entry type not yet established; no collector relaxation. Source SHA-256 217b14871c76f81993437a45ec210635fe9eafc9c2e5e8d476cbdf4ed1020ad9, fixture SHA-256 f83011476924b2d9ee8f6bfc74f1918f0bd5e2118e3756a729ca9fa28be2e536. Zero inference, cleanup true. Operator directed product development instead of further benchmark infrastructure work. Defer Pylint collector and remaining benchmark qualification to Phase 6; retain frozen 96-run candidate, prior evidence, all unresolved gates, and no live authorization. See docs/phase-1/README.md. No claim of formal baseline completion.
