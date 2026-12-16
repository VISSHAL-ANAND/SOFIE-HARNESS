# P0.4a — SOFIE live API qualification (initial smoke)

Status: **Initial live smoke PASS for both models on 2026-12-16 (operator-reported); full qualification pending.**
The previously supplied non-secret configuration identifies https://llm.karunya.edu/v1 and model IDs sofie-code-0, sofie-think-0. Both model aliases responded successfully during the initial authorized live smoke; exact deployment identities are unverified. The remaining model variants, weights, quantization, tokenizer, official context and quota limits need confirmation from the institution.

## Run

From the SOFIE-HARNESS repository:

```bash
python3 research/phase-0/qualify_sofie.py --self-test
python3 research/phase-0/qualify_sofie.py --model sofie-code-0
python3 research/phase-0/qualify_sofie.py --model sofie-think-0
```

Each live invocation requires explicit operator confirmation of authorized endpoint access and sufficient quota, then prompts for that model's API key without echo. Use the correct key for the selected model. No keys are written into files, command arguments, environment variables or Git. Do not paste credentials into chat. The script sends requests only to the fixed HTTPS chat/completions endpoint, with standard TLS validation, proxies disabled and no redirect following. Do not run it with sudo or inside the loopback-only mock namespace. Use the institution-approved network and credentials. The runner is a direct API diagnostic, not the unmodified OpenCode baseline and not a production isolation boundary.

Default: one repetition and at most four sequential inference requests per model, max_tokens=512 per request (server compliance and input usage not guaranteed). Stop if rate limits or auth/server/transport failures occur; no automatic retry. If a model cannot complete within the output cap, retain the result and review before trying a higher approved cap. Optional flags: --repeats 1–5, --max-tokens 256/512/1024; only increase after reviewing the pilot and quota. The normal socket timeout is 45 seconds; this is not a strict end-to-end deadline. No load test or context sweep.

| Case | Independent criterion |
|---|---|
| Q01-text | Authenticated basic response with exact SOFIE_READY and stop finish |
| Q02-stream | Visible text matches SOFIE_READY, stop finish and DONE marker |
| Q03-tool | Exactly one probe_add function call, valid JSON integer arguments a=17, b=25, nonempty call ID and tool_calls finish |
| Q04-feedback | Send only fixed synthetic result 42 for validated call; answer exactly 42 with stop finish |

These are partial checks of Q01–Q04; no negative-authentication probe, streamed tool argument test, malformed-tool recovery, structured-output schema enforcement, context limit or throughput calibration. First visible content latency is not true model TTFT. Provider-reported usage is nullable, not estimated. If response model ID differs, the case fails pending documented alias mapping. Returned model ID alone is not proof of exact deployment identity. A missing response model ID is recorded as unknown, not verified.

Reports are private JSONL files in the operator's home directory, generated with restricted permissions. They contain case verdicts, timing, reported usage, identity-match flags, script hash and settings, not raw prompts, responses, headers or credentials. Review before sharing or committing any report. Missing or incomplete cases do not count as PASS. Strict protocol expectations may require a documented adapter for an institution-specific response format; failure does not establish general model incapability.

## Verification

Local Python self-tests: 4/4 PASS (tool schema/argument checks, fragmented visible content stream parsing and missing DONE, usage accounting, redirect rejection). The committed Git blob a1280b56ad4a259947740285279a4563b5bc591d exactly matches the locally tested script (SHA-256 954991ddaf59b7558ae31322878a5083354eacd17e90eb2f483b89a2721e3a09). Commit b6af9810edef95097c7aa1e2118ee2f238c30d71. No actual endpoint contacted or live credentials obtained by the assistant. The initial live results are recorded below; remaining qualification criteria are UNKNOWN.

After successful pilots, approve repeated trials and further Q01–Q09 coverage, then run controlled P0.5 baseline using pinned OpenCode. Do not claim P0.4 complete until model identity/capability inventory and the approved qualification criteria are resolved.

## Initial live result — 2026-12-16

Operator-reported terminal output, not independently rerun by the reviewing assistant. The operator's self-test passed 4/4. Both models passed 4/4 live cases, one repetition each, max_tokens=512. Script SHA-256 matches the committed runner. CODE manifest UTC 03:45:09; THINK manifest UTC 03:45:35. All eight responses reported the requested model alias. No weights revision or quantization reported.

| Model | Case | Status | Wall ms | First visible content ms | Prompt tokens | Completion tokens | Total tokens |
|---|---|---|---:|---:|---:|---:|---:|
| sofie-code-0 | Q01-text | PASS | 745.13 | — | 78 | 30 | 108 |
| sofie-code-0 | Q02-stream | PASS | 619.93 | 572.39 | UNKNOWN | UNKNOWN | UNKNOWN |
| sofie-code-0 | Q03-tool | PASS | 1336.87 | — | 249 | 77 | 326 |
| sofie-code-0 | Q04-feedback | PASS | 611.95 | — | 302 | 6 | 308 |
| sofie-think-0 | Q01-text | PASS | 1361.54 | — | 78 | 89 | 167 |
| sofie-think-0 | Q02-stream | PASS | 1022.00 | 971.58 | UNKNOWN | UNKNOWN | UNKNOWN |
| sofie-think-0 | Q03-tool | PASS | 1226.27 | — | 254 | 85 | 339 |
| sofie-think-0 | Q04-feedback | PASS | 510.85 | — | 307 | 17 | 324 |

Both stream checks observed DONE and stop; both tool calls passed exact name, typed arguments and tool_calls finish; both feedback calls passed exact expected answer and stop. Aggregate request durations: CODE 3313.88 ms, THINK 4120.66 ms. Known nonstreaming token sums: CODE 742, THINK 830; streaming usage absent, so complete token totals and throughput are not known. Single-trial latency is exploratory, confounded by load, output length and order. No model ranking or harness improvement claim. The private reports remain with the operator; no credentials, raw prompts or responses committed.

Next diagnostic: if authorized quota permits, four additional repetitions per model at the same 512 output-token cap (up to 16 requests per model), retaining all trials. Example: python3 research/phase-0/qualify_sofie.py --model sofie-code-0 --repeats 4 and equivalent for sofie-think-0. Record run order and environmental differences; do not treat five smoke observations as statistically powered evidence. Stop or defer if quota insufficient. Further streamed tool, structured output, failure recovery, actual model inventory and authorized context/budget characterization remain open.
