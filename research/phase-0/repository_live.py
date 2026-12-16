"""Reviewed one-instance live pilot using the existing verified worker image.

Only the observed regular-file executable-bit discrepancy is accepted.
No changes to the worker, evaluator, or original preflight proof.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
import warnings

import repository_pilot as pilot
import repository_source_audit as audit
import swebench_verified as verified

OFFICIAL_IMAGE = "sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0"
CANONICAL_TREE = "7d23c0279ecd62722b2c0d71d6596bbd9eabdd32"
OFFICIAL_TREE = "67df329450c30a6d53661f9c01ce3d486df750ba"
BASE_COMMIT = "cffd4e0f86fefd4802349a9f9b19ed70934ea354"
REVIEW = {"canonical_files": 1828, "official_files": 1828,
          "identical_entries": 70, "mode_only_count": 1758,
          "mode_transitions": {"100644->100755": 1758},
          "content_difference_count": 0, "type_difference_count": 0,
          "added_count": 0, "removed_count": 0, "same_paths_and_blob_ids": True}


def require_reviewed_modes(result):
    if any(result.get(k) != v for k, v in REVIEW.items()):
        raise RuntimeError("source difference is outside the reviewed mode-only exception")


def check_tracked_worktree(image_id):
    # Read-only inspection in a fresh local image; no agent, host mounts or network.
    # This checks tracked Git state, not ignored files or every dependency.
    name = "sofie-live-tree-check-" + uuid.uuid4().hex
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--user", "0:0", "--memory", "512m", "--pids-limit", "64",
           "--entrypoint", "/bin/bash", image_id, "-ec",
           "export GIT_OPTIONAL_LOCKS=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null; "
           "git -c safe.directory=/testbed -c core.fsmonitor=false -C /testbed "
           "diff --quiet --no-ext-diff --no-textconv --ignore-submodules=none HEAD --"]
    try:
        subprocess.run(cmd, check=True, timeout=60)
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=30)


def validate_binding(proof, detail, manifest, task):
    image = proof["image"]
    check = proof["container_check"]
    if (proof["status"] != "PASS" or proof["mode"] != "preflight"
            or proof["actual_upstream_attempts"] != 0 or not proof["container_removed"]
            or proof["instance_id"] != verified.SMOKE or task["instance_id"] != verified.SMOKE
            or proof["dataset_revision"] != verified.REVISION
            or image["source_hashes"] != pilot.source_hashes()
            or image["base_commit"] != BASE_COMMIT or task["base_commit"] != BASE_COMMIT
            or manifest["base_commit"] != BASE_COMMIT or image["base_tree"] != CANONICAL_TREE
            or check["base_tree"] != CANONICAL_TREE or check["official_image_tree"] != OFFICIAL_TREE
            or check["status"] != "PASS" or image["official_image_id"] != OFFICIAL_IMAGE
            or image["uid"] != os.getuid() or image["gid"] != os.getgid()
            or detail["status"] != "AUDIT_COMPLETE" or detail["model_requests"] != 0
            or detail["preflight_run_id"] != proof["run_id"]
            or detail["instance_id"] != task["instance_id"]
            or detail["dataset_revision"] != verified.REVISION
            or detail["base_commit"] != BASE_COMMIT
            or detail["canonical_tree"] != CANONICAL_TREE or detail["official_tree"] != OFFICIAL_TREE
            or detail["official_head"] != check["official_image_head"]
            or detail["agent_image_id"] != image["image_id"]
            or detail["official_image_id"] != OFFICIAL_IMAGE
            or detail["audit_script_sha256"] != verified.sha(Path(audit.__file__))):
        raise RuntimeError("matching preflight and detailed audit required")
    require_reviewed_modes(detail)
    return image


class Tests(unittest.TestCase):
    def test_exact_review(self):
        require_reviewed_modes(REVIEW)

    def test_reject_changes(self):
        for key, value in (("content_difference_count", 1), ("type_difference_count", 1),
                           ("added_count", 1), ("removed_count", 1),
                           ("mode_only_count", 1757), ("same_paths_and_blob_ids", False)):
            with self.assertRaises(RuntimeError):
                require_reviewed_modes({**REVIEW, key: value})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=pilot.MODELS)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    args = parser.parse_args()
    suite = unittest.TestSuite()
    for cls in (pilot.Tests, audit.Tests, Tests):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        return 1
    if os.geteuid() == 0 or not sys.stdin.isatty():
        raise RuntimeError("normal user interactive terminal required")
    os.umask(0o077)
    verified.check()
    verified.require_package()
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("private operator-owned state required")
    manifest, task = pilot.load_task(state)
    proof = json.loads((state / "repository-preflight.json").read_text())
    detail = json.loads((state / "repository-source-detail.json").read_text())
    image = validate_binding(proof, detail, manifest, task)
    if (pilot.inspect_image(manifest["official_image"])["Id"] != OFFICIAL_IMAGE
            or pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("image identity changed")
    _, canonical_tree, canonical_entries = audit.image_metadata(image["image_id"])
    official_head, official_tree, official_entries = audit.image_metadata(OFFICIAL_IMAGE)
    if (canonical_tree != CANONICAL_TREE or official_tree != OFFICIAL_TREE
            or official_head != detail["official_head"]):
        raise RuntimeError("tree identity changed")
    require_reviewed_modes(audit.classify(canonical_entries, official_entries))
    check_tracked_worktree(image["image_id"])
    check_tracked_worktree(OFFICIAL_IMAGE)
    review_receipt = {
        "kind": "reviewed_live_gate", "status": "PASS",
        "scope": "single public exploratory issue; ordinary executable-bit differences only",
        "preflight_run_id": proof["run_id"], "instance_id": task["instance_id"],
        "dataset_revision": verified.REVISION, "base_commit": BASE_COMMIT,
        "canonical_tree": CANONICAL_TREE, "official_tree": OFFICIAL_TREE,
        "agent_image_id": image["image_id"], "official_image_id": OFFICIAL_IMAGE,
        "audit_receipt_sha256": verified.sha(state / "repository-source-detail.json"),
        "gate_source_sha256": verified.sha(Path(__file__)),
        "tracked_worktree_diff_checks": "PASS", **REVIEW}
    print(json.dumps(review_receipt, indent=2))
    print("Real issue:", task["instance_id"], "|", args.model,
          "| at most", pilot.MAX_REQUESTS, "requests;",
          pilot.MAX_OUTPUT, "requested output tokens/request.")
    print("Canonical and evaluator file modes differ. Exploratory pilot only.")
    if input("Confirm authorized model access, quota and disposable host [type YES]: ") != "YES":
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("SOFIE API key (hidden): ").strip()
    if not key or "\r" in key or "\n" in key:
        raise RuntimeError("invalid credential")
    # Bind the reviewed exception to the ordinary worker receipt without
    # altering the original preflight, worker code or image.
    return pilot.run_worker(state, manifest, task,
                            {**image, "reviewed_live_gate": review_receipt},
                            args.model, False, key)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
