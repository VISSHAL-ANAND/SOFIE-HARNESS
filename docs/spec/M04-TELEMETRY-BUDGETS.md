# M04.1 — unified telemetry and resource admission

Base revision 679978f3cee27c68dac355491031d3b8f25a4e3e; 2026-12-17. Local/offline implementation only. Normative mappings CORE-08, CORE-10, NFR-04 and F2.1. Full release verdicts stay UNKNOWN.

## Existing architecture and gaps

The workflow SQLite ledger already owns run/task/attempt/epoch, atomic request reservation, checkpoint and evidence. ProductController owns relay reservations and settlement. Worker/shell/verification adapters own actual isolation/time ceilings. Preserve these authorities; no second database or agent loop. Current summaries expose per-attempt request usage, but no unified run usage completeness, stable request/verification correlation or comparable failure classification. Repository promotion currently drops execution_control in its durable receipt. Do not convert request count or serialized bytes into token count. Provider tokenizer/capacity/billing constraints are unqualified.

## Sequential implementation and exit

1. Canonical redacted operation evidence: correlate run, task, attempt, request ordinal and independent verification. Persist new report inside existing attempt receipt transaction, preserve checkpoints, failures and historical compatibility. Capture actual native counts only when observed; relay tool names are proposals, not evidence of execution. Distinguish provider counters, known partial totals, complete totals, unknowns, local time scopes, request budget and actual/estimated metrics. Sanitize by explicit field/type allowlist, fixed error taxonomy, digest and ID shape validation. No raw prompt/output, arguments, keys or arbitrary error strings in the new export. Never make telemetry authoritative for promotion or refunds.
2. Enforce bounded resource profiles on existing admission/control path: request count (already durable), shared time/step/tool admission and operation budgets, separate auxiliary/child attribution. No child dispatch or routing yet; fail closed on unqualified hard provider token constraints, never silently approximate. Preserve native shell and live repository restrictions. Bind configured budgets to durable approval and fail safely on restart; no new live execution unless approved later.
3. Integrate regressions: positive/negative and incomplete/zero usage; malformed receipts and canaries; concurrent request/reservation controls; failed/unknown and interrupted attempts, verifier cleanup/timeout, cumulative verification, rewind without erasing charged historical work. Check hard limit boundaries and provenance. Test mocked controls in CI first, actual local integration only where behavior cannot be proved in CI. No model quota for deterministic tests.

First commit implements item 1, not the full M04.1 gate. Subsequent item 2 must be qualified before scoped acceptance and M04.2. No weakening existing tests or claiming release compliance. Existing frozen M03 comparison remains reproducible at its original revision; new runtime identity may invalidate old workflow readiness rather than silently reuse it.

## Durable test evidence

Every new consolidated CI run emits sanitized per-test IDs, PASS/FAIL/ERROR/SKIP/NOT_RUN or expected/unexpected outcomes, duration, source commit/tree, command, platform, timestamps and report SHA-256. The exact JSON is reconstructed from numbered CI log records, hash-checked, and committed under docs/evidence/test-runs/ by the engineering agent. CI remains read-only; never grant a workflow permission to write arbitrary logs to the repository. Local runs may use --test-report with a fresh private path. Historical aggregate records remain labeled as such. This does not imply every individual Docker control was rerun.

The optional controller resource profile is currently offline-only. It counts model request admissions and validated response tool slots before releasing a response, not native completion. Deadline checks at admission and response release and remaining-time transport timeout are not a hard end-to-end kill guarantee; supervisor/ledger integration remains required. Hard provider token budgets fail closed until provider-side enforcement is qualified.
