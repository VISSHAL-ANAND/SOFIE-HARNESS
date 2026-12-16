"""EC-06b candidate benchmark manifest and paired schedule.

No generation, evaluation, credentials, Docker builds or reference-patch reads.
A candidate manifest is NOT an authorization to run live inference.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

import swebench_verified as verified

SEED = "sofie-ec06b-v1-20261216"
FIELDS = ("instance_id", "repo", "base_commit", "image")
TUNING, HOLDOUT, REPO_CAP = 4, 8, 2
ARMS = ("A-stock-opencode-unqualified", "B-ec01-intervention-unqualified")
REPEATS = 2
MAX_REQUESTS, OUTPUT_LIMIT, WORKER_SECONDS = 12, 2048, 900
KNOWN_EXCLUSIONS = {verified.SMOKE: "previously used public exploratory issue"}
ID = re.compile(r"[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-[0-9]+\Z")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def ordering(*parts):
    return digest([SEED, *parts])


def clean_catalog(rows, expected_count):
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError("metadata projection must have exact fields")
        if not all(isinstance(row[k], str) for k in FIELDS):
            raise ValueError("invalid metadata field type")
        ident, repo, commit, image = (row[k] for k in FIELDS)
        if (not ID.fullmatch(ident) or not REPO.fullmatch(repo)
                or ident.rsplit("-", 1)[0] != repo.replace("/", "__")
                or not COMMIT.fullmatch(commit) or not image.strip()
                or any(ch.isspace() for ch in image) or len(image) > 512
                or ident in seen):
            raise ValueError("invalid or duplicate instance metadata")
        seen.add(ident)
        result.append(dict(row))
    if len(result) != expected_count:
        raise ValueError("unexpected pinned catalog size")
    return sorted(result, key=lambda r: r["instance_id"])


def select_tasks(catalog, exclusions):
    ids = {r["instance_id"] for r in catalog}
    if not set(exclusions) <= ids:
        raise ValueError("exclusion not present in catalog")
    if not all(isinstance(reason, str) and reason.strip() for reason in exclusions.values()):
        raise ValueError("missing exclusion reason")
    eligible = [r for r in catalog if r["instance_id"] not in exclusions]
    eligible.sort(key=lambda r: (ordering("task", r["instance_id"]), r["instance_id"]))
    picked, used, counts = [], set(), Counter()
    for split, count in (("tuning", TUNING), ("holdout", HOLDOUT)):
        split_repos = set()
        for row in eligible:
            if sum(r["split"] == split for r in picked) == count:
                break
            if row["instance_id"] in used or counts[row["repo"]] >= REPO_CAP:
                continue
            # Prefer diversity: first pass chooses one issue per repo in each split.
            if row["repo"] in split_repos:
                continue
            picked.append({**row, "split": split})
            used.add(row["instance_id"])
            counts[row["repo"]] += 1
            split_repos.add(row["repo"])
        if sum(r["split"] == split for r in picked) != count:
            # Do not silently relax diversity or swap the seed.
            raise ValueError("insufficient distinct repositories for declared split")
    return picked


def schedule(tasks):
    rows = []
    for split in ("tuning", "holdout"):
        blocks = [(row, model, rep) for row in tasks if row["split"] == split
                  for model in verified.MODELS for rep in range(1, REPEATS + 1)]
        blocks.sort(key=lambda b: ordering("block", split, b[0]["instance_id"], b[1], b[2]))
        for row, model, rep in blocks:
            reverse = int(ordering("arm", row["instance_id"], model), 16) % 2
            if (reverse + rep - 1) % 2:
                order = ARMS[::-1]
            else:
                order = ARMS
            for arm in order:
                job = {"split": split, "instance_id": row["instance_id"], "model_alias": model,
                       "repetition": rep, "arm": arm, "max_requests": MAX_REQUESTS,
                       "requested_output_limit": OUTPUT_LIMIT, "worker_seconds": WORKER_SECONDS}
                rows.append({"job_id": digest(job)[:24], "sequence": len(rows) + 1, **job})
    return rows


def candidate(rows, exclusions, fingerprint, expected_count=500):
    catalog = clean_catalog(rows, expected_count)
    tasks = select_tasks(catalog, exclusions)
    jobs = schedule(tasks)
    if len(jobs) != 96 or len({j["job_id"] for j in jobs}) != len(jobs):
        raise RuntimeError("schedule cardinality mismatch")
    body = {"schema": 1, "status": "CANDIDATE_NOT_APPROVED",
            "live_execution_authorized": False,
            "dataset": verified.DATASET, "dataset_revision": verified.REVISION,
            "dataset_split": "test", "catalog_rows": len(catalog),
            "dataset_library_fingerprint": fingerprint,
            "metadata_catalog_sha256": digest(catalog),
            "metadata_hash_scope": list(FIELDS),
            "selection_seed": SEED, "repo_cap_across_splits": REPO_CAP,
            "distinct_repositories_within_each_split": True,
            "excluded_instances": dict(sorted(exclusions.items())),
            "evaluator_version": verified.VERSION, "opencode_revision": verified.OPENCODE,
            "tasks": tasks, "schedule": jobs,
            "run_count": len(jobs), "max_upstream_attempts": len(jobs) * MAX_REQUESTS,
            "pending_gates": ["operator_prior_exposure_review", "model_deployment_inventory_and_quota",
                "immutable_image_digests", "qualified_stock_baseline_and_intervention_source_hashes",
                "multi_repository_isolation_and_evaluator_controls", "capacity_and_operator_approval"]}
    return {**body, "candidate_sha256": digest(body)}


def write_once(path, value):
    """Do not overwrite a predeclared candidate. Identical reruns are allowed."""
    raw = canonical(value) + b"\n"
    if path.is_symlink():
        raise ValueError("unsafe candidate path")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("candidate already exists and differs; preserve it and review new design")
        return "EXISTING_IDENTICAL"
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".candidate-", delete=False) as f:
        temp = Path(f.name)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.chmod(temp, 0o600)
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return "CREATED"


class Tests(unittest.TestCase):
    def rows(self):
        return [{"instance_id": f"org__repo{r}-{n}", "repo": f"org/repo{r}",
                 "base_commit": "a" * 40, "image": f"fixture/repo{r}:{n}"}
                for r in range(12) for n in range(3)]

    def make(self, rows=None, exclusions=None):
        return candidate(self.rows() if rows is None else rows,
                         {} if exclusions is None else exclusions, "fixture", 36)

    def test_deterministic_order_independent(self):
        self.assertEqual(self.make(), self.make(list(reversed(self.rows()))))

    def test_disjoint_splits_and_exclusion(self):
        skipped = self.rows()[0]["instance_id"]
        result = self.make(exclusions={skipped: "prior exposure"})
        tasks = result["tasks"]
        self.assertEqual(Counter(r["split"] for r in tasks), {"tuning": 4, "holdout": 8})
        self.assertEqual(len({r["instance_id"] for r in tasks}), 12)
        self.assertNotIn(skipped, {r["instance_id"] for r in tasks})
        self.assertLessEqual(max(Counter(r["repo"] for r in tasks).values()), 2)
        for split, count in (("tuning", 4), ("holdout", 8)):
            self.assertEqual(len({r["repo"] for r in tasks if r["split"] == split}), count)

    def test_schedule_balance(self):
        result = self.make()
        jobs = result["schedule"]
        self.assertEqual(len(jobs), 96)
        self.assertEqual(Counter(j["split"] for j in jobs), {"tuning": 32, "holdout": 64})
        self.assertEqual(Counter(j["arm"] for j in jobs), dict.fromkeys(ARMS, 48))
        self.assertEqual(Counter(j["model_alias"] for j in jobs), dict.fromkeys(verified.MODELS, 48))
        self.assertEqual(len({j["job_id"] for j in jobs}), 96)
        self.assertEqual(result["max_upstream_attempts"], 1152)
        for task in result["tasks"]:
            for model in verified.MODELS:
                subset = [j for j in jobs if j["instance_id"] == task["instance_id"] and j["model_alias"] == model]
                a = [j["arm"] for j in subset if j["repetition"] == 1]
                b = [j["arm"] for j in subset if j["repetition"] == 2]
                self.assertEqual(a, b[::-1])
        self.assertEqual([j["split"] for j in jobs], ["tuning"] * 32 + ["holdout"] * 64)

    def test_missing_metadata_and_duplicates(self):
        for rows in ([{**self.rows()[0], "patch": "forbidden"}, *self.rows()[1:]],
                     [self.rows()[0], *self.rows()[:-1]], self.rows()[:-1]):
            with self.assertRaises(ValueError):
                self.make(rows)

    def test_no_silent_relaxation(self):
        with self.assertRaises(ValueError):
            self.make(exclusions={r["instance_id"]: "excluded" for r in self.rows() if r["repo"] != "org/repo0"})
        with self.assertRaises(ValueError):
            self.make(exclusions={"not-in-catalog": "unknown"})

    def test_hash_and_no_authorization(self):
        result = self.make()
        h = result.pop("candidate_sha256")
        self.assertEqual(h, digest(result))
        self.assertFalse(result["live_execution_authorized"])
        self.assertEqual(result["status"], "CANDIDATE_NOT_APPROVED")

    def test_write_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            self.assertEqual(write_once(path, {"a": 1}), "CREATED")
            self.assertEqual(write_once(path, {"a": 1}), "EXISTING_IDENTICAL")
            with self.assertRaises(ValueError):
                write_once(path, {"a": 2})
            self.assertEqual(json.loads(path.read_text()), {"a": 1})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--allow-download", action="store_true", help="allow pinned public dataset download if not cached")
    parser.add_argument("--exclude", action="append", default=[], help="additional previously inspected instance ID")
    args = parser.parse_args()
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful():
        return 1
    if args.self_test:
        return 0
    if os.geteuid() == 0:
        raise RuntimeError("normal operator required")
    os.umask(0o077)
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("private state required")
    verified.require_package()
    if not args.allow_download:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_DATASETS_OFFLINE"] = "1"
    from datasets import load_dataset
    ds = load_dataset(verified.DATASET, revision=verified.REVISION, split="test")
    # Only the metadata projection is iterated. No issue text or solution/test
    # fields enter the planner output. The dataset cache itself is evaluation-side.
    metadata = ds.select_columns(list(FIELDS))
    exclusions = {**KNOWN_EXCLUSIONS, **{ident: "operator-declared prior exposure" for ident in args.exclude
                                        if ident not in KNOWN_EXCLUSIONS}}
    plan = candidate([dict(row) for row in metadata], exclusions, getattr(ds, "_fingerprint", None))
    target = state / "comparative-candidate-v1.json"
    outcome = write_once(target, plan)
    print(json.dumps({"kind": "comparative_benchmark_candidate", "status": "PASS",
                      "manifest_status": plan["status"], "live_execution_authorized": False,
                      "write_status": outcome, "candidate_sha256": plan["candidate_sha256"],
                      "metadata_catalog_sha256": plan["metadata_catalog_sha256"],
                      "tasks": plan["tasks"], "run_count": plan["run_count"],
                      "max_upstream_attempts": plan["max_upstream_attempts"],
                      "actual_upstream_attempts": 0, "pending_gates": plan["pending_gates"]}, indent=2))
    print("Private candidate:", target)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, ImportError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
