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

## W3/W4/W5 — scoped native execution, atomic promotion and operator acceptance

Development source commit `bd9f74a0a22a5988f063011243d6e0b94d91d7a6`; CI run [49758660003](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49758660003), job 153287770693, completed SUCCESS: 92 tests in 1.027 s. No real model calls. W3/W4 implementation is offline tested, not yet native/live accepted.

- Native SDK permission rules allow reads across the explicitly approved snapshot, and edit/write only within current task scope. The host relay independently validates fragmented/nonstream native tool calls, then denies writes to read-only files. Duplicate JSON keys are rejected. The stopped worker and host exporter independently compare read-only source bytes. Mock readiness distinguishes the write subset and reads a nonwritable fixture marker before writing its allowed target. Existing file/tool/size restrictions remain. Request cap and attempt ID are bound to the live receipt.
- Shared engine now runs the next eligible task, reserves the exact remaining allowance, starts the existing OpenCode adapter, and invokes the independent verifier. Promotion requires an exact native candidate receipt, scope preservation, current spec/source/environment and all cumulative check IDs passing. Head, evidence, charge and task transition commit in one SQLite transaction. Failed candidates never replace the last verified checkpoint. Repair uses only failed check IDs, regenerates from verified head, and is capped at one attempt per task/head/epoch. UNKNOWN stops. No host source mutation.
- Private checkpoint history, review diff, ancestor rewind, resume, freshness-aware status, recover and inactive abandon commands are wired into the existing CLI. Rewind opens a new execution epoch without restoring budget or erasing evidence. Schema 3 migrates from legacy schema 1 and interim schema 2; migrations are tested with pending reservations. Active/uncertain workflows cannot be abandoned. Recovery marks uncertain intent, but manual reconciliation of uncertain side effects and native SDK session continuation remain unsupported.
- Self-review corrected a relay shutdown race by sealing admission under the controller lock before final accounting; uncertain create/cleanup now fails closed. Existing isolation inspection strengthened. Stale source/revision/environment cannot present historical verified tasks as current PASS. Context policy stays verbatim by default; no automatic routing or fallback. Actual upstream attempt accounting is conservative admitted request count, not independent provider billing verification.
- Offline lifecycle tests use real SQLite, real host comparison oracle, static synthetic observations and injected builder receipts; no candidate code executed on host. They demonstrate a two-task chain with predecessor regression and bounded repair, budget stop, read-only tampering rejection, unknown stop, promotion rollback on injected fault, source drift and rewind. These do not prove Docker or live model behavior.
- New `sofie_acceptance.py` runs the offline suite, then the actual local qualified-image scoped native mock, two-module generic verifier positive/negative controls, and existing REST negative control. No key, real inference or image rebuild. Full evidence is preserved in a private scratch project; stdout contains compact statuses and receipt paths. CI invokes the same entry point with `--offline`; actual Docker checks require the operator's existing immutable image and remain pending.
- V1 CLI commands: `spec execute ID --manifest FILE --budget 16`, `spec workflow RUN_ID`, `spec resume RUN_ID`, `spec checkpoints RUN_ID`, `spec review RUN_ID`, `spec rewind RUN_ID CHECKPOINT`, `spec recover RUN_ID`, `spec abandon RUN_ID`. Execute/resume require explicit authorization; real verifier/native readiness before key; no automatic live run on push. Do not run live W6 until deterministic acceptance passes. Operator-owned manifest is revision-bound and kept out of inference. No automatic host apply. Bounded existing Python source scope, dependency-free functions and finite properties only.
- Important limitations: actual SDK split-permission behavior and Docker worker inspection pending; negative relay scope tests are offline. Local state and container are not adversarial attestation or production tenant isolation. Generic dependencies, arbitrary commands, broader repository access, property generator extensions, host application transaction, quota reconciliation, and controlled comparison against stock OpenCode remain open. No release/Kiro parity/performance claim.

### Single operator gate (separate checkout, no main migration)

From the existing SOFIE-HARNESS checkout:

```bash
git fetch origin verified-execution-v1 && git worktree add --detach ../SOFIE-HARNESS-verified FETCH_HEAD
cd ../SOFIE-HARNESS-verified && python3 sofie_acceptance.py
```

If the named worktree already exists, inspect it rather than overwriting it. Expected: 92 offline tests, then scoped mock PASS, generic verifier positive PASS and negative FAIL (control PASS), legacy REST control PASS, overall PASS, zero actual upstream attempts. A blocked stage is not acceptance; inspect private evidence and correct before W6. Keep main at the previously working revision until the consolidated gate is reviewed.

## W5 operator acceptance — PASS (2026-12-16)

Operator checked out detached development revision 110a881 and ran the consolidated deterministic acceptance. All 92 offline tests PASS, no failures/errors/skips. Overall PASS, stage COMPLETE, zero actual upstream attempts. Native scoped mock 71ebe0adc8db4e69adecf1a99b40085f accepted four local responses (read, write, read, stop), cleanup true. Generic verifier positive PASS, negative FAIL as required, both transport OK and cleanup true; elapsed transport 1248.27 ms and 1165.82 ms respectively. Legacy REST negative control PASS. Operator private acceptance receipt: /tmp/sofie-verified-acceptance-uqdyza0i/acceptance.json. Evidence is the operator's reported output, not a remote re-execution by the assistant. W5 deterministic gate accepted for this environment. Actual denied SDK mutation behavior has not been adversarially exercised; native positive scope and offline negative guards are the measured evidence. No claim of production-grade sandboxing.

