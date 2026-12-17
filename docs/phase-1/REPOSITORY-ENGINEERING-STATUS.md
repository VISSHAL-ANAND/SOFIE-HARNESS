# Real repository engineering V1 — development ledger

2026-12-16 | Branch repository-engineering-v1 | Base ce98e6d.
Specification: [repository-engineering-v1](../spec/repository-engineering-v1.md).
W6 accepted implementation and evidence preserved on verified-execution-v1 (464780d). Main is not changed by this work.

## RE-01 — implemented and CI accepted within V1 scope

New shared repository snapshot boundary: sofie_git_snapshot.py. Existing CLI: repo inspect/export. Reads an exact full committed SHA-1 or SHA-256 Git object ID from the explicitly selected local non-bare repository root, including linked worktrees. Uses one bounded native Git cat-file batch process, verifies commit/tree/blob hashes, reconstructs the canonical tree from captured entries, preserves exact file bytes and regular executable modes, and never checks out files, updates the Git index or reads uncommitted source bytes. Replacement objects, inherited Git environment and remote protocol access disabled. No history or Git metadata in private exported source. Export requires matching manifest digest and an existing private output parent; approval is for local export only, not model disclosure. Source contents do not appear in inspect output.

Bounds: 10,000 files, 10,000 directories, 2 MiB/file, 64 MiB aggregate, bounded tree bytes and deadline. These are enforced implementation limits, not a measured maximum supported workload. Reject unsupported paths/links/gitlinks, tracked secret-pattern paths, empty trees, non-ASCII paths, special modes and oversized trees rather than silently omit entries. Filename screening is conservative and incomplete; it can reject legitimate repository names and does not detect arbitrary embedded secrets. Operator review still required before inference. Operator-owned local Git repository and OS are trusted; no adversarial repository isolation claimed. The immutable commit is intentionally distinct from dirty or untracked source; no working-tree capture or host application.

## Self-review

- Initially blob identity alone at export was insufficient to ensure the same canonical tree. Added tree reconstruction, mode and inventory verification, duplicate/conflicting path rejection.
- Native Git object access avoids checkout filters and export-ignore behavior. Environment isolation and full commit identity avoid accidental ref substitution.
- Initial CI run 49763347458 failed one test because the test attempted to overwrite a read-only loose Git object. Fixed fixture permissions, not integrity policy. Subsequent full CI passed.
- Added tests for SHA-256 Git repositories, linked worktrees, actual CLI without initialization, secret paths, corrupted objects, bounds, symlinks/submodules, replaced objects, dirty/untracked source, private export and inventory/mode tampering.
- Use one CI workflow for both engineering branches. No additional orchestration loop, model credentials, Codex or external runtime needed.

## Actual acceptance evidence

CI commit 7aa95fabe83ba55ca8613fd5a44288022d46e9b8, [run 49763812341](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49763812341), completed SUCCESS. 111 offline tests, zero errors/failures/skips (95 retained plus 16 new). Actual committed SOFIE repository captured: 81 tracked files, 1,032,914 source bytes, exact root tree 2d87f5ba529074c1435f121c9d5270075be02cdb, manifest SHA-256 b4c462c28f358e13cc1d62777b7161b513c59b18c5bf321e85d5290c07677cc1. Independent git ls-tree count and rev-parse tree matched. No inference. Actual full-repository export is not yet part of native runtime acceptance; local export exercised in tests.

## Next work

RE-02/03: qualify a clean general runtime and project environment, reuse pinned OpenCode native tool adapter, maintain resource and request accounting. Shell remains disabled in the existing product until disk/process/network and collector controls are qualified. RE-04: stopped-worker export and independent change-scope validation. RE-05/06: independent repository evaluator and artifact-backed promotion in the existing ledger. RE-07/08: real repository live acceptance then matched stock comparison. All remain pending. No new Docker or live capability claim. No operator commands needed for the RE-01 CI gate.

## M01 — consolidated hardening sprint accepted (2026-12-16)

Delivery followed the master execution plan and sequential gate order. No Codex or SOFIE inference used.

| Item | Accepted implementation revision | CI evidence | Offline tests |
|---|---|---|---:|
| M01.1 | d445ac098fc47ca0d62434ca1baecc694318dbf2 | [49767470186](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49767470186) | 117 |
| M01.2 | 6687e66fe48401f4397c612399dafeed0ad5e702 | [49768292238](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49768292238) | 127 |
| M01.3 | e72c78ef4a5a2cb835ea1e45920d11d4c8c3bdf4 | [49768825404](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49768825404) | 135 |
| M01.4 | a4f3ad54610b92d832bb76cf547e5cf667cd3394 | [49769348087](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49769348087) | 139 |

All four listed CI runs passed; the final suite has zero failures, errors and skips. Historical W6 and RE-01 evidence remains scoped and unchanged.

