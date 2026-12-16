"""EC-06b.6a: compare Pylint canonical base tree with pristine evaluator image.

Metadata-only gate; no agent launch, checkout of reference solutions, or inference.
Fetch exactly the declared public base commit. Preserve historical evidence.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import uuid

import correctness_verifier as correctness
import multi_repo_preflight as multi
import repository_pilot as pilot
import repository_source_audit as audit
import swebench_verified as verified

RUN = "multi-repo-preflight-76e7afebc8c44609a838d939c6039287"
IMAGE = "sha256:3389f0d1319ca611d04a209fc30990c131e0bae9acfeb2163938c75ad23479fe"
BASE = "3c5eca2ded3dd2b59ebaf23eb289453b5d2930f0"
URL = "https://github.com/pylint-dev/pylint.git"
REPORTS = {
    "gold": ("RESOLVED", "cf2d008ae9f965cc866329d8f5035973558644b8904a1b3ad87b226d442d2474"),
    "negative": ("UNRESOLVED", "9ce07c453e69cac43679037b0289f00ad06d0aefcb89a7114def839d39a21c53"),
}
INPUT_HASH = "7ed93b68711f54c6d6faad883302cefa90a7219c006f1bb983c1410b43edee6b"


def bind(state):
    candidate = correctness.load_json(state / "comparative-candidate-v1.json")
    task = multi.check_candidate(candidate)
    if task["base_commit"] != BASE or task["repo"] != "pylint-dev/pylint":
        raise ValueError("unexpected canonical task")
    directory = state / "runs" / RUN
    proof = correctness.load_json(directory / "receipt.json")
    if (proof.get("kind") != "multi_repository_evaluator_preflight"
            or proof.get("status") != "PASS" or proof.get("run_id") != RUN
            or proof.get("candidate_sha256") != multi.CANDIDATE_HASH
            or proof.get("task") != task or proof.get("model_requests") != 0
            or proof.get("live_execution_authorized") is not False
            or proof.get("image", {}).get("id") != IMAGE
            or proof.get("agent_input_sha256") != INPUT_HASH):
        raise ValueError("evaluator evidence identity mismatch")
    raw = correctness.bounded_read(directory / "agent-input.json")
    projection = json.loads(raw)
    if (correctness.sha_bytes(raw) != INPUT_HASH
            or set(projection) != {"instance_id", "repo", "base_commit", "problem_statement"}
            or any(projection[k] != task[k] for k in ("instance_id", "repo", "base_commit"))
            or not isinstance(projection["problem_statement"], str)
            or not projection["problem_statement"].strip()):
        raise ValueError("agent input projection mismatch")
    for key, (verdict, digest) in REPORTS.items():
        mode = "gold" if key == "gold" else "ec06b-negative-control"
        run_id = RUN + "-" + key
        control = proof[key]
        raw = correctness.bounded_read(directory / key / (mode + "." + run_id + ".json"))
        if (control.get("status") != "PASS" or control.get("run_id") != run_id
                or control.get("official_verdict") != verdict
                or control.get("evaluator_exit") != 0 or control.get("model_requests") != 0
                or control.get("image_id_before") != IMAGE or control.get("image_id_after") != IMAGE
                or control.get("report_sha256") != digest or correctness.sha_bytes(raw) != digest
                or multi.control_verdict(json.loads(raw), task["instance_id"], 0) != verdict):
            raise ValueError("official control evidence mismatch")
    if multi.image_identity(task["image"]) != proof["image"]:
        raise ValueError("official image identity drift")
    return task


def canonical_metadata():
    # No checkout, no working tree hooks, no tags, no credential helper.
    with tempfile.TemporaryDirectory(prefix="sofie-pylint-base-") as tmp:
        root = Path(tmp)
        home = root / "home"
        repo = root / "repo"
        home.mkdir()
        repo.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home),
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
               "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
        cmd = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null",
               "-c", "credential.helper=", "-c", "http.followRedirects=false"]
        subprocess.run([*cmd, "init", "-q"], check=True, env=env, timeout=30)
        subprocess.run([*cmd, "fetch", "--depth=1", "--no-tags", URL, BASE],
                       check=True, env=env, timeout=300)
        head = pilot.output([*cmd, "rev-parse", "FETCH_HEAD"], env=env)
        tree = pilot.output([*cmd, "rev-parse", "FETCH_HEAD^{tree}"], env=env)
        if head != BASE or not re.fullmatch(r"[0-9a-f]{40}", tree):
            raise ValueError("canonical fetch identity mismatch")
        entries = subprocess.check_output([*cmd, "ls-tree", "-r", "-z", "--full-tree", "FETCH_HEAD"],
                                          env=env, timeout=30)
        if not entries or len(entries) > 10_000_000:
            raise ValueError("canonical tree exceeds audit bound")
        return tree, entries


def summarize(canonical, official):
    result = audit.classify(canonical, official)
    result = {k: v for k, v in result.items() if not k.endswith("_sample")}
    if not result["same_paths_and_blob_ids"]:
        decision = "CONTENT_OR_STRUCTURE_REVIEW_REQUIRED"
    elif result["mode_only_count"]:
        decision = "MODE_ONLY_REVIEW_REQUIRED"
    else:
        decision = "EXACT_TRACKED_TREE_MATCH"
    result["source_gate_decision"] = decision
    return result


class Tests(unittest.TestCase):
    def row(self, name=b"a", oid=b"a", mode=b"100644"):
        return mode + b" blob " + oid * 40 + b"\t" + name + b"\0"

    def test_exact(self):
        self.assertEqual(summarize(self.row(), self.row())["source_gate_decision"],
                         "EXACT_TRACKED_TREE_MATCH")

    def test_mode_only(self):
        self.assertEqual(summarize(self.row(), self.row(mode=b"100755"))["source_gate_decision"],
                         "MODE_ONLY_REVIEW_REQUIRED")

    def test_content_and_structure(self):
        for altered in (self.row(oid=b"b"), self.row(name=b"b"), self.row(mode=b"120000")):
            result = summarize(self.row(), altered)
            self.assertEqual(result["source_gate_decision"], "CONTENT_OR_STRUCTURE_REVIEW_REQUIRED")
            self.assertFalse(any(k.endswith("_sample") for k in result))

    def test_duplicate_metadata_rejected(self):
        with self.assertRaises(RuntimeError):
            summarize(self.row() * 2, self.row())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful():
        return 1
    if args.self_test:
        return 0
    if os.geteuid() == 0:
        raise RuntimeError("normal operator required")
    os.umask(0o077)
    verified.check()
    verified.require_package()
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("private state required")
    directory = state / "runs" / ("pylint-source-gate-" + uuid.uuid4().hex)
    directory.mkdir(mode=0o700)
    receipt = {"kind": "pylint_source_gate", "run_id": directory.name,
               "status": "FAIL_OR_UNKNOWN", "instance_id": multi.FIRST,
               "candidate_sha256": multi.CANDIDATE_HASH, "evaluator_run": RUN,
               "canonical_base_commit": BASE, "official_image_id": IMAGE,
               "model_requests": 0, "live_execution_authorized": False,
               "source_sha256": verified.sha(Path(__file__))}
    try:
        task = bind(state)
        receipt["storage"] = multi.disk_check(state, 10)
        canonical_tree, canonical = canonical_metadata()
        official_head, official_tree, official = audit.image_metadata(IMAGE)
        if not official or len(official) > 10_000_000:
            raise ValueError("official tree exceeds audit bound")
        if not all(re.fullmatch(r"[0-9a-f]{40}", item) for item in (official_head, official_tree)):
            raise ValueError("invalid official git metadata")
        if multi.image_identity(task["image"])["id"] != IMAGE:
            raise ValueError("official image changed during audit")
        receipt.update(canonical_tree=canonical_tree, official_head=official_head,
                       official_tree=official_tree, **summarize(canonical, official))
        # Audit completion is deliberately not permission to launch an agent.
        receipt["status"] = "AUDIT_COMPLETE"
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("BLOCKED:", str(exc), file=sys.stderr)
    finally:
        verified.write_json(directory / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", directory / "receipt.json")
    return 0 if receipt["status"] == "AUDIT_COMPLETE" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
