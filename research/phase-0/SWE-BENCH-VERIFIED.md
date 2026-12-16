# P0.5b — Real repository benchmark: SWE-bench Verified

Status: official evaluator preparation implemented; host preflight, dataset download and official grading NOT RUN. Live native OpenCode agent adapter for this environment is a subsequent gate. No model performance result yet.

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

- SWE-bench Verified snapshot: SWE-bench/SWE-bench_Verified revision fd80552a1f66168960a36eb84c498a0d535eacfb, test split. Verify 500 instances and exact row identity at runtime.
- Pilot: sympy__sympy-20590, sympy/sympy, the official documented installation smoke instance. Its base commit is obtained from the pinned dataset, not invented. Public exploratory example, not held-out or representative; possible model training contamination.
- Official evaluator version 5.0.1 pinned; record resolved Python dependency versions, dataset file hashes and unique run ID. Record actual Docker image IDs/digests before agent measurement. Dependency versions are recorded, not yet a fully hashed lockfile. Use fresh evaluator working directories to prevent reuse of cached results across patches.
- State stored privately outside project at ~/.local/state/sofie-swebench-verified. agent-input.json contains only instance_id, repo, base_commit and problem_statement. evaluator-instance.json contains private evaluator-side row, including reference patch, test patch, hints and grading fields. Never expose full row, cache, evaluation logs, gold results, controller working directory or solution files to agent.
- Gold validation uses the official evaluator only, on a separate disposable evaluation container. It does not supply model training, tool output or prompt content. Do not use an agent workspace derived from a gold-run container.

## Next gate — native OpenCode generation

Prepare the unmodified OpenCode v2.5.1 runtime at commit d98c6c183c72d0f9aa66108721b2a27c04936df2 in a separate disposable task container, with the same benchmark repository base and dependencies. Before inference, demonstrate no gold fields or future git history accessible; clean repository, no upstream remotes, no host home or Docker socket mounts, no ambient credentials, no external network, nonprivileged runtime, restricted SOFIE-only relay on a private transport, time/memory/CPU/request limits and verified cleanup. Do not enable shell on the old same-UID host-based synthetic runner. Keep evaluator in its own fresh container. Official evaluator may use its standard Docker setup; do not conflate it with inference isolation.

Proposed initial live pilot: one run per alias, same task, tool policy and budgets, after sandbox and model context/quota checks. Freeze budgets before starting. Agent may inspect the base code and run repository tests in its sandbox; no issue/PR retrieval or reference patch access. Capture git diff, model identity/usage/latencies, tool failures, exit status, and environment fingerprint. A generation adapter is not yet implemented; this document does not claim a runnable end-to-end baseline.

When the adapter produces an actual JSONL prediction with official fields instance_id, model_name_or_path (opencode-2.5.1/sofie-code-0 or opencode-2.5.1/sofie-think-0), model_patch, evaluate it with:

```bash
"$HOME/.local/share/sofie-swebench-venv/bin/python" research/phase-0/swebench_verified.py evaluate --model sofie-code-0 --prediction /path/to/actual-prediction.jsonl
```

Only use a genuine agent-generated prediction. The controller validates schema and identity, invokes official local grading, retains a private receipt and distinguishes RESOLVED, UNRESOLVED and UNKNOWN. It does not generate patches. The reference preflight is separate. No upload to third-party leaderboards or external model APIs.

## Formal study

After the initial real-issue pilot, choose a predeclared stratified subset covering repositories and issue types, record selection seed and dataset revision, then expand as quota allows. Use matched fixed-model runs of original OpenCode versus SOFIE HARNESS with identical tasks, environment, budgets and evaluator; separate model-routing comparisons from harness-only effects. Report resolved/attempted tasks, missing/infrastructure failures, usage, timing, safety and uncertainty. Do not report a single public smoke example as SWE-bench Verified full-suite accuracy. Consider newer decontamination-aware datasets and review the exact model deployment inventory before final claims.

## Sources and verification

- Official package 5.0.1: https://pypi.org/project/swebench/5.0.1/
- Dataset snapshot: https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/commit/fd80552a1f66168960a36eb84c498a0d535eacfb
- Official evaluator and prediction format: https://www.swebench.com/SWE-bench/guides/evaluation/
- Official documentation confirms real repository patches, Docker grading, unique run IDs, and per-run resolved/unresolved results. Implementation uses the documented legacy module invocation and v5 results path; exact installed-package behavior still requires runtime check.

Controller and setup script committed and exact readback checked. Five offline tests authored but not executed by the reviewing assistant. No host/Docker access, downloaded dataset or evaluator run in this turn. No live requests.