- M01.1: exact commit object proof and strict canonical v2 manifest restoration. Recapture older v1 manifests; commit metadata remains private outside the agent source directory.
- M01.2: content-addressed immutable manifest identity, private cooperating-process local store, bounded no-follow reads, hash/mode/inventory verification, fsync and atomic publication, abandoned-stage cleanup and verified reuse. Corrupted published artifacts are not overwritten. Store retains artifacts; future ledger-aware retention/GC is required. Fault injection is not a physical power-loss test or malicious same-UID isolation.
- M01.3: managed path exclusions, conservative credential pattern screening, opaque and unresolved LFS rejection, complete redacted source review and separate exact operation/model/policy-bound short-lived in-memory approval contract. It is not comprehensive secret detection and not an active repository inference path. Actual trusted admission integration remains M02.
- M01.4: HEAD resolves once to immutable commit; optional one-step interactive publication avoids duplicate Git capture. Exact-hash artifact reuse verifies bytes without Git reread. Deadline and over-limit rejection tested.

### Measured resource envelope

CI run 49769348087, job 153323832368; Linux, Python 3.14.4, Git 2.56.1. Fresh Python process for each measured capture/publish/reload case. Wall times are measured per operation, not including repository generation; RSS is peak process memory, child peak separately. Single CI environment; synthetic compressible test is not a representative comparative benchmark.

| Input | Files | Source bytes | Capture s | Publish s | Reload s | Python peak RSS KiB | Child peak RSS KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Actual SOFIE repository at a4f3ad5 | 90 | 1202986 | 0.014 | 0.080 | 0.009 | 26312 | 23112 |
| Exact synthetic ceiling | 10000 | 67108864 | 0.724 | 6.007 | 0.418 | 247896 | 100760 |

Largest synthetic file 2097152 bytes. Exact ceiling PASS; 10001st empty committed file REJECTED_FILE_COUNT. Actual tree c3b809d69bf06aecba12c40bbadf2057f91e1500; actual manifest 2f55484ca4a432a55287570e0e3170ba8ad4b31b37439805b79704d27e61d4f0. Synthetic tree 140164cb319389c6734ce245cc7afd8e2782331c; synthetic manifest 0f15e1ee766c48b200063c2ac1436dfbf1dfef38eeb383477d841b9743d0fb0b. No inference. Keep memory headroom above observed peak; not evidence of all possible repository structures or workloads.

### Local reproduction (optional, not an operator gate)

From the development branch:
```bash
python3 sofie_acceptance.py --offline
python3 sofie_snapshot_measure.py --commit "$(git rev-parse HEAD)"
```
Use `python3 sofie.py --project /path/to/repo repo inspect` for exact HEAD inventory. To review and publish in one invocation, add `--publish-to /path/to/private-store` (existing private directory, exact EXPORT digest confirmation). To reuse a verified artifact without Git recapture, use `repo export --artifact DIGEST --store PRIVATE_STORE --approve DIGEST --output-parent PRIVATE_STORE`. Use `repo disclosure --artifact DIGEST --store PRIVATE_STORE` for local review only. Local publication never grants model disclosure.

M01 scope accepted; next M02.1 general isolated runtime/environment qualification. Native shell remains disabled until its isolation/storage/process/cleanup gates are verified. No change to formal G0–G7 or 70 full release verdicts. Master tracker determines delivery order.

## M02 — scoped repository engineering acceptance (2026-12-17)

All M02.1–M02.6 work items accepted within their stated scope; [master tracker](../spec/MASTER-TRACKER.json) retains individual receipts and failed attempts. Consolidated offline integration at a025ba04134d9b965d7045776395db76df6bb556: 170 tests, zero failures/errors/skips, actual public repository, positive and negative evaluation, no model requests. Shell supervisor actual Docker controls at f443accc758420852a055d2f8a9dc94eeb748397 passed structured completion and host deadline stopping before another model request. The live runner uses an explicitly approved pinned command; unrestricted shell and general live workflow remain disabled.

Final live acceptance at 1e9fa2c3604c6264d8ff4be30ef86ac37c327e34, [CI 49995586488](https://github.com/VISSHAL-ANAND/SOFIE-HARNESS/actions/runs/49995586488): operator-reported actual SOFIE Code run against pinned pypa/sampleproject. Source disclosure authorized, native read/edit/shell, candidate collected after worker stop, independent functional evaluator PASS; unchanged negative control FAIL as expected; protected bytes preserved, worker/workspace/evaluator cleanup confirmed for this successful run, no host apply. Four of six requests, all accepted, 9,862 input + 444 output = 10,306 provider-reported tokens, upstream request time sum 8.071 s, relay elapsed 17.293 s. [Sanitized evidence](../evidence/m02-live-code-acceptance.json). Original receipt and review artifact remain local; GitHub contains the reviewed summary rather than a byte-identical original receipt. Previous Think attempts (DNS/transport, then no native tool call) retained as UNKNOWN, token totals and failed-attempt cleanup not established. No comparative or underlying model identity claim.

M02 accepted scope; M03.1 READY, not started. No formal G0–G7 or 70 release verdict changed. No new live requests authorized by this closure.