## W6 live acceptance fixture

Use the normal shared engine, approved spec, existing source snapshot, independent manifest and SQLite scheduler. Added sofie_live_acceptance.py (6ca847f) and offline gate/fixture tests (88e507c). No changes to the qualified runtime, verifier, ledger or engine. The runner requires the matching private W5 receipt (environment and acceptance-source hashes), presents the fixture and full acceptance manifest for human review, records ordered approval stages, separately confirms disclosure and quota, repeats normal exact-scope readiness before key entry, then invokes the product scheduler. It creates a new private scratch project; never touches the user's working source. No planning API call: the acceptance fixture is deliberately human-authored rather than model-authored. Default SOFIE CODE, verbatim context, maximum sixteen admitted upstream requests total, 4096 requested output tokens per response; at most one repair per task from the last verified head. No external model. The total request cap does not cap input/billed tokens.

Two tasks: correct integer-cent discount calculation in pricing.py using policy.py, then implement invoice.py using verified pricing behavior. Distinct write scopes, third file read-only throughout. Three independent example checks for each requirement; T2 must rerun all six cumulative checks. W6 PASS requires both tasks verified, six checks PASS, exactly three checkpoints, complete request accounting within approved budget, unchanged original source and read-only policy, review-diff hash. Functional checks do not prove internal implementation style. This is a controlled live existing-source fixture, not a representative benchmark or proof of general repository competence. No live execution automatically triggered by CI.

From the existing detached SOFIE-HARNESS-verified worktree:
```bash
git fetch origin verified-execution-v1 && git switch --detach FETCH_HEAD
python3 sofie_live_acceptance.py --deterministic-receipt /tmp/sofie-verified-acceptance-uqdyza0i/acceptance.json
```
If the private temporary receipt is missing, run the credential-free consolidated gate again and use its reported receipt path. Do not bypass receipt validation. Review both approval prompts, then enter the authorized key only at masked prompt. Share compact final receipt, not keys or raw model logs. W6 remains pending; main remains protected.

## W6 operator acceptance — PASS (2026-12-16)

Operator executed revision ce98e6d at 14:38–14:39 IST. Deterministic gate receipt SHA-256 19f220760b114aed520a62bca799b221ab1b8be36da92a7b2425c5d49629ab58. Two explicit approvals and masked credential entry. Both exact native scope qualifications passed (four local mock responses each, zero live requests). Live run e227f98970154a1fae03c88a350a6f75, spec 38518d4756834bdeb820fbe984c3f841, revision c1992ec7fc4fbba4911c4b1251e080a40ebbdf654e83fc70f68191812180470f, manifest cefcd527d0cccd1aafc51e50964dd36d36ea623cca6a75dd6cde474f93dd8a7c. SOFIE CODE, verbatim context, no external fallback. Overall PASS, workflow VERIFIED, correctness PASS, freshness CURRENT for approved finite manifest.

- T1: three accepted upstream responses (read/read/read, write, stop); 5,689 prompt + 389 completion = 6,078 tokens, 5,231.35 ms sum upstream request elapsed. Attempt a8b8b9f91c8148f4b8b772c52babd607.
- T2: three accepted upstream responses (read/read/read, edit, stop); 5,781 prompt + 355 completion = 6,136 tokens, 4,922.14 ms sum upstream request elapsed. Attempt fde0365aee4343a296c376d18701630d.
- Total six of sixteen admitted requests (37.5%), ten remaining, 11,470 prompt + 744 completion = 12,214 reported tokens, complete usage, no repair, no rejected responses. Sum request elapsed 10,153.49 ms, not end-to-end wall time.
- All six mandatory checks C1–C6 PASS; three checkpoints. Initial 555ff37d26a57d2bcbf4f661059c9a18bd797bf0da688cc41f609e2e03932b27; T1 d4600f2e2398e525c0ca8a39134fd577b1d010fcfa045f4bbeb945aa8d6bb358; final 4c4adf57770704c1ba22ea0dc43c3241cd7d0aaf2c35a029c35c14b7130e1e6c.
- T1 changed pricing.py only; T2 changed invoice.py only. pricing.py hash e0aa1fc4a050aa69701deec07ee2424f15bfb7ea649bb0ed903c82909a9da110 unchanged between T1 and final. policy.py hash 3954c6986d70495cc5e5969ab7d8778225c582f39841acfb359030cc97ec8ea2 unchanged throughout. Final invoice.py hash 9cb604eb009e7967f9eddcc73e741909d1f9c851498540ef349fdb7e1a1c0248. Original source unchanged. Review diff SHA-256 151ac8676c44330ebe093b4004e73e680b28ed9664985457b6eed32133d6a2d6.

Evidence is operator-reported terminal output, not independently rerun by assistant. Together with W5 and 95-test offline CI at 88e507c, this accepts the bounded verified-execution V1 milestone. It does not establish live repair/restart/rewind, adverse SDK permission testing, general repository competence, Kiro parity or comparative superiority. Model deployment revision still unknown. Preserve accepted code revision; subsequent repository work on repository-engineering-v1. No source change in this evidence update.
