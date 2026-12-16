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
