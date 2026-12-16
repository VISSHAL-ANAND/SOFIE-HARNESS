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

## F1-preview.1 operator acceptance — PASS

Operator revision e616324, 2026-12-16: all 11 offline tests passed (0.030 s), project initialized with state schema 1; a real local session for a Python REST API task was created and retrieved via session list. No inference requested. Session identifiers and absolute workstation paths are not needed in shared research documentation. This establishes local CLI/state behavior, not live planning or coding success.

## F1-preview.2 — native OpenCode candidate builder

Implemented product adapter runtime/product_agent.ts and host sofie_runtime.py, wired through `sofie build ID --file NAME --mock|--live`. Version 0.1.1-dev, schema unchanged. Existing local sessions survive update. Reuses the retained immutable OpenCode runtime image sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785 and bounded file-only Phase 0 relay validators; no image pull/rebuild or benchmark evaluator required. This is an interim local development runtime, not the distributable production image. Image inherited from research includes unrelated SymPy source; no host source or dataset rows are mounted. Dedicated scratch workspace and exact filename policy restrict intended tool access.

- One to five explicitly approved simple Python filenames, initially empty, native read/edit/write only; no shell, web, subagents, or execution of generated code.
- Fresh Docker worker, nonroot, network none, all capabilities dropped, no-new-privileges, private IPC, bounded memory/CPU/PIDs, no Docker socket, read-only mounts limited to private local relay and adapter. SDK context hook removes other tools; host relay independently validates exact output filenames and model alias. No host project contents copied or mounted. The model receives the explicitly supplied task text in live mode.
- Up to eight admitted requests, 1024 requested output tokens per call; request/response/file bounds inherited from qualified protocol; 180-second Docker attach deadline and cleanup. Native mock uses four scripted responses (read/write/read/final) with no upstream requests. Reported usage may be missing. Research relay is buffered and not a production scheduler.
- Candidate files exported from stopped worker as bounded single-file regular-file tar records, checked and written only under private .sofie/builds/<build-id>/candidate; receipt hashes and private worker log retained. No auto-apply. Generated code is untrusted and correctness UNKNOWN; mock marker is not a real solution.
- Live mode gated on successful mock for matching local session, ordered filenames, runtime image and source hashes, plus explicit operator quota confirmation and hidden credential entry. No claim of full security review, cryptographic attestation or robust process resumption; mock receipt is local evidence, not a security authority against a malicious local user. No live execution performed by assistant.
- Six new offline test methods (17 total expected). Source exact readback only; operator runtime pending. Next verify mock, then authorized live candidate generation, independently review/test outputs, then support existing-project snapshots and controlled shell execution. No automatic execution or overwriting project files until additional isolation and acceptance gates are implemented.

```bash
git pull origin main
python3 -m unittest discover -s tests -p 'test_sofie*.py' -v
python3 sofie.py build SESSION_ID --file app.py --file test_app.py --mock
```

If mock passes, the same command with --live instead of --mock can request a real candidate, with an authorized key and quota. Do not run unreviewed generated files. The session's planning state remains independent; build receipts persist separately under the local state directory. Full runtime installation, task application, checkpoint/rewind, durable native session resume, and independent correctness verification remain pending.

### F1-preview.2 first native build — execution PASS, export BLOCKED

Operator revision f739c44, 2026-12-16. All 17 offline tests PASS (0.018 s). Mock provider admitted/accepted four requests, zero rejections, actual upstream attempts zero. Native SDK exit 0, three tool calls, zero tool failures, three unrelated fetches blocked. Build 5864a06027e74d5daf07205932ca2a78 failed at candidate export; Docker container removed. The old docker cp exporter discarded stderr and reported only a generic failure; exact copy failure cause is unknown. No mock qualification or live permission granted by this run. Runtime source SHA-256 9ff88393176d22d9e31796653da9e4cf4be101e8456106866dcf47f0c3eb06d1; adapter 55bc0000abcde6de6e3a207eb828a0832c613a5db763f6dae6bc8701e321db15. Frozen Phase 0 relay log label "upstream" also appears for mock responses; actual_upstream_attempts=0 is the applicable metric.

Correction d73338855519ea1b72ae879aefa4a2f5159834d5 replaces stopped-container docker cp with a bounded worker artifact envelope. Trusted Python wrapper waits for SDK process exit, opens the scratch directory and expected regular single-link files with no-follow flags, requires exact file inventory, bounded UTF-8 bytes, hashes and base64-encodes output into private worker.log. Host waits for stopped container, validates a single envelope with exact approved filenames, content sizes, UTF-8, no NUL, and matching SHA-256 before writing reviewable candidates. No additional mount, permission, network access, or runtime dependency. The host integrity check is not independent grading or cryptographic attestation against a compromised worker. Private worker.log now contains reversible candidate content; do not publish it. Historical tar helper remains covered by its old unit tests but is not used in the new export path. Three additional test methods (20 expected). Source exact GitHub readback only; operator runtime retest pending. Existing mock qualification remains required for live mode and binds changed source hashes.
