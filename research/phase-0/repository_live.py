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
import tempfile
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


# Run inside the immutable image under the appropriate UID. Do not use
# git diff's index/stat-cache shortcuts, clean filters or filesystem writes.
WORKTREE_CHECK = r"""
import hashlib
import json
import os
import stat
import subprocess
import sys

root = os.fsencode(sys.argv[1])
raw = subprocess.check_output([
    "git", "-c", "safe.directory=" + sys.argv[1], "-c", "core.fsmonitor=false",
    "-C", sys.argv[1], "ls-tree", "-r", "-z", "--full-tree", "HEAD"])
errors = []
count = 0
for entry in raw.split(b"\0"):
    if not entry:
        continue
    meta, path = entry.split(b"\t", 1)
    mode, kind, oid = meta.split(b" ")
    count += 1
    try:
        if path.startswith(b"/") or b".." in path.split(b"/"):
            raise ValueError("invalid_path")
        target = os.path.join(root, path)
        info = os.lstat(target)
        if kind != b"blob":
            raise ValueError("unsupported_object_type")
        if mode == b"120000" and stat.S_ISLNK(info.st_mode):
            data = os.readlink(target)
            digest = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest().encode()
        elif mode in (b"100644", b"100755") and stat.S_ISREG(info.st_mode):
            actual_mode = b"100755" if info.st_mode & stat.S_IXUSR else b"100644"
            if actual_mode != mode:
                raise ValueError("executable_mode_mismatch")
            h = hashlib.sha1(b"blob " + str(info.st_size).encode() + b"\0")
            with open(target, "rb") as stream:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    h.update(chunk)
            digest = h.hexdigest().encode()
        else:
            raise ValueError("file_type_mismatch")
        if digest != oid:
            raise ValueError("blob_hash_mismatch")
    except (OSError, ValueError) as exc:
        errors.append({"path": os.fsdecode(path),
                       "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__})
print(json.dumps({"tracked_entries": count, "mismatch_count": len(errors),
                  "mismatch_sample": errors[:20]}))
sys.exit(0 if count and not errors else 1)
"""


def check_tracked_worktree(image_id, uid, gid):
    # Use the agent's UID for the canonical image: root without DAC_OVERRIDE
    # cannot necessarily read the operator-owned private checkout. Inspect
    # actual raw bytes and mode against each image's own committed tree.
    name = "sofie-live-tree-check-" + uuid.uuid4().hex
    launcher = r"""
set -eu
export GIT_OPTIONAL_LOCKS=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
for p in /opt/sofie-test-env/bin/python /opt/miniconda3/envs/testbed/bin/python /opt/conda/envs/testbed/bin/python /opt/miniconda/envs/testbed/bin/python /root/miniconda3/envs/testbed/bin/python /usr/bin/python3; do
    if test -x "$p"; then exec "$p" -c "$1" /testbed; fi
done
exit 2
"""
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--user", str(uid) + ":" + str(gid), "--memory", "512m", "--pids-limit", "64",
           "--entrypoint", "/bin/bash", image_id, "-ec", launcher, "audit", WORKTREE_CHECK]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if result.returncode not in (0, 1):
            raise RuntimeError("tracked worktree inspection failed (exit %s)" % result.returncode)
        report = json.loads(result.stdout)
        print(json.dumps({"kind": "tracked_worktree_audit", "image_id": image_id,
                          "uid": uid, **report}), flush=True)
        if result.returncode or report["tracked_entries"] != REVIEW["canonical_files"] or report["mismatch_count"]:
            raise RuntimeError("tracked worktree mismatch; inspect metadata above")
        return report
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
    def test_raw_worktree_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", directory], check=True)
            file = root / "fixture.py"
            file.write_bytes(b"original\n")
            file.chmod(0o644)
            subprocess.run(["git", "-C", directory, "add", "fixture.py"], check=True)
            subprocess.run(["git", "-C", directory, "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@invalid", "-c", "commit.gpgsign=false",
                            "-c", "core.hooksPath=/dev/null", "commit", "-qm", "fixture"], check=True)
            def inspect():
                result = subprocess.run([sys.executable, "-c", WORKTREE_CHECK, directory],
                                        capture_output=True, text=True, check=False)
                return result.returncode, json.loads(result.stdout)
            self.assertEqual(inspect()[0], 0)
            file.chmod(0o755)
            code, report = inspect()
            self.assertEqual(code, 1)
            self.assertEqual(report["mismatch_sample"][0]["reason"], "executable_mode_mismatch")
            file.chmod(0o644)
            file.write_bytes(b"modified\n")
            code, report = inspect()
            self.assertEqual(code, 1)
            self.assertEqual(report["mismatch_sample"][0]["reason"], "blob_hash_mismatch")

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
    canonical_worktree = check_tracked_worktree(image["image_id"], image["uid"], image["gid"])
    official_worktree = check_tracked_worktree(OFFICIAL_IMAGE, 0, 0)
    review_receipt = {
        "kind": "reviewed_live_gate", "status": "PASS",
        "scope": "single public exploratory issue; ordinary executable-bit differences only",
        "preflight_run_id": proof["run_id"], "instance_id": task["instance_id"],
        "dataset_revision": verified.REVISION, "base_commit": BASE_COMMIT,
        "canonical_tree": CANONICAL_TREE, "official_tree": OFFICIAL_TREE,
        "agent_image_id": image["image_id"], "official_image_id": OFFICIAL_IMAGE,
        "audit_receipt_sha256": verified.sha(state / "repository-source-detail.json"),
        "gate_source_sha256": verified.sha(Path(__file__)),
        "tracked_worktree_diff_checks": "PASS",
        "tracked_worktree_checks": {"canonical": canonical_worktree, "official": official_worktree}, **REVIEW}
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
