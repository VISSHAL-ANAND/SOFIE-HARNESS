"""SWE-bench Verified real-issue preparation and official local evaluation.

This is the evaluation-side controller, not the inference agent. It must
never be mounted into an agent container or used as a source of solutions.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

DATASET = "SWE-bench/SWE-bench_Verified"
REVISION = "78f471bf655a3137b2e8a75af1501690ec009ec3"
VERSION = "5.0.1"
SMOKE = "sympy__sympy-20590"
MODELS = ("sofie-code-0", "sofie-think-0")
OPENCODE = "d98c6c183c72d0f9aa66108721b2a27c04936df2"
DEFAULT_STATE = Path.home() / ".local/state/sofie-swebench-verified-v5"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def validate_instance(row):
    if row.get("instance_id") != SMOKE or row.get("repo") != "sympy/sympy":
        raise ValueError("unexpected smoke instance")
    if not re.fullmatch(r"[0-9a-f]{40}", row["base_commit"]):
        raise ValueError("invalid base commit")
    for field in ("problem_statement", "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS"):
        if field not in row:
            raise ValueError("missing dataset field")
    for field in ("image", "eval_script", "log_parser", "eval_type", "version"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("missing or invalid v5 dataset field: " + field)
    if not isinstance(row["problem_statement"], str) or not row["problem_statement"].strip():
        raise ValueError("empty issue")
    if not isinstance(row["patch"], str) or not row["patch"].strip():
        raise ValueError("missing reference patch")
    return {k: row[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}


def validate_prediction(row, instance_id, model):
    if not isinstance(row, dict) or set(row) != {"instance_id", "model_name_or_path", "model_patch"}:
        raise ValueError("prediction must use exact official fields")
    if row["instance_id"] != instance_id or row["model_name_or_path"] != "opencode-2.5.1/" + model:
        raise ValueError("prediction identity mismatch")
    patch = row["model_patch"]
    if not isinstance(patch, str) or len(patch.encode("utf-8")) > 1_000_000:
        raise ValueError("invalid patch")
    if "\0" in patch:
        raise ValueError("binary NUL in patch")
    return row


def verdict(summary, instance):
    """Do not mistake evaluator exit code for resolution."""
    if not isinstance(summary, dict):
        return "UNKNOWN"
    for key in ("infra_failure_ids", "ambiguous_failure_ids", "error_ids"):
        if instance in (summary.get(key) or []):
            return "UNKNOWN"
    resolved = summary.get("resolved_ids")
    unresolved = summary.get("unresolved_ids")
    if not isinstance(resolved, list) or not isinstance(unresolved, list):
        return "UNKNOWN"
    if instance in resolved and instance not in unresolved:
        return "RESOLVED"
    if instance in unresolved and instance not in resolved:
        return "UNRESOLVED"
    return "UNKNOWN"


def check():
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise RuntimeError("this initial pilot requires Linux x86_64")
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI missing; install an approved Docker Engine first")
    result = subprocess.run(["docker", "info", "--format", "{{json .}}"],
                            text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError("Docker daemon inaccessible; do not run the whole controller as root")
    info = json.loads(result.stdout)
    if info.get("OSType") != "linux" or info.get("Architecture") not in ("x86_64", "amd64"):
        raise RuntimeError("Docker Linux x86_64 engine required")
    print(json.dumps({"kind": "host_check", "status": "PASS", "docker_server": info.get("ServerVersion"),
                      "docker_cpus": info.get("NCPU"), "docker_memory_bytes": info.get("MemTotal"),
                      "home_free_bytes": shutil.disk_usage(Path.home()).free,
                      "python": platform.python_version(),
                      "uv_available": bool(shutil.which("uv"))}, indent=2))
    print("Home free space is not necessarily Docker's data-root free space.")
    print("Official full-suite guidance: 120 GB free storage, 16 GB RAM, 8 CPU cores; pilot uses one worker.")


def require_package():
    if importlib.metadata.version("swebench") != VERSION:
        raise RuntimeError("install the pinned official swebench==" + VERSION)


def load_lock(state):
    manifest = json.loads((state / "manifest.json").read_text())
    if manifest["dataset"] != DATASET or manifest["dataset_revision"] != REVISION or manifest["evaluator_version"] != VERSION:
        raise RuntimeError("state lock mismatch")
    for name in ("evaluator-instance.json", "agent-input.json"):
        if sha(state / name) != manifest["hashes"][name]:
            raise RuntimeError("locked dataset file changed")
    rows = json.loads((state / "evaluator-instance.json").read_text())
    if not isinstance(rows, list) or len(rows) != 1:
        raise RuntimeError("expected one locked instance")
    if validate_instance(rows[0]) != json.loads((state / "agent-input.json").read_text()):
        raise RuntimeError("agent projection mismatch")
    from swebench.harness.utils import make_test_spec
    spec = make_test_spec(rows[0])
    if spec.instance_id != SMOKE or spec.image != rows[0]["image"]:
        raise RuntimeError("official test specification mismatch")
    return manifest


def prepare(state):
    check()
    require_package()
    if (state / "manifest.json").exists():
        print(json.dumps(load_lock(state), indent=2))
        return
    # A pinned public dataset snapshot, not mutable 'main'. Do not export
    # the complete dataset or its reference fields to the agent.
    from datasets import load_dataset
    ds = load_dataset(DATASET, revision=REVISION, split="test")
    if len(ds) != 500:
        raise RuntimeError("expected exactly 500 Verified instances at pinned revision")
    rows = [dict(row) for row in ds if row["instance_id"] == SMOKE]
    if len(rows) != 1:
        raise RuntimeError("official smoke instance missing or duplicated")
    row = rows[0]
    agent = validate_instance(row)
    from swebench.harness.utils import make_test_spec
    spec = make_test_spec(row)
    if spec.instance_id != SMOKE or spec.image != row["image"]:
        raise RuntimeError("official test specification mismatch")
    write_json(state / "evaluator-instance.json", [row])
    write_json(state / "agent-input.json", agent)
    manifest = {
        "dataset": DATASET, "dataset_revision": REVISION, "dataset_size": len(ds),
        "split": "test", "instance_id": SMOKE, "repo": agent["repo"],
        "base_commit": agent["base_commit"], "evaluator_version": VERSION,
        "official_image": row["image"],
        "opencode_revision": OPENCODE, "purpose": "public exploratory infrastructure pilot",
        "hashes": {name: sha(state / name) for name in ("evaluator-instance.json", "agent-input.json")},
        "dependencies": {p.metadata["Name"]: p.version for p in importlib.metadata.distributions()
                         if p.metadata.get("Name")},
    }
    write_json(state / "manifest.json", manifest)
    print(json.dumps({k: v for k, v in manifest.items() if k != "dependencies"}, indent=2))


def run_eval(state, prediction=None, model=None):
    check()
    require_package()
    manifest = load_lock(state)
    instance = manifest["instance_id"]
    run_id = ("gold-preflight-" if prediction is None else "opencode-pilot-") + uuid.uuid4().hex
    runs = state / "runs"
    runs.mkdir(mode=0o700, exist_ok=True)
    run_dir = runs / run_id
    run_dir.mkdir(mode=0o700)
    if prediction is None:
        pred_arg = "gold"
    else:
        if prediction.stat().st_size > 1_100_000:
            raise ValueError("prediction file too large")
        lines = prediction.read_text(encoding="utf-8").splitlines()
        if len(lines) != 1:
            raise ValueError("one prediction required for the one-instance pilot")
        row = validate_prediction(json.loads(lines[0]), instance, model)
        pred_file = run_dir / "predictions.jsonl"
        pred_file.write_text(json.dumps(row) + "\n", encoding="utf-8")
        pred_arg = str(pred_file)
    cmd = [sys.executable, "-m", "swebench.harness.run_evaluation",
           "--dataset_name", str(state / "evaluator-instance.json"),
           "--split", "test", "--instance_ids", instance,
           "--predictions_path", pred_arg, "--max_workers", "1",
           "--timeout", "1800", "--run_id", run_id,
           "--report_dir", str(run_dir)]
    print("Running official evaluator:", run_id, flush=True)
    result = subprocess.run(cmd, cwd=run_dir, check=False)
    # Exact filename from the pinned v5.0.1 reporting.py implementation.
    report_name = ("gold" if prediction is None else "opencode-2.5.1__" + model) + "." + run_id + ".json"
    report_path = run_dir / report_name
    reports = [report_path] if report_path.is_file() else []
    # Do not guess PASS if the installed package emits a different layout.
    summary = json.loads(reports[0].read_text()) if len(reports) == 1 else None
    official = verdict(summary, instance)
    receipt = {"kind": "official_evaluation", "mode": "gold_preflight" if prediction is None else "model_prediction",
               "run_id": run_id, "instance_id": instance, "dataset_revision": REVISION,
               "evaluator_version": VERSION, "evaluator_exit": result.returncode,
               "official_image": manifest.get("official_image"),
               "official_verdict": official, "model": model,
               "prediction_sha256": None if prediction is None else sha(Path(pred_arg)),
               "model_requests": 0, "report_found": len(reports) == 1}
    if prediction is None:
        receipt["status"] = "PASS" if result.returncode == 0 and official == "RESOLVED" else "FAIL_OR_UNKNOWN"
    else:
        receipt["status"] = official if result.returncode == 0 else "UNKNOWN"
    write_json(run_dir / "receipt.json", receipt)
    print(json.dumps(receipt, indent=2))
    print("Private evaluation directory:", run_dir)
    return 0 if receipt["status"] in ("PASS", "RESOLVED", "UNRESOLVED") else 1


class Tests(unittest.TestCase):
    def test_agent_projection(self):
        row = {"instance_id": SMOKE, "repo": "sympy/sympy", "base_commit": "a" * 40,
               "problem_statement": "issue", "patch": "secret reference", "test_patch": "secret tests",
               "FAIL_TO_PASS": "[]", "PASS_TO_PASS": "[]", "hints_text": "secret hints",
               "image": "fixture:image", "eval_script": "fixture script", "log_parser": "fixture",
               "eval_type": "fixture", "version": "fixture"}
        self.assertEqual(set(validate_instance(row)), {"instance_id", "repo", "base_commit", "problem_statement"})
        for field in ("image", "eval_script", "log_parser", "eval_type", "version"):
            incomplete = dict(row)
            del incomplete[field]
            with self.assertRaises(ValueError):
                validate_instance(incomplete)

    def test_bad_commit(self):
        with self.assertRaises(ValueError):
            validate_instance({"instance_id": SMOKE, "repo": "sympy/sympy", "base_commit": "main"})

    def test_prediction(self):
        row = {"instance_id": SMOKE, "model_name_or_path": "opencode-2.5.1/sofie-code-0", "model_patch": ""}
        self.assertEqual(validate_prediction(row, SMOKE, MODELS[0]), row)
        with self.assertRaises(ValueError):
            validate_prediction(row, SMOKE, MODELS[1])

    def test_extra_prediction_field(self):
        with self.assertRaises(ValueError):
            validate_prediction({"instance_id": SMOKE, "model_name_or_path": "x", "model_patch": "", "gold": True},
                                SMOKE, MODELS[0])

    def test_verdict(self):
        self.assertEqual(verdict({"resolved_ids": [SMOKE], "unresolved_ids": []}, SMOKE), "RESOLVED")
        self.assertEqual(verdict({"resolved_ids": [], "unresolved_ids": [SMOKE]}, SMOKE), "UNRESOLVED")
        self.assertEqual(verdict({"resolved_ids": [], "unresolved_ids": []}, SMOKE), "UNKNOWN")
        self.assertEqual(verdict({"resolved_ids": [SMOKE], "unresolved_ids": [SMOKE]}, SMOKE), "UNKNOWN")
        self.assertEqual(verdict(None, SMOKE), "UNKNOWN")
        self.assertEqual(verdict({"resolved_ids": [], "unresolved_ids": [SMOKE],
                                  "infra_failure_ids": [SMOKE]}, SMOKE), "UNKNOWN")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "self-test", "prepare", "gold-preflight", "evaluate"))
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--prediction", type=Path)
    parser.add_argument("--model", choices=MODELS)
    args = parser.parse_args()
    if args.command == "self-test":
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    if os.geteuid() == 0:
        parser.error("run as normal user; no sudo for controller")
    os.umask(0o077)
    if args.command == "check":
        check()
        return 0
    state = args.state.expanduser().resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("state directory must be private and owned by operator")
    if args.command == "prepare":
        prepare(state)
        return 0
    if args.command == "gold-preflight":
        return run_eval(state)
    if not args.prediction or not args.model:
        parser.error("evaluate requires --prediction and --model")
    return run_eval(state, args.prediction.expanduser().resolve(), args.model)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired, importlib.metadata.PackageNotFoundError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
