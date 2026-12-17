# SOFIE Harness

**Mission:** A college-standardized, CLI-first software engineering framework that extracts the maximum reliable capability from institution-hosted SOFIE models, provides Kiro-level functionality, and demonstrates measurable improvement over stock OpenCode.

## Start here

- [Agent operating contract](AGENTS.md) and [engineering reference](CLAUDE.md) — concise repository-specific instructions.

- [Master execution plan](docs/spec/MASTER-EXECUTION-PLAN.md) — fixed delivery sequence, scope, acceptance gates and resource policy.
- [Master tracker](docs/spec/MASTER-TRACKER.json) — authoritative work-item status, evidence, dependencies, blockers and next action.
- [Requirements and architecture](docs/spec/README.md) — 70 mandatory requirements and their original acceptance contracts.
- [Repository engineering ledger](docs/phase-1/REPOSITORY-ENGINEERING-STATUS.md) — current repository foundation evidence.
- [Bounded execution acceptance](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/blob/verified-execution-v1/docs/phase-1/VERIFIED-EXECUTION-STATUS.md) — frozen W1–W6 evidence.

The development baseline is a local preview, not a production release. The master tracker, not historical phase instructions, determines the next work item. M01 and M02 are accepted within their defined scopes. Consult the master tracker for the next item; unrestricted shell and general live repository execution remain disabled.

## Product scope

Specs and requirements analysis; independent correctness and property testing; custom agents, steering and skills; cloud sessions across supported clients; hooks, powers and MCP; permissions, exclusions and checkpoints; institutional identity, policies, quotas and audit. OpenCode is the pinned reusable runtime; the SOFIE-specific contribution is the verified engineering and adaptive intelligence layer.

## Developer quick start

Linux, Python 3.12+, Git. From the repository root:

```bash
python3 sofie_acceptance.py --offline
python3 sofie.py --help
```

For project commands, use the CLI help and an explicitly selected project directory. The offline acceptance command does not use model credentials or inference. Docker and live acceptance require matching runtime readiness and separate authorization. See the [Phase 1 historical evidence and usage ledger](docs/phase-1/README.md) for version-specific reproduction instructions; do not treat old instructions as the current development workflow.

## Repository layout

| Path | Purpose |
|---|---|
| `sofie*.py` | Local CLI, engine, repository boundaries, verifier, durable workflow and acceptance |
| `runtime/` | Pinned OpenCode adapter, guarded relay and isolated verification worker |
| `tests/` | Active product regression tests |
| `docs/spec/` | Authoritative plan/tracker and normative specifications |
| `docs/phase-0/`, `docs/phase-1/` | Historical acceptance evidence and research decisions |
| `research/phase-0/` | Reproducible research experiments and shared modules still imported by the product |
| `.github/workflows/` | Automated acceptance |

## Non-negotiable constraints

- Runtime inference uses only approved SOFIE endpoints; no external model fallback.
- Reuse qualified OpenCode infrastructure and preserve upstream licensing.
- Model claims cannot authorize actions or mark work verified.
- Preserve independent tests, current and historical evidence, and accepted revisions.
- Never commit credentials, raw sensitive logs, private project state or generated environments.
- No production-readiness or comparative improvement claim without independent acceptance.

See [OpenCode](https://github.com/anomalyco/opencode) and [Kiro documentation](https://kiro.dev/docs/) for product references.
