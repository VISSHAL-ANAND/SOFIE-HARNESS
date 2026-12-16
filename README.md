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

## Development control — start here

The [Master Execution Plan](docs/spec/MASTER-EXECUTION-PLAN.md) and [Master Tracker](docs/spec/MASTER-TRACKER.json) reconcile the original 70 requirements, 49 delivery tasks and all accepted implementation evidence. They establish one fixed delivery sequence with scope-specific acceptance, explicit blockers and change control. The proposed plan awaits operator approval. The next work item is M01.1 (commit-to-artifact identity hardening). Historical usage and phase notes below are retained as development history; consult the tracker for current status. No formal production release gate is yet marked PASS.

## Current phase

Phase 1 — Core CLI and local planning preview (started 2026-12-16). Exploratory Phase 0 research is preserved; formal architecture, security and comparative benchmarking gates remain open. The first product slice is not production-ready.

Quick start (Linux, Python 3.12+, no third-party dependencies):

```bash
python3 -m unittest discover -s tests -p 'test_sofie_cli.py' -v
python3 sofie.py init
python3 sofie.py session new "Design a small Python CLI with tests"
python3 sofie.py session list
```

See [Phase 1 implementation and usage](docs/phase-1/README.md). Current commands manage private local sessions and optionally request a proposed engineering plan from SOFIE. An initial isolated OpenCode candidate builder is implemented (operator runtime verification pending); it generates explicitly scoped Python files for review, without modifying the host project or running generated code. No API key is required for offline commands. See Phase 1 usage for the mock qualification gate.

See the [master project plan and specification (draft)](docs/spec/README.md), [Phase 0 research plan](docs/phase-0/README.md) and [initial OpenCode audit](docs/phase-0/opencode-audit.md). The draft has 70 requirements, 70 acceptance cases and 49 delivery tasks; approval remains gated on research.

## References

- [OpenCode](https://github.com/anomalyco/opencode)
- [Kiro documentation](https://kiro.dev/docs/)

## Real engineering preview

`python3 sofie.py engineer SESSION_ID --profile rest-api` uses the session's approved SOFIE model, native OpenCode candidate generation, isolated HTTP verification and at most one repair. Requires a matching accepted mock receipt and explicit quota/contract approval. No host project changes or external model fallback. See [Phase 1](docs/phase-1/README.md) for scope, limitations and usage. Live operator acceptance is pending.

## Existing-source editing preview

`python3 sofie.py --project /path/to/project edit "Describe the required change" --file src/app.py`

Explicitly approve selected existing source bytes before SOFIE inference. Produces a reviewable diff and hash-bound evidence; does not apply edits or execute generated code. See [Phase 1](docs/phase-1/README.md) for supported files, limits and remaining verification work.

## SOFIE 0.2.0-dev — specification workflow

The application service now shares admission and native runtime policy across editing and specification tasks. Generate a structured proposal with an approved SOFIE alias, validate traceability, approve an exact revision, and execute a dependency-free approved task for review. Use `sofie.py spec --help` for commands. Conservative duplicate-read context projection is opt-in via `--compact-context` on edit/spec run; default is verbatim. See [Phase 1 delivery ledger](docs/phase-1/README.md) for evidence, limits and the consolidated acceptance command. Review-ready is not verified; generic independent tests and dependency scheduling remain open.
