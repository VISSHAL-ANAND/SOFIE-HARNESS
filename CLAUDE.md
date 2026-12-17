# CLAUDE.md — SOFIE-HARNESS engineering reference

Version 2.0 | 2026-12-17 | Orientation, not a competing specification.

Read [AGENTS.md](AGENTS.md) for the operating contract, then the [master tracker](docs/spec/MASTER-TRACKER.json) for current status. The [master execution plan](docs/spec/MASTER-EXECUTION-PLAN.md) controls delivery order. [Requirements](docs/spec/requirements.md), [design](docs/spec/design.md), [tasks](docs/spec/tasks.md) and [verification](docs/spec/verification.md) remain normative. Prefer those sources over dated summaries; recheck current code and evidence before acting.

## Mission and architecture

Build a college-standardized CLI-first engineering framework over OpenCode with Kiro-level capability and measured reliability/efficiency improvements. Not a new model, custom IDE or independent OpenCode rewrite. All seven capability groups remain mandatory: specs (SPEC), correctness (COR), agents/steering/skills (AGT), cloud sessions (CLD), hooks/powers/MCP (EXT), permissions/exclusions/checkpoints (SEC), institutional rollout (GOV). CORE, RES and NFR requirements govern the platform, research and quality. See requirements §§2–10 and corresponding AC rows.

One application CLI/API, authoritative workflow ledger, native OpenCode execution boundary with versioned capability profiles, model gateway/controller, private artifact interface and independent verifier contract. Reuse native functionality where qualified. Models cannot authorize actions or set VERIFIED. See design §§1–8 for architecture, state machines, interfaces, storage, research and failure behavior.

## Code map (inspect only relevant files)

| Area | Entry points |
|---|---|
| CLI and shared engine | sofie.py, sofie_engine.py |
| Spec and durable workflow | sofie_spec.py, sofie_workflow.py |
| Repository capture and disclosure | sofie_git_snapshot.py, sofie_artifacts.py, sofie_disclosure.py |
| Candidate collection and review | sofie_candidate.py, sofie_candidate_controls.py |
| Repository integration and scheduler | sofie_repository.py, sofie_repository_workflow_controls.py |
| Native runtime and tool policy | sofie_runtime.py, sofie_runtime_qualify.py, sofie_runtime_stress.py, runtime/repository_agent.ts, runtime/repository_policy.py |
| Relay and shell supervisor | runtime/product_relay.py, runtime/shell_guard.py |
| Independent verification | sofie_verifier.py, runtime/verifier_worker.py |
| Acceptance | sofie_acceptance.py, sofie_repository_acceptance.py, sofie_shell_controls.py, sofie_repository_live.py |
| Stock CLI and experimental comparison | research/phase-0/stock_cli_tool_probe.py, research/phase-0/matched_cli_budget_probe.py, research/phase-0/COMPARATIVE-BENCHMARK.md |

Use `python3 sofie.py --help` for the current CLI. Use `python3 sofie_acceptance.py --offline` for credential-free consolidated product regression. Do not remove research modules merely because their directory is historical: some are imported by the product. Historical ledgers are evidence, not execution instructions.

## Runtime and model boundaries

- OpenCode v2.5.1, exact commit `d98c6c183c72d0f9aa66108721b2a27c04936df2`; Bun 1.4.4 in qualified runtime. Upstream MIT; retain notices. Source-linked extension boundary and licensing ADRs remain governed by M00/design §9.
- Fixed institution endpoint: `https://llm.karunya.edu/v1/chat/completions`. Use authorized network, TLS verification, memory-only model-specific credential, no external fallback. Do not infer campus access or quota from a prior successful call.
- Observed aliases: `sofie-code-0` (M02 bounded native coding PASS) and `sofie-think-0` (preliminary API smoke; M02 did not invoke native tools on its accepted response). This is not a complete catalog or model ranking. Serving revisions, quantization, context limits, additional aliases and quotas remain unverified until M00.2. Never promote supplied estimates into runtime configuration.
- M02 evidence is in [repository ledger](docs/phase-1/REPOSITORY-ENGINEERING-STATUS.md) and [live acceptance summary](docs/evidence/m02-live-code-acceptance.json). Qualified committed-source capture, stopped-worker collection, scoped change validation and independent evaluation do not imply arbitrary live shell, general scheduler inference, adversarial same-UID security or production readiness.
- Missing token counters are UNKNOWN, not zero. Separate request, relay, worker and evaluator timing. Preserve failed attempts.

## Research and future work

Read design §9 and the tracker for open ADRs (extension boundary, model catalog, state storage, isolation, cloud workers, identity/secret policy, licensing/upgrade, quantitative targets). Do not silently decide them. M03 must freeze a matched stock OpenCode comparison before live quota approval; the earlier Phase 0 fixture comparison is not a live stock baseline. See the research ledger for limitations.

Route skill-library candidates (including mattpocock/skills: ask-sofie, grilling, to-spec/to-tickets, implement, TDD, review, research, domain modeling, handoff and related skills) to M07.1/AGT-03; recheck license/attribution before adoption. Route slash-command UX to M06.1 and skills integration to M07.1. Route permissioned web/MCP capability to M07.4; retrieved content stays untrusted. These are backlog candidates, not authorized implementations. Cloud and governance remain M08–M09. Use existing requirement IDs rather than inventing parallel plans.
