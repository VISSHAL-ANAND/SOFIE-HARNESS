# P0.1 — OpenCode architecture audit (initial)

Date: 2026-12-15. Status: preliminary static inspection; not a completed audit or runtime test.

## Pinned candidate

- Upstream: https://github.com/anomalyco/opencode
- Release: [v2.5.1](https://github.com/anomalyco/opencode/releases/tag/v2.5.1), published 2026-12-09.
- Exact commit: `d98c6c183c72d0f9aa66108721b2a27c04936df2`.
- [Source tree](https://github.com/anomalyco/opencode/tree/d98c6c183c72d0f9aa66108721b2a27c04936df2).
- [MIT license](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/LICENSE) inspected; retain copyright and permission notices in redistributed substantial portions. Review transitive dependency licenses separately.
- The release is a candidate baseline, not an irreversible dependency decision. Do not track moving dev for benchmarks.

## Observed repository structure

At the pinned revision, package directories include core, ai, server, sdk, plugin, client, cli, cli-rs, tui, protocol, schema, desktop, app, and others. This is a modular monorepo. Do not assume older v1 file paths or APIs match the current release.

| Area | Source observed | Preliminary finding |
|---|---|---|
| Embedded runtime | [SDK opencode.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/sdk/src/opencode.ts) | create exposes a client-shaped SDK with sessions/events, plugin registration and explicit close; per-instance configuration hooks exist. Candidate for a SOFIE host without full fork. |
| Session lifecycle | [core session.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/session.ts) | Imports runner, store, execution, event, inbox, model transport, snapshot and plugin hooks. Need to follow actual call graph. |
| Tool loop | [AI loop.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/ai/src/loop.ts) | Handles malformed JSON tool input as error feedback, appends tool results in call order; avoids dispatching incomplete calls on length finish. Test before adding redundant repair logic. |
| Managed policies | [managed-policy.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/managed-policy.ts) | Policy matching and tool deny/ask behavior exist. General decision defaults to allow if unmatched; SOFIE must independently prove fail-closed endpoint restrictions. |
| Permissions | [permission.ts](https://github.com/anomalyco/opencode/blob/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src/permission.ts) | Explicit unattended rule mechanism and denial errors; configured denials retain precedence according to source comment. Not proof of OS-level isolation. |
| Server | [server/src](https://github.com/anomalyco/opencode/tree/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/server/src) | API, handlers, auth, remote access, event feed, process and routes files identified; behavior not audited. |
| Other reuse candidates | [core/src](https://github.com/anomalyco/opencode/tree/d98c6c183c72d0f9aa66108721b2a27c04936df2/packages/core/src) | Agent, skill, config, model resolver, retry, MCP, snapshots, worktree, workspace and automation modules identified; behavior not audited. |

The first five implementation files were inspected in whole or in their first 100 lines; directory listing findings are not claims of behavioral verification.

## Hypothesized architecture (not approved)

CLI → SOFIE workflow/spec layer → embedded SDK or server client → OpenCode session runner → model transport and tools. SOFIE gateway and execution sandbox enforce organization policy independently of agent instructions. Actual call sequence remains to be traced.

| Candidate | Experiment required |
|---|---|
| Plugin only | Can a plugin implement persistent spec transitions, enforce verification gates, restrict every provider and intercept tool execution? |
| Embedded SDK + plugins | Can a custom host own lifecycle and persistence, enforce model selection, expose interactive and headless CLI functionality, and survive restart? |
| Minimal fork | Identify specific unmet extension contracts; show the smallest patch, tests and upstream maintenance strategy. |

Start with SDK/plugin experiments because upstream update costs may be lower, but do not select until security and functional gates pass.

## Next static inspection and experiments

1. Trace CLI entry to session prompt, runner, model transport, provider resolution, AI streaming/tool dispatch and persistence. Record exact functions and relevant upstream tests.
2. Inspect configuration precedence, plugin hook contracts, provider and model policies, network/telemetry defaults, credentials and all auxiliary model calls including summarization. Test blocked endpoints with network isolation and adversarial config.
3. Inspect context compaction, instruction discovery, skill and agent resolution, MCP, file ignore semantics, shell permission scope, checkpoints, worktrees and restart semantics. Check shell, subprocess, symlink, plugin and MCP bypass risks.
4. Build pinned upstream in an isolated environment, run upstream test subsets, then run a local mock provider smoke test and approved SOFIE-only integration. Record commands, versions, output and failures.
5. Run three extension-boundary prototypes and document a decision record. No performance claims without baseline measurements.

## Documentation references

- https://opencode.ai/docs/build/sdk/
- https://opencode.ai/docs/plugins/
- https://opencode.ai/docs/
- https://kiro.dev/docs/specs/
- https://kiro.dev/docs/specs/analyze-requirements/
- https://kiro.dev/docs/specs/correctness/

Online docs may change independently of the pinned code. Runtime and security behavior, exact SOFIE API compatibility, and performance remain unverified.
