# Verified execution V1 — implementation and self-review ledger

Date: 2026-12-16. Development branch: `verified-execution-v1`.
Reviewed specification: [engineering-execution-v1.md](../spec/engineering-execution-v1.md).
Base main: `f73cd167af422bee08e3fcaff03db85947d6a773`.
Offline CI-tested source: `8b85d7e9916cfed829561bdc7f5a80eb41c6a1dc`.
Do not merge into main until the consolidated deterministic integration gate is satisfied and reviewed.

## W1 — transactional execution foundation

Implemented `sofie_workflow.py` and schema-1-to-2 migration in `sofie.py`. Existing sessions remain in the same SQLite database; workflow admission binds the approved spec, approval records, operator manifest, source hashes, model policy and environment identity. Per-attempt maximum request allowance is reserved before work. Known, settled requests can return unused allowance; uncertain attempts retain their reservation. Recovery takes the existing exclusive spec session lock and never silently retries. Only the next eligible task may be reserved, with a single open workflow per spec. This is an internal contract, not yet a user-facing live scheduler.

Design refinement: bounded source snapshots are stored as canonical JSON within SQLite instead of separately published filesystem objects. This deliberately simplifies the future atomic promotion transaction for the current 64 KiB source limit. Hash validation detects corruption; local-user modification of the database is not a tamper-proof security boundary. Multi-file host writes are not authorized. No checkpoint promotion, rewind, or export command is implemented yet.

Self-review corrections:
- Reject stale approval, changed source, wrong execution environment and incomplete acceptance manifest before reservation.
- Recovery must hold the session lock; a crashed attempt does not become READY.
- Prevent a second open workflow bypassing the existing uncertain reservation.
- Treat noninteger or incomplete runtime accounting as uncertain, retaining the reserved allowance.
- Keep existing main and existing user databases untouched during branch development. Schema migration has offline tests, not a real operator migration/rollback rehearsal.

## W2 — independent verifier foundation

Implemented `sofie_verifier.py` and `runtime/verifier_worker.py`. Operator-owned, spec-bound manifest covers every task/requirement mapping. Host validates exact typed JSON equality; named commutativity/idempotence properties use deterministic versioned integer cases, with one bounded counterexample shrink round. Expected answers never appear in the worker observation payload. Worker candidate execution uses fixed entrypoints in the approved Docker image, no host mounts or external network, process/resource/time/output bounds, fresh source/process per function invocation. Host independently checks exact case identities/cardinality and computes PASS/FAIL/UNKNOWN.

Self-review corrections:
- An untrusted worker's claimed PASS, missing/duplicate observations or protocol ambiguity cannot pass.
- Booleans and floats are not silently coerced to integers.
- Duplicate JSON keys and nonfinite values are rejected.
- Missing cleanup confirmation, including optional shrinking, makes the overall verdict UNKNOWN.
- Do not label bounded shrinking as mathematically minimal or finite testing as universal correctness. This is functional black-box evaluation, not adversarial attestation. Human review of acceptance adequacy remains essential.
- V1 implements a bounded integer generator only; arbitrary generators, general commands, dependency-backed projects and additional language adapters remain future work.

## Actual verification evidence

GitHub Actions run [49747204081](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49747204081), job 153249608814, completed SUCCESS on the exact CI-tested source above. Python compilation PASS. Consolidated unittest discovery ran 77 tests in 0.435 s, OK: 56 previous tests plus 10 workflow and 11 verifier tests. Workflow tests exercise migration/rollback, concurrent reservation, one repair/refund, uncertainty, restart lock, stale inputs, and checkpoint integrity. Verifier tests exercise manifest validation, typed oracle decisions, fake PASS, incomplete observations, seeded relations and shrink cleanup, protocol limits, mocked isolation inspection, and compilation of fixed worker source.

No live SOFIE calls. No real Docker verifier execution. No native read/write-scope integration or cumulative multi-task live result is claimed. Offline tests with injected observations do not establish Docker runtime behavior.

## Next gate (not yet passed)

W3: extend the existing native OpenCode adapter with distinct read and write scope, enforce it at SDK/relay/export, and verify with the actual retained runtime image. W4: shared scheduler with cumulative independent acceptance, atomic promotion, recovery, private rewind/export. W5: one consolidated deterministic integration command, including the existing REST negative control and the new Python verifier/native scope fixture. W6: one operator-authorized live SOFIE chain only after deterministic acceptance. Do not ask the operator to run every intermediate unit-test revision or spend API quota during offline development. No release, benchmark superiority, Kiro parity or security-hardening claim.
