# P0.4a — SOFIE live API qualification (initial smoke)

Status: **local parser/unit tests PASS; live calls NOT RUN as of 2026-12-16.**
The previously supplied non-secret configuration identifies https://llm.karunya.edu/v1 and model IDs sofie-code-0, sofie-think-0. These are candidates for authorized testing, not evidence of current endpoint availability or verified deployment identity. The remaining model variants, weights, quantization, tokenizer, official context and quota limits need confirmation from the institution.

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

Local Python self-tests: 4/4 PASS (tool schema/argument checks, fragmented visible content stream parsing and missing DONE, usage accounting, redirect rejection). The committed Git blob a1280b56ad4a259947740285279a4563b5bc591d exactly matches the locally tested script (SHA-256 954991ddaf59b7558ae31322878a5083354eacd17e90eb2f483b89a2721e3a09). Commit b6af9810edef95097c7aa1e2118ee2f238c30d71. No actual endpoint contacted or live credentials obtained by the assistant. Live qualification results remain UNKNOWN.

After successful pilots, approve repeated trials and further Q01–Q09 coverage, then run controlled P0.5 baseline using pinned OpenCode. Do not claim P0.4 complete until model identity/capability inventory and the approved qualification criteria are resolved.
