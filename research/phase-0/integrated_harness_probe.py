"""EC-06a integrated local fixture. No live credentials or model calls."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

import execution_control as ec
import execution_control_probe as control
import context_projection as cp
import context_projection_probe as context
import tool_recovery_probe as recovery
import model_routing as routing
import model_routing_probe as route
import correctness_verifier as correctness
import repository_pilot as pilot
import repository_live as live
import swebench_verified as verified

MODEL = route.CODE
LIMITS = (6, 5)


class IntegratedFixture:
    def __init__(self, projected):
        self.projected = projected
        self.step = 0
        self.lock = threading.Lock()
        self.rows = []
        self.error_seen = False
        self.duplicate_seen = False
        self.marker_seen = False

    def __call__(self, original):
        with self.lock:
            step = self.step
            raw = cp.encoded(original)
            candidate, stats = cp.project(original)
            body = candidate if self.projected else original
            if cp.encoded(original) != raw:
                raise ValueError("preflight fixture mismatch")
            feedback = [m for m in body["messages"] if m["role"] == "tool"]
            full = [m for m in original["messages"] if m["role"] == "tool"]
            if (step > 5 or body["model"] != MODEL or len(feedback) != step
                    or [m.get("tool_call_id") for m in feedback] !=
                    ["ec02_call_" + str(i) for i in range(step)]):
                raise ValueError("preflight fixture mismatch")
            if step >= 1:
                error = json.dumps(feedback[0])
                if (feedback[0] != full[0] or "File not found" not in error
                        or Path(recovery.MISSING).name not in error):
                    raise ValueError("preflight fixture mismatch")
                self.error_seen = True
            if step >= 3:
                first, second = cp.text_content(full[1]), cp.text_content(full[2])
                if not isinstance(first, str) or first != second or not cp.READ_HEADER.match(first):
                    raise ValueError("preflight fixture mismatch")
                expected = cp.reference("ec02_call_1", first) if self.projected else second
                if cp.text_content(feedback[1]) != first or cp.text_content(feedback[2]) != expected:
                    raise ValueError("preflight fixture mismatch")
                self.duplicate_seen = True
            if step == 5:
                if pilot.MARKER_TEXT not in json.dumps(feedback[-1]):
                    raise ValueError("preflight fixture mismatch")
                self.marker_seen = True
            actions = [
                ("read", {"path": recovery.MISSING}),
                ("read", context.READ),
                ("read", context.READ),
                ("shell", {"command": "python bin/test sympy/core/tests/test_basic.py && printf 'SOFIE_NATIVE_SHELL_OK\\n' > .sofie-native-preflight.txt", "timeout": 120000}),
                ("read", {"path": pilot.MARKER}),
                (None, None),
            ]
            tool, args = actions[step]
            if tool and (tool not in {t["function"]["name"] for t in body.get("tools", [])}
                    or recovery.diagnostic(tool, args)["reason"] != "NO_KNOWN_POLICY_VIOLATION"):
                raise ValueError("preflight tool missing")
            self.rows.append({"request": step + 1, "original_bytes": len(raw),
                              "fixture_bytes": len(cp.encoded(body)),
                              "eligible_duplicate_count": stats["duplicates"]})
            self.step += 1
            return recovery.fixture_response(body, step, tool, args)


def patch_verified(path, proof):
    data = correctness.bounded_read(path, 1_000_000)
    return (correctness.sha_bytes(data) == proof["patch_sha256"] == correctness.MARKER_HASH)


def admitted(limit):
    policy = route.task(pinned=MODEL, request_budget=limit)
    return routing.FixtureAllocator(route.profiles()).admit("integrated-task", policy)


class Tests(unittest.TestCase):
    def test_fixed_model_and_budget(self):
        for limit in LIMITS:
            decision = admitted(limit)
            self.assertEqual(decision["selected"], MODEL)
            self.assertEqual(decision["reserved_requests"], limit)

    def test_evidence_preservation(self):
        fixture = IntegratedFixture(True)
        body = context.body_for({"role": "user", "content": "fixture"})
        body["tools"] = [{"function": {"name": name}} for name in ("read", "shell")]
        fixture(body)
        body["messages"] += [context.assistant("ec02_call_0", args={"path": recovery.MISSING}),
                            context.result("ec02_call_0", "File not found: " + recovery.MISSING)]
        fixture(body)
        body["messages"] += [context.assistant("ec02_call_1"), context.result("ec02_call_1")]
        fixture(body)
        body["messages"] += [context.assistant("ec02_call_2"), context.result("ec02_call_2")]
        fixture(body)
        self.assertTrue(fixture.error_seen and fixture.duplicate_seen)
        self.assertGreater(fixture.rows[-1]["original_bytes"], fixture.rows[-1]["fixture_bytes"])

    def test_reject_fabricated_feedback(self):
        fixture = IntegratedFixture(False)
        body = context.body_for({"role": "user", "content": "fixture"})
        body["tools"] = [{"function": {"name": "read"}}]
        fixture(body)
        body["messages"] += [context.assistant("ec02_call_0", args={"path": recovery.MISSING}),
                            context.result("ec02_call_0", "unexpected success")]
        with self.assertRaises(ValueError):
            fixture(body)

    def test_wrong_patch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "patch"
            path.write_bytes(b"not the marker")
            self.assertFalse(patch_verified(path, {"patch_sha256": correctness.MARKER_HASH}))

    def test_execution_not_correctness(self):
        self.assertEqual(ec.execution_and_correctness("BUDGET_STOPPED")["correctness_status"], "UNKNOWN")


def run(state, image, proof, projected, limit):
    run_id = "integrated-mock-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    decision = admitted(limit)
    if decision["selected"] != MODEL or decision["reserved_requests"] != limit:
        raise RuntimeError("unexpected route")
    budget = ec.Controller(limit)
    fixture = IntegratedFixture(projected)
    receipt = {"kind": "integrated_harness_probe", "run_id": run_id,
               "image_id": image["image_id"], "actual_upstream_attempts": 0,
               "route": decision, "projection": projected, "max_requests": limit,
               "status": "FAIL_OR_UNKNOWN"}
    started = time.monotonic()
    process = None
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-integrated-") as tmp:
            directory = Path(tmp)
            verified.write_json(directory / "input.json", {"mode": "preflight",
                "prompt": "Exercise the integrated fixture: recover from a missing read, read one page twice, run existing tests, create and read the harmless marker."})
            sock = directory / "api.sock"
            with control.ControlledRelay(str(sock), decision["selected"], budget, fixture) as relay:
                os.chmod(sock, 0o600)
                server = threading.Thread(target=relay.serve_forever, daemon=True)
                server.start()
                try:
                    subprocess.run(["docker", "create", "--name", name, *pilot.flags(),
                        "--mount", "type=bind,source=" + str(directory) + ",target=/relay,readonly",
                        image["image_id"], *pilot.container_command("agent", MODEL)],
                        check=True, stdout=subprocess.DEVNULL, timeout=30)
                    pilot.assert_container(name, directory)
                    process = subprocess.Popen(["docker", "start", "-a", name])
                    deadline = time.monotonic() + 300
                    while process.poll() is None:
                        if budget.stop_requested.wait(0.02) or time.monotonic() >= deadline:
                            receipt["supervisor_stop"] = ("budget" if budget.stop_requested.is_set() else "timeout")
                            subprocess.run(["docker", "stop", "-t", "2", name], check=True,
                                           stdout=subprocess.DEVNULL, timeout=20)
                            break
                    receipt["sdk_exit"] = process.wait(timeout=30)
                finally:
                    relay.shutdown()
                    server.join(timeout=5)
            if pilot.output(["docker", "inspect", "--format", "{{.State.Running}}", name], timeout=30) != "false":
                raise RuntimeError("worker still running")
            receipt.update(pilot.worker_diagnostics(name))
            patch = pilot.collect(name, image["image_id"], run_dir)
            target = run_dir / "candidate.patch"
            target.write_text(patch, encoding="utf-8")
            receipt["patch_sha256"] = verified.sha(target)
            receipt["marker_patch_verified"] = patch_verified(target, proof)
            summary = budget.snapshot()
            sdk = receipt.get("sdk_summary", {})
            if limit == 6:
                execution = "COMPLETED" if receipt["sdk_exit"] == 0 else "FAILED"
                expected = (execution == "COMPLETED" and not receipt.get("supervisor_stop")
                            and sdk.get("status") == "COMPLETED" and sdk.get("toolCalls") == 5
                            and sdk.get("toolFailures") == 1 and summary["denied"] == 0
                            and fixture.marker_seen)
            else:
                execution = "BUDGET_STOPPED" if receipt.get("supervisor_stop") == "budget" else "FAILED"
                expected = (execution == "BUDGET_STOPPED" and summary["denied"] == 1
                            and summary["stop_reason"] == "REQUEST_BUDGET_EXHAUSTED")
            receipt.update(ec.execution_and_correctness(execution))
            if (expected and summary["attempts"] == summary["accepted"] == fixture.step == limit
                    and summary["in_flight"] == 0 and fixture.error_seen and fixture.duplicate_seen
                    and receipt["marker_patch_verified"]
                    and receipt.get("container_check", {}).get("status") == "PASS"):
                receipt["status"] = "PASS"
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Integrated probe blocked:", type(exc).__name__, file=sys.stderr)
    finally:
        removed = subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, check=False, timeout=30)
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        receipt["container_removed"] = removed.returncode == 0
        if not receipt["container_removed"]:
            receipt["status"] = "FAIL_OR_UNKNOWN"
        receipt["control"] = budget.snapshot()
        receipt["error_feedback_seen"] = fixture.error_seen
        receipt["duplicate_feedback_seen"] = fixture.duplicate_seen
        receipt["marker_feedback_seen"] = fixture.marker_seen
        receipt["request_bytes"] = fixture.rows
        receipt["original_bytes"] = sum(r["original_bytes"] for r in fixture.rows)
        receipt["fixture_bytes"] = sum(r["fixture_bytes"] for r in fixture.rows)
        receipt["saved_bytes"] = receipt["original_bytes"] - receipt["fixture_bytes"]
        receipt["source_hashes"] = {Path(m.__file__).name: verified.sha(Path(m.__file__)) for m in
                                    (ec, control, cp, context, recovery, routing, route, correctness)}
        receipt["source_hashes"][Path(__file__).name] = verified.sha(Path(__file__))
        receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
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
    manifest, task = pilot.load_task(state)
    proof = json.loads((state / "repository-preflight.json").read_text())
    detail = json.loads((state / "repository-source-detail.json").read_text())
    image = live.validate_binding(proof, detail, manifest, task)
    if (pilot.inspect_image(manifest["official_image"])["Id"] != live.OFFICIAL_IMAGE
            or pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("immutable image identity changed")
    live.check_tracked_worktree(image["image_id"], image["uid"], image["gid"])
    results = [run(state, image, proof, projected, limit)
               for projected, limit in ((False, 6), (True, 6), (True, 5))]
    passed = (all(r["status"] == "PASS" for r in results)
              and results[0]["saved_bytes"] == 0
              and all(r["saved_bytes"] > 0 for r in results[1:])
              and all(r.get("patch_sha256") == proof["patch_sha256"] for r in results))
    print(json.dumps({"kind": "integrated_harness_summary", "status": "PASS" if passed else "FAIL_OR_UNKNOWN",
                      "actual_upstream_attempts": 0,
                      "runs": [{k: r.get(k) for k in ("run_id", "status", "projection", "max_requests",
                               "execution_status", "correctness_status", "original_bytes", "saved_bytes",
                               "marker_patch_verified")} for r in results]}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
