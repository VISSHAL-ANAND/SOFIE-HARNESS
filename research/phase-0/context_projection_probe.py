"""EC-03: paired, credential-free native SDK duplicate-read experiment."""
import argparse
import copy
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

import context_projection as cp
import execution_control as ec
import execution_control_probe as control
import repository_pilot as pilot
import repository_live as live
import swebench_verified as verified
from tool_recovery_probe import fixture_response, MODEL

READ = {"path": "/testbed/sympy/core/basic.py", "offset": 1, "limit": 60}
TEXT = "Read file /testbed/example.py, lines 1-2\n1: " + "x" * 800 + "\n2: end"


def assistant(ident, tool="read", args=None):
    return {"role": "assistant", "tool_calls": [{"id": ident, "type": "function",
            "function": {"name": tool, "arguments": json.dumps(READ if args is None else args)}}]}


def result(ident, text=TEXT):
    return {"role": "tool", "tool_call_id": ident, "content": text}


def body_for(*messages):
    return {"model": MODEL, "messages": list(messages), "stream": True}


class ContextFixture:
    def __init__(self, enabled):
        self.enabled = enabled
        self.step = 0
        self.rows = []
        self.lock = threading.Lock()
        self.exact_duplicate_seen = False
        self.marker_feedback = False

    def __call__(self, original):
        with self.lock:
            step = self.step
            raw = cp.encoded(original)
            projected, stats = cp.project(original)
            body = projected if self.enabled else original
            actual_size = len(cp.encoded(body))
            self.rows.append({"request": step + 1, "original_bytes": len(raw),
                              "transmitted_fixture_bytes": actual_size,
                              "potential_duplicates": stats["duplicates"],
                              "potential_saved_bytes": stats["saved_bytes"]})
            if cp.encoded(original) != raw:
                raise ValueError("preflight fixture mismatch")
            feedback = [m for m in body["messages"] if m["role"] == "tool"]
            if body["model"] != MODEL or step > 4 or len(feedback) != step:
                raise ValueError("preflight fixture mismatch")
            if step >= 2:
                original_feedback = [m for m in original["messages"] if m["role"] == "tool"]
                first = cp.text_content(original_feedback[0])
                second = cp.text_content(original_feedback[1])
                if (not isinstance(first, str) or first != second or
                        not cp.READ_HEADER.match(first) or
                        original_feedback[0].get("tool_call_id") != "ec02_call_0" or
                        original_feedback[1].get("tool_call_id") != "ec02_call_1"):
                    raise ValueError("preflight fixture mismatch")
                self.exact_duplicate_seen = True
                expected = cp.reference("ec02_call_0", first) if self.enabled else second
                if (cp.text_content(feedback[0]) != first or cp.text_content(feedback[1]) != expected
                        or feedback[1].get("tool_call_id") != "ec02_call_1"):
                    raise ValueError("preflight fixture mismatch")
            if step == 4:
                if (feedback[-1].get("tool_call_id") != "ec02_call_3" or
                        pilot.MARKER_TEXT not in json.dumps(feedback[-1])):
                    raise ValueError("preflight fixture mismatch")
                self.marker_feedback = True
            actions = [
                ("read", READ), ("read", READ),
                ("shell", {"command": "python bin/test sympy/core/tests/test_basic.py && printf 'SOFIE_NATIVE_SHELL_OK\\n' > .sofie-native-preflight.txt", "timeout": 120000}),
                ("read", {"path": pilot.MARKER}), (None, None)]
            tool, args = actions[step]
            if tool and tool not in {t["function"]["name"] for t in body.get("tools", [])}:
                raise ValueError("preflight tool missing")
            self.step += 1
            return fixture_response(body, step, tool, args)


class Tests(unittest.TestCase):
    def test_exact_duplicate(self):
        original = body_for({"role": "user", "content": "keep instructions"},
                            assistant("a"), result("a"), assistant("b"), result("b"))
        saved = copy.deepcopy(original)
        projected, stats = cp.project(original)
        self.assertEqual(original, saved)
        self.assertEqual(projected["messages"][:-1], original["messages"][:-1])
        self.assertEqual(projected["messages"][-1]["tool_call_id"], "b")
        self.assertEqual(projected["messages"][-1]["content"], cp.reference("a", TEXT))
        self.assertEqual(stats["duplicates"], 1)
        self.assertGreater(stats["saved_bytes"], 0)

    def test_distinct_arguments_or_content(self):
        for last in (result("b", TEXT + " changed"), result("b")):
            args = READ if last["content"] != TEXT else {**READ, "offset": 2}
            original = body_for(assistant("a"), result("a"), assistant("b", args=args), last)
            self.assertEqual(cp.project(original)[0], original)

    def test_mutation_barrier(self):
        for tool in ("shell", "edit", "write"):
            original = body_for(assistant("a"), result("a"), assistant("x", tool, {}),
                                result("x", "done"), assistant("b"), result("b"))
            self.assertEqual(cp.project(original)[0], original)

    def test_instruction_barrier(self):
        for role in ("system", "developer", "user"):
            original = body_for(assistant("a"), result("a"), {"role": role, "content": "new"},
                                assistant("b"), result("b"))
            self.assertEqual(cp.project(original)[0], original)

    def test_errors_small_media_unchanged(self):
        for value in ("File not found: " + "x" * 800, "Read file x, lines 1-1\n1: x",
                      [{"type": "image_url", "image_url": {"url": "data:fixture"}}]):
            original = body_for(assistant("a"), result("a", value),
                                assistant("b"), result("b", value))
            self.assertEqual(cp.project(original)[0], original)

    def test_invalid_identity_fails_closed(self):
        for messages in ((assistant("a"), result("wrong")),
                         (assistant("a"), result("a"), assistant("a"), result("a")),
                         (assistant("a"), result("a"), assistant("b"))):
            original = body_for(*messages)
            self.assertEqual(cp.project(original)[0], original)

    def test_text_part_shape_and_anchor(self):
        value = [{"type": "text", "text": TEXT}]
        original = body_for(assistant("a"), result("a", value),
                            assistant("b"), result("b", value),
                            assistant("c"), result("c", value))
        projected, stats = cp.project(original)
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual(cp.text_content(projected["messages"][1]), TEXT)
        for index in (3, 5):
            self.assertEqual(cp.text_content(projected["messages"][index]), cp.reference("a", TEXT))

    def test_mixed_batch_no_projection(self):
        mixed = assistant("b")
        mixed["tool_calls"].extend(assistant("x", "shell", {})["tool_calls"])
        original = body_for(assistant("a"), result("a"), mixed, result("b"), result("x", "done"))
        self.assertEqual(cp.project(original)[0], original)


