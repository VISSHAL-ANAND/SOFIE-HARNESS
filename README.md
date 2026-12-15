# SOFIE Harness

**Mission:** Build a standardized engineering framework that extracts the maximum reliable software engineering capability from SOFIE models, with Kiro-level functionality and measurable performance improvements over the original OpenCode harness.

An institution-hosted, CLI-first software engineering framework for college-wide adoption. OpenCode is the intended reusable foundation; the extension boundary (plugins, SDK, or minimal fork) remains an evidence-based Phase 0 decision. Kiro is a functional reference, not a source-code dependency.

## Mandatory product capabilities

1. Specs: intent → requirements → requirements analysis → design → tasks.
2. Correctness: executable properties, generated inputs, reproducible counterexamples, requirement-to-test traceability, and independent acceptance evidence.
3. Agents: configurable roles and tools, steering, reusable skills, and SOFIE-only model selection.
4. Cloud sessions: institution-hosted isolated execution, persistence, reconnect and resume across supported clients.
5. Automation: hooks, installable capability packages (powers), and MCP.
6. Control: enforced permissions, sensitive-path exclusions, checkpoints, diff review, and rewind.
7. Institutional governance: identity, centrally managed policies, quotas, auditability, and usage monitoring.

The CLI and shared harness are the core product; a bespoke IDE or mobile UI is not a first-stage priority. Cross-client session compatibility remains required.

## Non-negotiable constraints

- Runtime inference is exclusively from approved SOFIE endpoints; fail closed without external model fallback.
- Reuse OpenCode infrastructure where viable and retain upstream license notices.
- No fabricated results, no task completion without evidence, no claim of benchmark improvement before measurement.
- Execution boundaries and secret protection must be enforced outside model prompts.
- Store versioned research, decisions, specifications, code, and sanitized reproducibility evidence here. Never commit API keys, private datasets, raw sensitive logs, or college credentials.

## Current phase

Phase 0 — Research and architecture validation (started 2026-12-15). No production implementation yet.

Research sequence: charter → pinned OpenCode audit → Kiro capability gap analysis → literature review → SOFIE model qualification → controlled baseline → architecture decision and master specification.

See the [master project plan and specification (draft)](docs/spec/README.md), [Phase 0 research plan](docs/phase-0/README.md) and [initial OpenCode audit](docs/phase-0/opencode-audit.md). The draft has 70 requirements, 70 acceptance cases and 49 delivery tasks; approval remains gated on research.

## References

- [OpenCode](https://github.com/anomalyco/opencode)
- [Kiro documentation](https://kiro.dev/docs/)
