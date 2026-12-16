"""EC-04: independently bind retained patches to official grading evidence.

No inference, no model credentials, no reference patch or hidden tests exposed.
Existing receipts are operator-owned evidence, not cryptographic attestations.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
import uuid

import repository_pilot as pilot
import swebench_verified as verified

PAIRS = (
    ("sofie-code-0", "repo-live-6379720535374e83849b41b72917d0e1",
     "opencode-pilot-1f307f815c0a42738b9cde8b3d1e0552",
     "e1299550cebc666b3364a28d86c0cb57d0ee40b88d6ee08f063ac39f41b9081b"),
    ("sofie-think-0", "repo-live-b00d66acfc5c4162b7f7c5767f44c070",
     "opencode-pilot-e52ee82dc0bc43e99db7afe12099c147",
     "72a1d455116f7342fd76c616f4a681ce487c1c72e5912dda5aaec568e9f5a7e4"),
)
PATCH_HASH = "fb98920b3f5e8182ebf169b56ec64eb1e564d8b4132a4ceff1400c68e4833472"
MARKER_HASH = "3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273"
OFFICIAL_ID = "sha256:3a282752833ce34730ee0621e22033501c993f45742775ca57f04c9ff27178a0"


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def bounded_read(path, limit=1_100_000):
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing or unsafe evidence file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("evidence file exceeds bound")
    return data


def load_json(path):
    return json.loads(bounded_read(path))


def prediction(path, instance, model_name):
    raw = bounded_read(path)
    lines = raw.decode("utf-8").splitlines()
    if len(lines) != 1:
        raise ValueError("prediction must contain one row")
    row = json.loads(lines[0])
    if (not isinstance(row, dict) or set(row) != {"instance_id", "model_name_or_path", "model_patch"}
            or row["instance_id"] != instance or row["model_name_or_path"] != model_name):
        raise ValueError("prediction identity mismatch")
    patch = row["model_patch"]
    if not isinstance(patch, str) or not patch or "\0" in patch or len(patch.encode()) > 1_000_000:
        raise ValueError("invalid nonempty patch")
    return raw, row


def report_verdict(report, instance):
    """Fail closed on missing or inconsistent official v5.0.1 summary fields."""
    if not isinstance(report, dict) or report.get("schema_version") != 2:
        return "UNKNOWN"
    for key in ("total_instances", "submitted_instances", "completed_instances"):
        if type(report.get(key)) is not int or report[key] != 1:
            return "UNKNOWN"
    for key in ("completed_ids", "submitted_ids"):
        if report.get(key) != [instance]:
            return "UNKNOWN"
    for prefix in ("infra_failure", "ambiguous_failure", "empty_patch", "error"):
        if report.get(prefix + "_ids") != [] or report.get(prefix + "_instances") != 0:
            return "UNKNOWN"
    if report.get("incomplete_ids") != []:
        return "UNKNOWN"
    for verdict, yes, no in (("RESOLVED", "resolved", "unresolved"),
                             ("UNRESOLVED", "unresolved", "resolved")):
        if (report.get(yes + "_ids") == [instance] and report.get(no + "_ids") == []
                and report.get(yes + "_instances") == 1 and report.get(no + "_instances") == 0):
            return verdict
    return "UNKNOWN"


def verify_pair(state, manifest, pair):
    model, gen_id, eval_id, expected_prediction = pair
    gen_dir = state / "runs" / gen_id
    eval_dir = state / "runs" / eval_id
    if gen_dir.is_symlink() or eval_dir.is_symlink():
        raise ValueError("unsafe evidence directory")
    gen = load_json(gen_dir / "receipt.json")
    ev = load_json(eval_dir / "receipt.json")
    instance = manifest["instance_id"]
    if (gen.get("kind") != "repository_pilot" or gen.get("mode") != "live"
            or gen.get("run_id") != gen_id or gen.get("instance_id") != instance
            or gen.get("dataset_revision") != verified.REVISION or gen.get("model") != model
            or gen.get("status") != "INCOMPLETE_PATCH" or gen.get("sdk_exit") != 1
            or gen.get("container_removed") is not True
            or gen.get("actual_upstream_attempts") != 12
            or gen.get("image", {}).get("official_image_id") != OFFICIAL_ID
            or gen.get("patch_sha256") != PATCH_HASH):
        raise ValueError("generation receipt identity mismatch")
    if (ev.get("kind") != "official_evaluation" or ev.get("mode") != "model_prediction"
            or ev.get("run_id") != eval_id or ev.get("instance_id") != instance
            or ev.get("dataset_revision") != verified.REVISION or ev.get("model") != model
            or ev.get("evaluator_version") != verified.VERSION
            or ev.get("official_image") != manifest["official_image"]
            or ev.get("evaluator_exit") != 0 or ev.get("report_found") is not True
            or ev.get("model_requests") != 0 or ev.get("prediction_sha256") != expected_prediction):
        raise ValueError("evaluation receipt identity mismatch")
    patch = bounded_read(gen_dir / "candidate.patch", 1_000_000)
    raw, row = prediction(gen_dir / "prediction.jsonl", instance, "opencode-2.5.1/" + model)
    evaluated_raw, evaluated_row = prediction(eval_dir / "predictions.jsonl", instance, "opencode-2.5.1/" + model)
    if (sha_bytes(patch) != PATCH_HASH or patch != row["model_patch"].encode()
            or row != evaluated_row or sha_bytes(evaluated_raw) != expected_prediction):
        raise ValueError("patch or prediction evidence mismatch")
    report_path = eval_dir / ("opencode-2.5.1__" + model + "." + eval_id + ".json")
    report_raw = bounded_read(report_path)
    verdict = report_verdict(json.loads(report_raw), instance)
    if ev.get("official_verdict") != verdict or ev.get("status") != verdict:
        raise ValueError("official report disagrees with receipt")
    if verdict != "RESOLVED":
        raise ValueError("historical resolved claim not verified")
    return {"model": model, "generation_run": gen_id, "evaluation_run": eval_id,
            "generation_status": gen["status"], "correctness_status": verdict,
            "patch_sha256": sha_bytes(patch), "source_prediction_sha256": sha_bytes(raw),
            "evaluated_prediction_sha256": sha_bytes(evaluated_raw),
            "official_report_sha256": sha_bytes(report_raw),
            "status": "PASS"}


def negative_control(state, manifest, run_dir):
    """Grade a non-solution marker-only patch, never a model prediction."""
    proof = load_json(state / "repository-preflight.json")
    run_id = proof.get("run_id", "")
    if not isinstance(run_id, str) or not re.fullmatch(r"repo-preflight-[0-9a-f]{32}", run_id):
        raise ValueError("invalid preflight identity")
    if (proof.get("status") != "PASS" or proof.get("mode") != "preflight"
            or proof.get("actual_upstream_attempts") != 0 or proof.get("patch_sha256") != MARKER_HASH
            or proof.get("instance_id") != manifest["instance_id"]
            or proof.get("dataset_revision") != verified.REVISION):
        raise ValueError("marker control preflight mismatch")
    patch = bounded_read(state / "runs" / run_id / "candidate.patch", 1_000_000)
    if sha_bytes(patch) != MARKER_HASH:
        raise ValueError("marker control hash mismatch")
    text = patch.decode("utf-8")
    if (text.count("diff --git ") != 1 or
            "diff --git a/" + pilot.MARKER + " b/" + pilot.MARKER not in text
            or "+" + pilot.MARKER_TEXT + "\n" not in text):
        raise ValueError("not a marker-only control")
    if pilot.inspect_image(manifest["official_image"])["Id"] != OFFICIAL_ID:
        raise ValueError("official evaluation image identity changed")
    name = "ec04-negative-control"
    instance = manifest["instance_id"]
    eval_id = run_dir.name
    pred = run_dir / "negative-prediction.jsonl"
    pred.write_text(json.dumps({"instance_id": instance, "model_name_or_path": name,
                                "model_patch": text}) + "\n", encoding="utf-8")
    cmd = [sys.executable, "-m", "swebench.harness.run_evaluation",
           "--dataset_name", str(state / "evaluator-instance.json"), "--split", "test",
           "--instance_ids", instance, "--predictions_path", str(pred),
           "--max_workers", "1", "--timeout", "1800", "--run_id", eval_id,
           "--report_dir", str(run_dir)]
    rc = subprocess.run(cmd, cwd=run_dir, check=False).returncode
    report_path = run_dir / (name + "." + eval_id + ".json")
    verdict = "UNKNOWN"
    report_hash = None
    if report_path.is_file():
        data = bounded_read(report_path)
        report_hash = sha_bytes(data)
        if rc == 0:
            verdict = report_verdict(json.loads(data), instance)
    image_after = pilot.inspect_image(manifest["official_image"])["Id"]
    return {"kind": "negative_control", "status": "PASS" if verdict == "UNRESOLVED" and image_after == OFFICIAL_ID else "FAIL_OR_UNKNOWN",
            "official_verdict": verdict, "evaluator_exit": rc, "patch_sha256": MARKER_HASH,
            "prediction_sha256": verified.sha(pred), "report_sha256": report_hash,
            "official_image_id_before": OFFICIAL_ID, "official_image_id_after": image_after,
            "actual_upstream_attempts": 0}


class Tests(unittest.TestCase):
    def sample(self, resolved=True):
        i = verified.SMOKE
        return {"schema_version": 2, "total_instances": 1, "submitted_instances": 1,
                "completed_instances": 1, "completed_ids": [i], "submitted_ids": [i],
                "resolved_ids": [i] if resolved else [], "unresolved_ids": [] if resolved else [i],
                "resolved_instances": int(resolved), "unresolved_instances": int(not resolved),
                "incomplete_ids": [], **{k + suffix: [] if suffix == "_ids" else 0
                for k in ("infra_failure", "ambiguous_failure", "empty_patch", "error")
                for suffix in ("_ids", "_instances")}}

    def test_resolved(self):
        self.assertEqual(report_verdict(self.sample(), verified.SMOKE), "RESOLVED")

    def test_unresolved(self):
        self.assertEqual(report_verdict(self.sample(False), verified.SMOKE), "UNRESOLVED")

    def test_infra_and_ambiguity(self):
        for key in ("infra_failure", "ambiguous_failure", "error", "empty_patch"):
            row = self.sample(False)
            row[key + "_ids"] = [verified.SMOKE]
            row[key + "_instances"] = 1
            self.assertEqual(report_verdict(row, verified.SMOKE), "UNKNOWN")

    def test_inconsistent_counts_and_ids(self):
        for key, value in (("resolved_instances", 0), ("unresolved_ids", [verified.SMOKE]),
                           ("completed_ids", []), ("submitted_ids", ["other"]),
                           ("incomplete_ids", [verified.SMOKE]), ("schema_version", 1)):
            row = self.sample()
            row[key] = value
            self.assertEqual(report_verdict(row, verified.SMOKE), "UNKNOWN")

    def test_missing_fields(self):
        row = self.sample()
        for key in row:
            self.assertEqual(report_verdict({k: v for k, v in row.items() if k != key}, verified.SMOKE), "UNKNOWN")

    def test_prediction_binding(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.jsonl"
            row = {"instance_id": verified.SMOKE, "model_name_or_path": "fixture", "model_patch": "patch"}
            path.write_text(json.dumps(row) + "\n")
            self.assertEqual(prediction(path, verified.SMOKE, "fixture")[1], row)
            with self.assertRaises(ValueError):
                prediction(path, verified.SMOKE, "other")
            row["model_patch"] = ""
            path.write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                prediction(path, verified.SMOKE, "fixture")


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
    manifest = verified.load_lock(state)
    run_dir = state / "runs" / ("ec04-correctness-" + uuid.uuid4().hex)
    run_dir.mkdir(mode=0o700)
    receipt = {"kind": "correctness_verifier", "run_id": run_dir.name,
               "status": "FAIL_OR_UNKNOWN", "model_requests": 0,
               "instance_id": manifest["instance_id"], "dataset_revision": verified.REVISION,
               "source_sha256": verified.sha(Path(__file__))}
    try:
        receipt["historical_pairs"] = [verify_pair(state, manifest, pair) for pair in PAIRS]
        print(json.dumps({"kind": "historical_binding", "pairs": receipt["historical_pairs"]}, indent=2), flush=True)
        receipt["negative_control"] = negative_control(state, manifest, run_dir)
        if receipt["negative_control"]["status"] == "PASS":
            receipt["status"] = "PASS"
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("EC-04 blocked:", str(exc), file=sys.stderr)
    finally:
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
