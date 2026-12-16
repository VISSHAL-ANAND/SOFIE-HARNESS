# EC-06 — integration and comparative benchmark protocol

Status: EC-06a implemented, acceptance pending. EC-06b protocol draft, live runs NOT approved or implemented. This does not close Phase 0.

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
