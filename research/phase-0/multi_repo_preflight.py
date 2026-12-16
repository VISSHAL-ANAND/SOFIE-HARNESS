"""EC-06b.2: qualify official evaluator on one new tuning issue.

Evaluation-side only. No live inference, no agent worker, no holdout solutions.
Explicit --allow-image-pull permits one official image download if absent.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import unittest
import uuid

import benchmark_plan as plan
import correctness_verifier as correctness
import repository_pilot as pilot
import swebench_verified as verified

CANDIDATE_HASH = "8630487dbbb28e4ba271210fb8fdcca17c7bb51dd386c80338b08d09d9e77d1f"
CATALOG_HASH = "d6e667e8892ce1b173739be5a6419f768ef65455a7404baf98cf09a332d087e5"
FIRST = "pylint-dev__pylint-7080"
MARKER = ".sofie-ec06b-negative-control.txt"
NEGATIVE_PATCH = (
    "diff --git a/" + MARKER + " b/" + MARKER + "\n"
    "new file mode 100644\n"
    "--- /dev/null\n"
    "+++ b/" + MARKER + "\n"
    "@@ -0,0 +1 @@\n"
    "+SOFIE_EC06B_NON_SOLUTION_CONTROL\n"
)
GIB = 1024 ** 3


def check_candidate(document):
    if not isinstance(document, dict):
        raise ValueError("invalid candidate")
    body = {k: v for k, v in document.items() if k != "candidate_sha256"}
    if (plan.digest(body) != document.get("candidate_sha256") or
            document["candidate_sha256"] != CANDIDATE_HASH or
            document.get("metadata_catalog_sha256") != CATALOG_HASH or
            document.get("status") != "CANDIDATE_NOT_APPROVED" or
            document.get("live_execution_authorized") is not False or
            document.get("dataset_revision") != verified.REVISION or
            document.get("evaluator_version") != verified.VERSION):
        raise ValueError("candidate identity or authorization mismatch")
    tasks = document.get("tasks", [])
    if not tasks or tasks[0].get("instance_id") != FIRST or tasks[0].get("split") != "tuning":
        raise ValueError("first declared tuning task mismatch")
    return tasks[0]


def project_instance(row, task):
    if not isinstance(row, dict) or any(row.get(k) != task.get(k) for k in plan.FIELDS):
        raise ValueError("selected row differs from candidate")
    for k in ("problem_statement", "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS",
              "image", "eval_script", "log_parser", "eval_type", "version"):
        if k not in row:
            raise ValueError("required evaluator field absent: " + k)
    for k in ("problem_statement", "image", "eval_script", "log_parser", "eval_type", "version"):
        if not isinstance(row[k], str) or not row[k].strip():
            raise ValueError("invalid evaluator field: " + k)
    # Reference fields stay in the evaluator-side row, never in agent projection.
    return {k: row[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}


def disk_check(state, minimum_gib):
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint:
        endpoint = pilot.output(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], timeout=30)
    if not endpoint.startswith("unix://"):
        raise RuntimeError("local Unix Docker endpoint required for disk check")
    root = Path(pilot.output(["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=30))
    if not root.is_absolute():
        raise RuntimeError("Docker data root unknown")
    try:
        docker_free = shutil.disk_usage(root).free
        state_free = shutil.disk_usage(state).free
    except OSError as exc:
        raise RuntimeError("cannot measure Docker/state free storage; inspect permissions and storage, no automatic sudo") from exc
    result = {"docker_root": str(root), "docker_free_bytes": docker_free,
              "state_free_bytes": state_free, "local_minimum_bytes": minimum_gib * GIB}
    print(json.dumps({"kind": "storage_check", **result}, indent=2), flush=True)
    if min(docker_free, state_free) < minimum_gib * GIB:
        raise RuntimeError("insufficient free storage for single-task preflight")
    return result


def image_identity(tag):
    info = pilot.inspect_image(tag)
    ident = info["Id"]
    repo = tag.rsplit(":", 1)[0]
    digests = sorted(d for d in info.get("RepoDigests", [])
                     if isinstance(d, str) and d.startswith(repo + "@sha256:")
                     and re.fullmatch(r"[0-9a-f]{64}", d.rsplit(":", 1)[-1]))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", ident) or not digests:
        raise RuntimeError("official image has no matching recorded repository digest")
    return {"tag": tag, "id": ident, "repo_digests": digests, "size_bytes": info.get("Size")}


def prepare_image(tag, allowed):
    exists = subprocess.run(["docker", "image", "inspect", tag], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    if not exists:
        if not allowed:
            raise RuntimeError("official image not local; rerun with --allow-image-pull")
        subprocess.run(["docker", "pull", "--platform", "linux/amd64", tag], check=True, timeout=1800)
    return image_identity(tag)


def control_verdict(report, instance, rc):
    if rc != 0 or not isinstance(report, dict):
        return "UNKNOWN"
    if report.get("unstopped_instances") != 0 or report.get("unstopped_containers") != []:
        return "UNKNOWN"
    return correctness.report_verdict(report, instance)


def evaluate(run_dir, dataset, task, image, gold):
    mode = "gold" if gold else "ec06b-negative-control"
    eval_id = run_dir.name + ("-gold" if gold else "-negative")
    directory = run_dir / ("gold" if gold else "negative")
    directory.mkdir(mode=0o700)
    pred_arg = "gold"
    prediction_hash = None
    if not gold:
        # Make a non-solving, nonempty patch independent of solution fields.
        subprocess.run(["docker", "run", "--rm", "--network", "none", "--read-only",
                        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                        "--user", "0:0", "--memory", "256m", "--pids-limit", "32",
                        "--entrypoint", "/bin/sh", image["id"], "-ec",
                        "test -d /testbed && test -r /testbed && test -x /testbed && "
                        "test ! -e /testbed/" + MARKER + " && test ! -L /testbed/" + MARKER],
                       check=True, timeout=30)
        pred = directory / "prediction.jsonl"
        pred.write_text(json.dumps({"instance_id": task["instance_id"],
                                    "model_name_or_path": mode, "model_patch": NEGATIVE_PATCH}) + "\n")
        prediction_hash = verified.sha(pred)
        pred_arg = str(pred)
    before = image_identity(task["image"])
    if before != image:
        raise RuntimeError("official image identity drift before evaluation")
    cmd = [sys.executable, "-m", "swebench.harness.run_evaluation",
           "--dataset_name", str(dataset), "--split", "test", "--instance_ids", task["instance_id"],
           "--predictions_path", pred_arg, "--max_workers", "1", "--timeout", "1800",
           "--run_id", eval_id, "--report_dir", str(directory)]
    start = time.monotonic()
    result = subprocess.run(cmd, cwd=directory, check=False)
    after = image_identity(task["image"])
    report_path = directory / (mode + "." + eval_id + ".json")
    report = None
    report_hash = None
    if report_path.is_file():
        raw = correctness.bounded_read(report_path)
        report = json.loads(raw)
        report_hash = correctness.sha_bytes(raw)
    verdict = control_verdict(report, task["instance_id"], result.returncode)
    expected = "RESOLVED" if gold else "UNRESOLVED"
    return {"kind": mode, "run_id": eval_id, "status": "PASS" if verdict == expected and before == after else "FAIL_OR_UNKNOWN",
            "official_verdict": verdict, "expected_verdict": expected,
            "evaluator_exit": result.returncode, "report_sha256": report_hash,
            "prediction_sha256": prediction_hash,
            "image_id_before": before["id"], "image_id_after": after["id"],
            "image_identity_unchanged": before == after, "elapsed_ms": round((time.monotonic() - start) * 1000, 2),
            "model_requests": 0}


class Tests(unittest.TestCase):
    def test_candidate_tamper(self):
        for value in (None, {}, {"candidate_sha256": CANDIDATE_HASH, "live_execution_authorized": True}):
            with self.assertRaises(ValueError):
                check_candidate(value)

    def test_projection_and_identity(self):
        task = {"instance_id": FIRST, "repo": "pylint-dev/pylint", "base_commit": "a" * 40, "image": "fixture:latest"}
        row = {**task, "problem_statement": "issue", "patch": "reference", "test_patch": "tests",
               "FAIL_TO_PASS": [], "PASS_TO_PASS": [], "eval_script": "script",
               "log_parser": "parser", "eval_type": "type", "version": "v"}
        self.assertEqual(set(project_instance(row, task)), {"instance_id", "repo", "base_commit", "problem_statement"})
        with self.assertRaises(ValueError):
            project_instance({**row, "base_commit": "b" * 40}, task)
        del row["test_patch"]
        with self.assertRaises(ValueError):
            project_instance(row, task)

    def test_control_outcomes(self):
        for resolved, expected in ((True, "RESOLVED"), (False, "UNRESOLVED")):
            row = correctness.Tests().sample(resolved)
            row.update(unstopped_instances=0, unstopped_containers=[])
            self.assertEqual(control_verdict(row, verified.SMOKE, 0), expected)
            self.assertEqual(control_verdict(row, verified.SMOKE, 1), "UNKNOWN")
            row["unstopped_instances"] = 1
            self.assertEqual(control_verdict(row, verified.SMOKE, 0), "UNKNOWN")

    def test_negative_patch_scope(self):
        self.assertEqual(NEGATIVE_PATCH.count("diff --git "), 1)
        self.assertIn("+++ b/" + MARKER + "\n", NEGATIVE_PATCH)
        self.assertIn("+SOFIE_EC06B_NON_SOLUTION_CONTROL\n", NEGATIVE_PATCH)
        self.assertNotIn("pylint/", NEGATIVE_PATCH)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--allow-image-pull", action="store_true")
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
    document = correctness.load_json(state / "comparative-candidate-v1.json")
    task = check_candidate(document)
    run_dir = state / "runs" / ("multi-repo-preflight-" + uuid.uuid4().hex)
    run_dir.mkdir(mode=0o700)
    receipt = {"kind": "multi_repository_evaluator_preflight", "status": "FAIL_OR_UNKNOWN",
               "run_id": run_dir.name, "candidate_sha256": CANDIDATE_HASH,
               "task": task, "model_requests": 0, "live_execution_authorized": False,
               "source_sha256": verified.sha(Path(__file__))}
    try:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_DATASETS_OFFLINE"] = "1"
        from datasets import load_dataset
        ds = load_dataset(verified.DATASET, revision=verified.REVISION, split="test")
        meta = [dict(row) for row in ds.select_columns(list(plan.FIELDS))]
        rebuilt = plan.candidate(meta, document["excluded_instances"], getattr(ds, "_fingerprint", None))
        if rebuilt != document:
            raise ValueError("cached metadata/fingerprint or schedule differs from frozen candidate")
        indexes = [i for i, row in enumerate(meta) if row["instance_id"] == FIRST]
        if len(indexes) != 1:
            raise ValueError("selected instance not unique")
        row = dict(ds[indexes[0]])
        agent = project_instance(row, task)
        from swebench.harness.utils import make_test_spec
        spec = make_test_spec(row)
        if spec.instance_id != FIRST or spec.image != task["image"]:
            raise RuntimeError("official evaluator specification mismatch")
        dataset = run_dir / "evaluator-instance.json"
        agent_file = run_dir / "agent-input.json"
        verified.write_json(dataset, [row])
        verified.write_json(agent_file, agent)
        receipt["dataset_sha256"] = verified.sha(dataset)
        receipt["agent_input_sha256"] = verified.sha(agent_file)
        receipt["storage_before"] = disk_check(state, 20)
        image = prepare_image(task["image"], args.allow_image_pull)
        receipt["image"] = image
        receipt["storage_after_pull"] = disk_check(state, 10)
        receipt["gold"] = evaluate(run_dir, dataset, task, image, True)
        print(json.dumps(receipt["gold"], indent=2), flush=True)
        if receipt["gold"]["status"] != "PASS":
            raise RuntimeError("positive control failed; no negative control started")
        receipt["negative"] = evaluate(run_dir, dataset, task, image, False)
        receipt["storage_after"] = disk_check(state, 10)
        if receipt["negative"]["status"] == "PASS":
            receipt["status"] = "PASS"
    except (RuntimeError, ValueError, OSError, KeyError, ImportError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("BLOCKED:", str(exc), file=sys.stderr)
    finally:
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
