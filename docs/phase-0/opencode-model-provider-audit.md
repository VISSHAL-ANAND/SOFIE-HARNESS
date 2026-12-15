# P0.1 — Model/provider architecture and SOFIE qualification protocol

Date: 2026-12-15. Status: static inspection complete for the selected paths; runtime validation pending. Upstream v2.5.1, commit `d98c6c183c72d0f9aa66108721b2a27c04936df2`. Continues [execution lifecycle audit](opencode-execution-lifecycle.md). No production code or live inference was performed.

## 1. Verified source-level findings

| Area | Source | Finding and implication |
|---|---|---|
| Compatible API | [openai-compatible.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/ai/src/providers/openai-compatible.ts#L10-L39) | Native compatible provider requires a base URL and uses the OpenAI-compatible chat protocol for language inference. Other modalities are separate APIs. This is a candidate only: SOFIE's actual wire protocol is unknown. |
| Catalog | [model.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/model.ts#L250-L387) | Provider/model settings and headers are merged; enabled models populate available catalog; default can follow recent sessions or an available text model. Direct get and available are distinct APIs. |
| Selection | [runner/model.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/model.ts#L90-L135) | Explicit session selection must be available; otherwise agent preference, last-used model, then resolver fallback. Experimental model resolution hook can change model only within selected provider. |
| Runtime assembly | [model-resolver.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/model-resolver.ts#L514-L590) | Resolves credentials or named identity token, variant, settings and headers, constructs runtime model and returns capabilities, limits, cache/compaction settings and transport. Explicitly named identity failures do not fall back to other credentials. |
| Fallback | [model-resolver.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/model-resolver.ts#L613-L628) | Uses default model with package, else first available packaged text model; explicit resolver path reads catalog by ID. Therefore do not assume picker filtering alone is a security guarantee. |
| Request layer | [model-request.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/model-request.ts#L438-L647) | Per-kind preparation; hooks for model.request (base URL/headers), HTTP, WebSocket and context/compaction/generate/title. HTTP fallback is a transport change, not necessarily a model change. |
| Title inference | [context.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/context.ts#L129-L164) | May use title agent's configured model, smaller model within primary provider, lower reasoning variant or primary model. |
| Compaction inference | [compaction.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/compaction.ts#L285-L310) | Non-native summary can use compaction agent's model; failed resolution falls back to primary model. |
| Auxiliary generation | [generate.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/generate.ts#L57-L152) | Generation supports model resolution and structured response tool; must be included in inference accounting. |
| Model-specific tools | [tool/model-policy.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/tool/model-policy.ts#L1-L38) | Existing selection hides edit/write for GPT-family patch heuristic, otherwise hides patch; full code mode hides certain search tools. SOFIE-specific tool preference is a measurable question, not established by model names. |
| Context defaults | [compaction.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/compaction.ts#L125-L155) | Constants include 16,000 minimum reserve, 15% reserve share and 200,000 assumed unknown window for summary sizing. Unknown window does not trigger automatic compaction (see selectModel/compact). Exact effective thresholds require calculation trace and tests; small-window mismatch is a hypothesis, not a confirmed bug. |

## 2. Proposed integration contract (unapproved)

CLI/workflow → OpenCode session → selected SOFIE model reference → provider adapter → institution-controlled inference gateway → approved deployment.

Keep model capabilities, identities and deployment configuration outside prompts. The approved catalog must bind model ID to exact weights revision, quantization, serving engine/version, tokenizer/chat template, effective context/output limits, protocol and endpoint identity. Do not treat a marketing alias or reported nominal context as evidence of actual capability. Do not assume the institute uses OpenAI-compatible APIs, vLLM or llama.cpp until confirmed.

Runtime restriction: approved models only, across primary, title, compaction, generate, subagents and other inference routes. Verify endpoint and model allowlists after all configuration and request hooks, with network isolation independent of plugin/config state. On unavailability, return explicit failure or use a separately approved SOFIE deployment according to declared policy; benchmark runs must never silently switch models. Do not expose secrets to logs or repository.

## 3. SOFIE qualification experiment matrix

Status of every experiment: NOT RUN. Use a mock server first, then authorized endpoints. Save sanitized request/response fixtures, seed if supported, task IDs, runtime revision, model identity, serving config, token usage source, wall-time breakdown and failure categories. Compare runs at same settings; distinguish transport error, invalid model output, harness error and evaluator failure.

| ID | Probe | Evidence / pass criterion |
|---|---|---|
| Q01 | Endpoint/auth/protocol | Authorized endpoint responds using documented protocol; invalid credential rejected where auth required; no secret committed. |
| Q02 | Streaming | Complete streamed answer, finish reason, cancellation, connection failure behavior; test fragmented tool argument deltas. |
| Q03 | Tool calling | Fixed tools with required typed/nested args; record exact valid-call rate, correct tool/argument rate, unknown tool rate, and no-tool false positives. |
| Q04 | Tool feedback/recovery | Malformed JSON, schema errors, unknown tool, deterministic tool failure and corrected retry; measure recovery within bounded steps; no duplicate mutation. |
| Q05 | Structured outputs | JSON schema / response tool support where advertised; evaluate validity separately from semantic correctness. |
| Q06 | Context | Sweep input lengths within authorized capacity; record actual prompt tokens, retained planted facts, output headroom, truncation/overflow behavior and compaction calls. |
| Q07 | Editing | Matched tasks using edit/write vs patch if supported; independent tests and diff assessment; no assumption one is universally better. |
| Q08 | Performance | Time to first token, output token throughput, request wall time, tool time, total tokens and failures; repeat at controlled load, document missing server metrics. |
| Q09 | Model exclusivity | Using mock endpoints and controlled network policy, check all identified inference routes and failure paths; no inference to unapproved endpoint or model. |
| Q10 | Baseline coding | Unmodified pinned OpenCode, identical SOFIE deployment and independent task tests; record all attempts and failure reasons. |

Use fixed smoke fixtures first (at least five repeated runs per supported scenario as a proposed diagnostic starting point, not a statistical power claim), then larger paired benchmark runs with held-out tasks. Freeze metrics, task IDs, budget and stopping rules before comparing changes. Do not discard failed runs; report confidence intervals or uncertainty where sample size permits. No numeric improvement threshold is set until baseline is known.

## 4. Prioritized hypotheses

H1: Model-specific tool schema and editing choices improve tool-call validity and task completion without relaxing permissions.
H2: Calibrated context budgets and compaction preserve spec facts and reduce avoidable overflow, especially on smaller-context deployments.
H3: Evidence-based SOFIE routing reduces total token/time cost without reducing independent correctness.
H4: Independent requirement/test traceability reduces false completion versus agent session success alone.

Reject hypotheses if matched holdout evidence does not support them. Prefer simple upstream-compatible extensions over complexity.

## 5. Required next inputs and work

Institution-approved model inventory: exact IDs, model revisions/quantizations, endpoint protocol and authentication method, context/output limits, tool-call/streaming support, rate/concurrency quotas and authorized access method. Provide configuration without secret values in Git. Credentials via local environment or approved secret store only.

Next: inspect the public plugin/SDK provider contracts and relevant upstream tests, execute mock compatibility probes and qualify live SOFIE models when access is available. Reconstruct configuration precedence and verify tool registry/model request behavior. P0.1 remains open; P0.4 cannot produce live measurements yet.

## 6. Verification boundary

Source findings were checked against pinned source excerpts, including full compatible adapter and model tool policy, resolver assembly/fallback, title and compaction selection, and request hooks. The tables deliberately distinguish observed implementation, proposed design, and unrun experiments. No claims of benchmark gains, protocol compatibility, enforced isolation, or successful tests are made.
