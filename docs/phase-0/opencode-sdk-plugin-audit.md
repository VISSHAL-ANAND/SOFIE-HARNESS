# P0.1 — SDK and plugin extension audit; first mock fixture

Date: 2026-12-15. Upstream v2.5.1, commit `d98c6c183c72d0f9aa66108721b2a27c04936df2`. Static audit and standalone fixture test; OpenCode execution is BLOCKED in this environment.

## Verified source observations

| Contract | Pinned source | Observation and limit |
|---|---|---|
| Public Promise SDK | [opencode.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/src/opencode.ts) | create, sessions/events, plugin registration, close, instance key/configure. Promise CreateOptions omits workspaceProviders; do not assume all internal host options are public. |
| Embedded host | [internal/host.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/src/internal/host.ts#L62-L113) | Builds embedded routes, registers plugins, starts automation scheduler, defaults database to :memory: unless overridden. Explicit persistence and restart tests required. |
| Plugin surface | [promise/plugin.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/promise/plugin.ts#L28-L71) | Setup exposes domains including agent, command, event, model, provider, session, skill, storage, permission, tool, MCP and worktree. |
| Provider transforms | [effect/provider.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/effect/provider.ts) | Add, update/remove providers and model definitions via transform. Runtime allowlist and network enforcement are separate. |
| Session hooks | [effect/session.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/effect/session.ts) | Prompt, context, compaction, generate, title, request hooks; retry decision; experimental model.resolve, WebSocket and idle. Idle is not called on interruption/failure or control-only work; do not use as sole task completion signal. |
| Tool hooks | [effect/tool.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/effect/tool.ts) | execute.before may reject using typed Tool.Error; execute.after observes completed/error outcome. Hook enforcement and public adapter behavior require runtime tests. |
| Plugin storage | [promise/storage.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/promise/storage.ts) | JSON get/set/remove/scan, not a demonstrated transactional workflow database. |
| Hook registration | [promise/registration.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/plugin/src/promise/registration.ts) | Registration dispose, optional provider scoping for model hooks. Experimental contracts may change. |

## Existing upstream test evidence (read, NOT executed)

- [SDK embedded.test.ts:71–124](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/test/embedded.test.ts#L71-L124): configured provider with explicit/default selection; TestAI replacement, not real HTTP.
- [SDK embedded.test.ts:125–193](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/test/embedded.test.ts#L125-L193): seeded delayed plugin activation and provider transformation. The loaded helper (lines 44–67) waits on readiness via events; SDK serving does not imply plugin readiness.
- [SDK promise.test.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/test/promise.test.ts): session create/read/list, event log, cancellation and close.
- [SDK instances-lifecycle.test.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/test/instances-lifecycle.test.ts): failing configuration lookup and lifecycle fixture.
- [SDK package.json](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/package.json): Bun test wrapper; [root package.json](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/package.json#L8) pins bun@1.4.4.

## Extension decision (provisional)

Evaluate embedded SDK + trusted plugins + SOFIE-owned workflow state first. No final fork decision. Plugin-only may be enough for UX, but mandatory transitions, identity, inference policy and verification must remain independently enforced. Use stable public contracts where possible; isolate experimental hooks behind adapters. A fork is justified only by a demonstrated contract gap.

| Probe | Required result |
|---|---|
| E01 SDK host | Create/list/read session, subscribe events, close cleanly; persistent database and restart retains task mapping. |
| E02 provider | Actual HTTP to local mock via compatible adapter, explicit/default selection, no auxiliary traffic to other endpoints; wait for plugin readiness. |
| E03 tools | Registered probe_echo receives decoded fragmented args, executes exactly once in normal successful case; records tool result and final text. |
| E04 workflow | Persist spec states independently; agent success alone cannot approve requirements; failed verification remains incomplete. |
| E05 enforcement | Deny forbidden actions regardless of user config; mock and isolation tests before any institutional deployment. |
| E06 extension gaps | Record unsupported API requirements; compare plugin, embedded host and minimal patch. |

All E01–E06 remain NOT RUN against OpenCode.

## Executed experiment M01 — standalone mock provider

File: [research/phase-0/mock_provider.py](../../research/phase-0/mock_provider.py).
Python 3.13.5, loopback, standard library only. Command from repository root:

```bash
python3 research/phase-0/mock_provider.py --self-test
```

Actual result: 7 tests passed in 0.533 seconds (test_catalog, test_feedback, test_fragmented_tool, test_invalid_messages, test_stream, test_text, test_unknown_model).
SHA-256 of locally tested file: `f6ba1eaa1b3eb83a3b0bae38236380ce2ef25309b6d20b47ca0e7b242bf49603`.
Git blob: `37f96812ff532ab6170ba83a3ef46cd1c686ef0c` (matched GitHub readback).
Fixture commit: `0b97b058acf5959288c0bb32e9471fe2cc0beb8d`.

Fixture returns deterministic text and tool-call responses, fragments tool arguments across SSE events, and rejects invalid inputs/unknown model IDs. It is not an LLM, full protocol implementation, authentication test or production service. SSE events are buffered before sending; no actual network fragmentation/timing/cancellation test. Tool feedback fixture accepts a terminal tool message without validating the full transcript, so this is not proof of tool execution or correct feedback correlation. No token usage or performance claims.

## Blocker and reproduction on authorized Linux workstation

In the execution environment: Node v22.16.0, Python 3.13.5, Git 2.47.3; Bun and opencode executable not found on PATH; `git ls-remote https://github.com/anomalyco/opencode.git refs/tags/v2.5.1` failed with DNS resolution error. GitHub connector can read source and commit documentation but cannot run upstream builds. Do not mark OpenCode tests as passed.

On a disposable, credential-free workstation or isolated container with approved GitHub/package registry access, install upstream-pinned Bun 1.4.4 through approved means, then:

```bash
git clone --branch v2.5.1 --single-branch https://github.com/anomalyco/opencode.git
cd opencode
git checkout --detach d98c6c183c72d0f9aa66108721b2a27c04936df2
test "$(git rev-parse HEAD)" = "d98c6c183c72d0f9aa66108721b2a27c04936df2" || exit 1
bun --version
bun install --frozen-lockfile
cd packages/sdk
bun run test test/promise.test.ts test/embedded.test.ts test/transport.test.ts test/instances-lifecycle.test.ts
```

These are proposed commands based on inspected manifests/wrapper, NOT executed here. Verify Bun version, dependency setup and test exit code; retain sanitized output, environment and revision. Dependency install requires network; isolate test execution and block external inference. Upstream TestAI tests do not establish real provider compatibility. Next implement a separate SDK probe using public contracts and run it against M01 on loopback, with explicit database, ready-state and evidence assertions. Do not use live SOFIE credentials until authorized inventory is known.

## Status

P0.1 open. Source audit plus standalone fixture self-tests completed; upstream tests, SDK integration and extension decision pending. No production code introduced. P0.4 live qualification remains blocked on authorized model details and access.
