"""Read-only follow-up to a successful repository preflight. No rebuild or inference."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid

import repository_pilot as pilot
import swebench_verified as verified


def classify(canonical, official):
    old, new = pilot.parse_tree(canonical), pilot.parse_tree(official)
    common = old.keys() & new.keys()
    mode_only, content, type_changed = [], [], []
    transitions = Counter()
    for p in sorted(common):
        a, b = old[p], new[p]
        if a[1] != b[1] or (a[0] != b[0] and {a[0], b[0]} != {b"100644", b"100755"}):
            type_changed.append(p)
        elif a[2] != b[2]:
            content.append(p)
        elif a[0] != b[0]:
            mode_only.append(p)
            transitions[(a[0] + b"->" + b[0]).decode()] += 1
    added, removed = new.keys() - old.keys(), old.keys() - new.keys()
    def sample(paths):
        return [p.decode("utf-8", errors="backslashreplace") for p in sorted(paths)[:20]]
    return {
        "canonical_files": len(old), "official_files": len(new),
        "identical_entries": sum(old[p] == new[p] for p in common),
        "mode_only_count": len(mode_only), "mode_transitions": dict(transitions),
        "content_difference_count": len(content), "type_difference_count": len(type_changed),
        "added_count": len(added), "removed_count": len(removed),
        "content_difference_paths_sample": sample(content),
        "type_difference_paths_sample": sample(type_changed),
        "added_paths_sample": sample(added), "removed_paths_sample": sample(removed),
        "same_paths_and_blob_ids": not (content or type_changed or added or removed),
    }


def image_metadata(image_id):
    # Only metadata is returned; no file contents or evaluator records.
    name = "sofie-tree-detail-" + uuid.uuid4().hex
    script = r"""
set -eu
export GIT_OPTIONAL_LOCKS=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
g() { git -c safe.directory=/testbed -c core.fsmonitor=false -C /testbed "$@"; }
g rev-parse HEAD
g rev-parse HEAD^{tree}
g ls-tree -r -z --full-tree HEAD
"""
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--user", "0:0", "--memory", "512m", "--pids-limit", "64",
           "--entrypoint", "/bin/bash", image_id, "-ec", script]
    try:
        result = subprocess.check_output(cmd, timeout=60)
        head, tree, entries = result.split(b"\n", 2)
        return head.decode(), tree.decode(), entries
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=30)


class Tests(unittest.TestCase):
    def test_classification(self):
        def row(path, oid=b"a", mode=b"100644"):
            return mode + b" blob " + oid * 40 + b"\t" + path + b"\0"
        a = row(b"a") + row(b"b")
        b = row(b"a", mode=b"100755") + row(b"b")
        result = classify(a, b)
        self.assertEqual(result["mode_only_count"], 1)
        self.assertEqual(result["content_difference_count"], 0)
        self.assertTrue(result["same_paths_and_blob_ids"])
        c = row(b"a", b"b") + row(b"c")
        result = classify(a, c)
        self.assertEqual(result["content_difference_count"], 1)
        self.assertEqual(result["added_count"], 1)
        self.assertEqual(result["removed_count"], 1)
        self.assertFalse(result["same_paths_and_blob_ids"])

    def test_type_change(self):
        a = b"100644 blob " + b"a" * 40 + b"\ta\0"
        b = b"120000 blob " + b"a" * 40 + b"\ta\0"
        self.assertEqual(classify(a, b)["type_difference_count"], 1)
        self.assertFalse(classify(a, b)["same_paths_and_blob_ids"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    args = parser.parse_args()
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful():
        return 1
    if os.geteuid() == 0:
        raise RuntimeError("run as normal operator")
    os.umask(0o077)
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("state must be private")
    manifest, task = pilot.load_task(state)
    proof = json.loads((state / "repository-preflight.json").read_text())
    image = proof["image"]
    if (proof["status"] != "PASS" or proof["mode"] != "preflight"
            or proof["actual_upstream_attempts"] != 0
            or proof["instance_id"] != task["instance_id"]
            or proof["dataset_revision"] != verified.REVISION
            or image["source_hashes"] != pilot.source_hashes()
            or image["base_commit"] != task["base_commit"]
            or pilot.inspect_image(manifest["official_image"])["Id"] != image["official_image_id"]
            or pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("matching successful immutable preflight required")
    canonical_head, canonical_tree, canonical_entries = image_metadata(image["image_id"])
    official_head, official_tree, official_entries = image_metadata(image["official_image_id"])
    if (canonical_tree != image["base_tree"]
            or canonical_tree != proof["container_check"]["base_tree"]
            or official_tree != proof["container_check"]["official_image_tree"]
            or official_head != proof["container_check"]["official_image_head"]):
        raise RuntimeError("image metadata does not match preflight")
    result = classify(canonical_entries, official_entries)
    original = image["source_audit"]
    if (result["identical_entries"] + result["mode_only_count"] +
            result["content_difference_count"] + result["type_difference_count"] !=
            result["canonical_files"] - result["removed_count"] or
            result["mode_only_count"] + result["content_difference_count"] +
            result["type_difference_count"] != original["changed_count"]):
        raise RuntimeError("tree audit inconsistent")
    receipt = {"kind": "repository_source_detail", "status": "AUDIT_COMPLETE",
               "preflight_run_id": proof["run_id"], "instance_id": task["instance_id"],
               "dataset_revision": verified.REVISION, "base_commit": task["base_commit"],
               "canonical_tree": canonical_tree, "official_head": official_head,
               "official_tree": official_tree, "agent_image_id": image["image_id"],
               "official_image_id": image["official_image_id"],
               "audit_script_sha256": verified.sha(Path(__file__)), "model_requests": 0, **result}
    verified.write_json(state / "repository-source-detail.json", receipt)
    print(json.dumps(receipt, indent=2))
    print("Live gate unchanged; review this audit before inference.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit("BLOCKED: " + str(exc))
