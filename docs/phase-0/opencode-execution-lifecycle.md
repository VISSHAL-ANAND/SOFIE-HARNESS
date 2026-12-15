# P0.1 — Primary execution lifecycle and extension boundaries

Date: 2026-12-15. Status: static source trace, runtime validation pending.
Upstream v2.5.1, commit `d98c6c183c72d0f9aa66108721b2a27c04936df2`. This document expands [initial audit](opencode-audit.md). Findings apply to this revision only.

## 1. Primary prompt path

The following is a reconstructed source-level path, not a recorded runtime call trace. It describes the noninteractive CLI path; interactive TUI parity is not yet traced.

| Stage | Pinned source | Observation |
|---|---|---|
| CLI | [run/noninteractive.ts:66–218](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/cli/src/run/noninteractive.ts#L66-L218) | runNonInteractivePrompt creates a message ID, tracks session ownership and invokes client.session.prompt. |
| HTTP handler | [handlers/session.ts:328](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/server/src/handlers/session.ts#L328) | Session prompt handler delegates to session service. |
| Session service | [core/session.ts:518](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session.ts#L518) | prompt delegates to sessions.operations.prompt. |
| Admission | [session/session.ts:169–206](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/session.ts#L169-L206) | Requires open session, reconciles previous admission, prepares and admits prompt, wakes execution unless resume=false, calls onAccepted. |
| Coordinator | [session/execution.ts:123–175](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/execution.ts#L123-L175) | SessionRunner.drain executes under instance context; moved/reloaded results can redrain; coordinator emits durable start and settlement lifecycle. |
| Runner | [runner/llm.ts:98–248](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/llm.ts#L98-L248) | Activates plugins, settles stale compactions/tool calls, advances inbox boundaries, loads context and invokes runStep. |
| Context | [session/context.ts:166–275](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/context.ts#L166-L275) | Resolves agent; narrows tool discovery via agent/session permissions; assembles instructions (MCP, skills, discovery, cwd, secrets guidance and others); loads stored history for resolved model. |
| Model selection | [runner/model.ts:90–135](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/model.ts#L90-L135) | Explicit session model, agent preference, last model, resolver fallback; explicit unavailable selection errors. Experimental model resolve hook may select a different model only within selected provider. |
| Step preparation | [runner/llm.ts:275–360](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/llm.ts#L275-L360) | Estimates prompt, compacts when needed, precomputes compaction, builds transcript, applies agent step limit, prepares request and passes callbacks into step attempt. |
| Request hooks | [session/model-request.ts:429–647](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/model-request.ts#L429-L647) | Preparation supports model.request (including base URL changes), HTTP request/response hooks, experimental WebSocket hooks, retry hook, tools.execute callback and title preparation. |
| Streaming/tool dispatch | [runner/step.ts:145–185](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/step.ts#L145-L185) | llm.stream publishes events; local tool execution begins after tool-call publication; tool fibers run concurrently; provider-executed calls are not locally dispatched; truncates tool results and records failures. |
| Tool validation | [tool/runtime.ts:49–100](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/tool/runtime.ts#L49-L100) | Defines schema, decodes input before tool.execute and settles/validates structured results. Exact dispatch-to-runtime connection still to trace. |
| Retry/continue | [runner/step.ts:240–424](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/step.ts#L240-L424), [runner/llm.ts:402–474](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/runner/llm.ts#L402-L474) | Handles media limits, overflow, signatures, retry, output-length continuation and ordinary step completion. No claim that arbitrary tool side effects are exactly-once. |
| Persistence | [session/projector.ts:45–129](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/projector.ts#L45-L129), [execution.ts:232–236](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session/execution.ts#L232-L236) | Session projector writes parts/updates via database and publishes usage updates; execution emits succeeded/interrupted/failed. Runtime success is not spec correctness. |

## 2. Reuse strategy and risk register

| Area | Already observed | SOFIE-specific work or experiment |
|---|---|---|
| Context | Ordered shared-prefix instructions, permission-filtered tools, automatic/precomputed compaction | Measure model-specific context budgets, instruction retention, cache hit rates and spec evidence preservation. Do not add a duplicate compression loop. |
| Model routing | Session/agent/last/default hierarchy; same-provider model hook | Enforce approved SOFIE model/endpoint allowlists at gateway and network boundary; test missing models and all fallback branches. A model hook alone cannot enforce exclusivity. |
| Tool execution | Schema validation, concurrent fibers, error feedback, truncation | Validate side-effectful tool ordering, cancellation, partial mutations, permission denial, bounded repair and idempotency. |
| Sessions | Admission, durable lifecycle events, stale-call settlement, SQLite-backed projection | Test process death and replay, especially crash between tool effect and receipt; cloud session persistence and tenant isolation remain separate requirements. |
| Verification | Runtime step completion | Independent spec-task state machine and evidence store; don't conflate agent completion with verified acceptance. |

## 3. Extension boundary candidates

[Hook registry](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/plugin/hooks.ts#L15-L67) defines AISDK, session, permission, push, shell and tool domains. Its typed failure channels explicitly allow tool execute.before to reject calls. Other hook failure contracts are typed as never; do not assume they provide hard workflow vetoes. Public plugin exposure, registration and fault behavior need executable verification.

A model-request hook can alter base URL, and HTTP hooks can rewrite requests. This is useful for integration but creates a trust boundary. Untrusted plugins, MCP servers, arbitrary shell commands and auxiliary model calls must not bypass policy. Enforce runtime egress and credentials independently of user-editable config; distinguish HTTP transport fallback from fallback to another model/provider.

Proposed experiments, not architectural commitments:
- E01: embedded SDK + plugin registers a spec workflow, persists requirement/task IDs, controls completion independently and handles restart.
- E02: provider/model allowlist with mock endpoints, denied explicit selection, fallback, hook rewrite, title/compaction/subagent requests and shell/MCP egress.
- E03: malformed tool inputs, truncated output, schema errors, concurrent writes, cancellation and process kill; record outcomes, check duplicate side effects.
- E04: context pressure with planted requirements and evidence IDs; compare retention/correctness and tokens across the same SOFIE model.
- E05: inspect policy/permission/config precedence and prove forbidden path access is denied by runtime isolation; test symlinks, subprocesses, tool output and secret leakage.

## 4. What remains before P0.1 closes

- Trace interactive CLI/TUI and the exact provider transport, tool registry/dispatch chain, config precedence and plugin API.
- Audit compaction algorithms, model/provider configuration, snapshots/rewind, file-access exclusions, skill/agent discovery and remote-session isolation.
- Inspect upstream tests and run pinned source/build smoke test and mock provider integration.
- Confirm college-approved SOFIE endpoint protocols/model IDs and access before live inference.
- Evaluate plugin-only vs embedded SDK vs minimal fork with prototypes. Avoid production changes during Phase 0.

No source build, runtime traces, tests, model performance results or security assurances were produced here. Source-level observations are not proof of deployment suitability.
