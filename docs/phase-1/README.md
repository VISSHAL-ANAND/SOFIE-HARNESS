# Phase 1 — Core CLI, runtime and policy foundation

Started 2026-12-16 by operator direction. Status: EARLY DEVELOPMENT, not production-ready.

## Transition decision

The exploratory Phase 0 evidence is sufficient to justify a local prototype, not to close the formal G0 release/architecture gates. The operator approved starting product development and deferring the extended benchmark infrastructure. Preserve every research receipt, frozen experiment, candidate schedule, and unresolved requirement. The 96-run benchmark remains unapproved. Do not claim live superiority.

Pylint EC-06b.6b stopped before image build at run pylint-worker-preflight-2d16b828c53045b3ac3e801cc80844b4: three offline tests passed, canonical fetch succeeded, collector entry guard rejected the tree, no model calls, no worker created. Source SHA-256 217b14871c76f81993437a45ec210635fe9eafc9c2e5e8d476cbdf4ed1020ad9. Exact unsupported entry type not established. Defer to Phase 6 rather than weakening the collector.

## Architecture decision for this slice

Keep upstream OpenCode pinned at d98c6c183c72d0f9aa66108721b2a27c04936df2 (v2.5.1), reuse SDK/runtime as the preferred provisional integration path; no fork. The product CLI owns local project/session state. The text-only planning gateway is a deliberately narrow interim F1.3 slice; it talks directly to the previously smoke-tested institute endpoint, not through OpenCode. It cannot access files or tools. Do not describe it as coding execution, the complete runtime adapter, or spec-driven engineering. Actual SDK integration, license inventory and final extension-boundary decision remain open.

## Milestone F1-preview.1

- `sofie.py`: standard-library Linux CLI; private project state in .sofie/state.sqlite3 (0700/0600); project init, status, approved model aliases, doctor, session creation/list/show/recovery, text-only proposed engineering plan.
- Session states PENDING -> PLANNING -> PLAN_READY or FAILED/INTERRUPTED. Explicit recovery from abandoned PLANNING; per-session flock serializes recovery and planning. No automatic retries after an unknown request outcome. No completion/verified state.
- Fixed HTTPS SOFIE endpoint, two previously tested aliases, one request per planning attempt, response size/output bounds, 60-second socket timeout (not a hard total deadline), no proxy/redirect/fallback, masked interactive key, no saved credentials. User task sent to institute gateway only when explicitly invoking plan. Plan and task retained in private local SQLite; do not include secrets. Local state is not encrypted; do not manually commit it. The nested .gitignore is defense against accidental staging, not a security boundary.
- Model availability, identity/quantization/context limit and campus quotas not fully confirmed. Direct gateway's actual compatibility remains to be tested. No network request in offline tests.
- No filesystem execution, shell tools, automatic repo upload, cloud sessions, login, or independent verification in this slice. No production sandbox or cross-tenant security claim.

## How to use

From the repository root, using Python 3.12+ on Linux:

```bash
python3 -m unittest discover -s tests -p 'test_sofie_cli.py' -v
python3 sofie.py doctor
python3 sofie.py init
python3 sofie.py status
python3 sofie.py models
python3 sofie.py session new "Design a small Python CLI with tests" --model sofie-code-0
python3 sofie.py session list
```

Copy a returned session ID to inspect or optionally request a plan:

```bash
python3 sofie.py session show SESSION_ID
python3 sofie.py plan SESSION_ID
```

Enter an authorized SOFIE API key locally only for plan. Use `--project /path/to/project` before the subcommand to target a different directory. If a process was forcibly terminated, `session recover SESSION_ID` marks an abandoned planning operation interrupted once its lock is released; then a separate explicit plan command may retry. Never send the API key to chat or paste it into a command. A generated plan is a proposal, not executed code or correctness evidence.

Exit codes: 0 successful command, 2 invalid input or blocked operation, 130 interrupt. JSON output for successful commands; argparse handles argument errors.

## Delivery ledger

| Milestone | Status |
|---|---|
| F1.1 Runtime adapter and provenance | Prior prototypes available; product adapter and license inventory pending |
| F1.2 CLI and local project contract | Initial implementation, offline operator test pending |
| F1.3 SOFIE catalog and gateway | Initial text-only implementation, live qualification pending |
| F1.4 Durable session lifecycle | Local planning state implemented, execution resume pending |
| F1.5 Isolation and permissions | Pending; coding execution intentionally disabled |
| F1.6 Actual OpenCode-powered coding smoke | Pending |

Eleven offline test methods authored. GitHub exact readback is source verification only; runtime acceptance is pending. Next implement isolated native OpenCode runtime adapter with host credential relay, explicit task/workspace approval, read/write/shell controls and independent patch evidence. Then integrate Phase 0 execution control and context experiments. Keep the full 70-requirement specification and acceptance ledger authoritative; no acceptance status upgraded solely by this prototype.