def run(state, image, proof, enabled):
    run_id = "context-mock-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    budget = ec.Controller(5)
    fixture = ContextFixture(enabled)
    receipt = {"kind": "context_projection_probe", "run_id": run_id,
               "mode": "projected" if enabled else "original",
               "image_id": image["image_id"], "actual_upstream_attempts": 0,
               "status": "FAIL_OR_UNKNOWN"}
    started = time.monotonic()
    process = None
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-context-") as tmp:
            directory = Path(tmp)
            verified.write_json(directory / "input.json", {"mode": "preflight",
                "prompt": "Read the same file page twice, run the existing test and create and read the harmless marker."})
            sock = directory / "api.sock"
            with control.ControlledRelay(str(sock), MODEL, budget, fixture) as relay:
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
                            receipt["forced_stop"] = True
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
            summary = budget.snapshot()
            sdk = receipt.get("sdk_summary", {})
            receipt["exact_duplicate_seen"] = fixture.exact_duplicate_seen
            receipt["marker_feedback_seen"] = fixture.marker_feedback
            receipt["same_marker_patch"] = receipt["patch_sha256"] == proof["patch_sha256"]
            if (receipt["sdk_exit"] == 0 and not receipt.get("forced_stop") and
                    receipt.get("container_check", {}).get("status") == "PASS" and
                    sdk.get("status") == "COMPLETED" and sdk.get("toolCalls") == 4 and
                    sdk.get("toolFailures") == 0 and summary["attempts"] == 5 and
                    summary["accepted"] == 5 and summary["denied"] == 0 and
                    summary["in_flight"] == 0 and fixture.step == 5 and
                    fixture.exact_duplicate_seen and fixture.marker_feedback and receipt["same_marker_patch"]):
                receipt["status"] = "PASS"
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Context probe blocked:", type(exc).__name__, file=sys.stderr)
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
        receipt["request_bytes"] = fixture.rows
        receipt["original_bytes"] = sum(r["original_bytes"] for r in fixture.rows)
        receipt["transmitted_fixture_bytes"] = sum(r["transmitted_fixture_bytes"] for r in fixture.rows)
        receipt["saved_bytes"] = receipt["original_bytes"] - receipt["transmitted_fixture_bytes"]
        receipt["source_hashes"] = {p.name: verified.sha(p) for p in
                                   (Path(__file__), Path(cp.__file__), Path(ec.__file__), Path(control.__file__))}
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
    manifest, task = pilot.load_task(state)
    proof = json.loads((state / "repository-preflight.json").read_text())
    detail = json.loads((state / "repository-source-detail.json").read_text())
    image = live.validate_binding(proof, detail, manifest, task)
    if (pilot.inspect_image(manifest["official_image"])["Id"] != live.OFFICIAL_IMAGE or
            pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("immutable image identity changed")
    live.check_tracked_worktree(image["image_id"], image["uid"], image["gid"])
    baseline, projected = [run(state, image, proof, enabled) for enabled in (False, True)]
    passed = (baseline["status"] == projected["status"] == "PASS" and
              baseline["saved_bytes"] == 0 and projected["saved_bytes"] > 0 and
              baseline["patch_sha256"] == projected["patch_sha256"] == proof["patch_sha256"])
    summary = {"kind": "context_projection_summary", "status": "PASS" if passed else "FAIL_OR_UNKNOWN",
               "original_run": baseline["run_id"], "projected_run": projected["run_id"],
               "original_mode_status": baseline["status"], "projected_mode_status": projected["status"],
               "projected_run_original_bytes": projected["original_bytes"],
               "projected_run_fixture_bytes": projected["transmitted_fixture_bytes"],
               "projected_run_saved_bytes": projected["saved_bytes"],
               "same_marker_patch": baseline.get("patch_sha256") == projected.get("patch_sha256") == proof["patch_sha256"],
               "actual_upstream_attempts": 0}
    if projected["original_bytes"]:
        summary["projected_run_saved_percent"] = round(100 * projected["saved_bytes"] / projected["original_bytes"], 2)
    print(json.dumps(summary, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
