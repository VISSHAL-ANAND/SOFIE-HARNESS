"""EC-02: offline policy diagnostics and native tool-error feedback recovery.

Uses deterministic local responses only; no live model inference.
"""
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
import repository_pilot as pilot
import repository_live as live
import swebench_verified as verified

MISSING = "/testbed/.sofie-recovery-intentionally-missing-ec02.txt"
MODEL = "sofie-code-0"


def diagnostic(tool, args):
    """Fixed labels only. Explanatory layer; never grants permission."""
    if not isinstance(tool, str) or tool not in pilot.TOOLS:
        return {"tool": "unknown", "reason": "UNAPPROVED_TOOL"}
    reason = "NO_KNOWN_POLICY_VIOLATION"
    if not isinstance(args, dict):
        reason = "ARGUMENT_NOT_OBJECT"
    elif any(field in args and not pilot.path_ok(args[field]) for field in ("path", "workdir")):
        reason = "UNAPPROVED_PATH"
    elif tool in {"read", "edit", "write"} and not pilot.path_ok(args.get("path")):
        reason = "MISSING_OR_INVALID_PATH"
    elif tool == "shell":
        if not isinstance(args.get("command"), str) or not args["command"].strip():
            reason = "MISSING_COMMAND"
        elif args.get("background", False) is not False:
            reason = "BACKGROUND_FORBIDDEN"
        elif type(args.get("timeout", 120000)) is not int or not 0 < args.get("timeout", 120000) <= 120000:
            reason = "INVALID_TIMEOUT"
    return {"tool": tool, "reason": reason}


def fixture_response(body, step, tool=None, args=None):
    message = {"role": "assistant", "content": "RECOVERY_FIXTURE_DONE"}
    finish = "stop"
    if tool is not None:
        call = {"id": "ec02_call_" + str(step), "type": "function",
                "function": {"name": tool, "arguments": json.dumps(args)}}
        if body["stream"]:
            call["index"] = 0
        message = {"role": "assistant", "content": None, "tool_calls": [call]}
        finish = "tool_calls"
    base = {"id": "ec02_" + str(step), "model": MODEL, "created": 1}
    if body["stream"]:
        chunks = [{**base, "object": "chat.completion.chunk", "choices": [
            {"index": 0, "delta": message, "finish_reason": None}]},
            {**base, "object": "chat.completion.chunk", "choices": [
            {"index": 0, "delta": {}, "finish_reason": finish}]}]
        return (b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks)
                + b"data: [DONE]\n\n"), "text/event-stream", 200
    return json.dumps({**base, "object": "chat.completion", "choices": [
        {"index": 0, "message": message, "finish_reason": finish}]}).encode(), "application/json", 200


class RecoveryFixture:
    def __init__(self):
        self.lock = threading.Lock()
        self.step = 0
        self.missing_feedback = False
        self.marker_feedback = False

    def __call__(self, body):
        with self.lock:
            step = self.step
            feedback = [m for m in body["messages"] if m["role"] == "tool"]
            if step > 3 or len(feedback) != step or body["model"] != MODEL:
                raise ValueError("preflight fixture mismatch")
            # Check tool-call identity and the actual native missing-file error
            # before issuing the next action. Do not persist raw tool content.
            if step == 1:
                text = json.dumps(feedback[-1], ensure_ascii=False)
                if (feedback[-1].get("tool_call_id") != "ec02_call_0"
                        or "File not found" not in text or Path(MISSING).name not in text):
                    raise ValueError("preflight fixture mismatch")
                self.missing_feedback = True
            if step == 3:
                if (feedback[-1].get("tool_call_id") != "ec02_call_2"
                        or pilot.MARKER_TEXT not in json.dumps(feedback[-1])):
                    raise ValueError("preflight fixture mismatch")
                self.marker_feedback = True
            actions = [
                ("read", {"path": MISSING}),
                ("shell", {"command": "python bin/test sympy/core/tests/test_basic.py && printf 'SOFIE_NATIVE_SHELL_OK\\n' > .sofie-native-preflight.txt", "timeout": 120000}),
                ("read", {"path": pilot.MARKER}),
                (None, None),
            ]
            tool, args = actions[step]
            if tool and tool not in {t["function"]["name"] for t in body.get("tools", [])}:
                raise ValueError("preflight tool missing")
            self.step += 1
            return fixture_response(body, step, tool, args)


class Tests(unittest.TestCase):
    def test_policy_labels(self):
        cases = [
            ("shell", {"command": "pwd", "background": True}, "BACKGROUND_FORBIDDEN"),
            ("shell", {"command": "pwd", "timeout": 120001}, "INVALID_TIMEOUT"),
            ("shell", {"command": "pwd", "timeout": True}, "INVALID_TIMEOUT"),
            ("shell", {"command": ""}, "MISSING_COMMAND"),
            ("read", {"path": "/etc/private"}, "UNAPPROVED_PATH"),
            ("write", {}, "MISSING_OR_INVALID_PATH"),
            ("read", [], "ARGUMENT_NOT_OBJECT"),
            ("untrusted", {}, "UNAPPROVED_TOOL"),
        ]
        for tool, args, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(diagnostic(tool, args)["reason"], reason)
                raw = fixture_response({"stream": False}, 0, tool, args)[0]
                with self.assertRaises(ValueError):
                    pilot.validate_response(raw, False)

    def test_no_argument_leak(self):
        result = diagnostic("read", {"path": "/private-secret"})
        self.assertNotIn("private-secret", json.dumps(result))

    def test_approved_actions_still_checked(self):
        for tool, args in (("read", {"path": MISSING}),
                           ("shell", {"command": "pwd", "timeout": 1000})):
            self.assertEqual(diagnostic(tool, args)["reason"], "NO_KNOWN_POLICY_VIOLATION")
            for stream in (False, True):
                pilot.validate_response(fixture_response({"stream": stream}, 0, tool, args)[0], stream)

    def test_recovery_requires_error_feedback(self):
        fixture = RecoveryFixture()
        body = {"model": MODEL, "stream": True, "messages": [{"role": "user", "content": "test"}],
                "tools": [{"function": {"name": n}} for n in ("read", "shell")]}
        fixture(body)
        body["messages"].append({"role": "tool", "tool_call_id": "wrong", "content": "File not found: " + MISSING})
        with self.assertRaises(ValueError):
            fixture(body)
        body["messages"][-1]["tool_call_id"] = "ec02_call_0"
        fixture(body)
        self.assertTrue(fixture.missing_feedback)

    def test_fixture_final_requires_marker(self):
        fixture = RecoveryFixture()
        fixture.step = 3
        body = {"model": MODEL, "stream": False, "messages": [
            {"role": "tool"}, {"role": "tool"}, {"role": "tool", "tool_call_id": "ec02_call_2", "content": "wrong"}]}
        with self.assertRaises(ValueError):
            fixture(body)
        body["messages"][-1]["content"] = pilot.MARKER_TEXT
        fixture(body)
        self.assertTrue(fixture.marker_feedback)


def run(state, image, proof):
    run_id = "tool-recovery-mock-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    budget = ec.Controller(4)
    fixture = RecoveryFixture()
    receipt = {"kind": "tool_recovery_probe", "run_id": run_id,
               "image_id": image["image_id"], "actual_upstream_attempts": 0,
               "status": "FAIL_OR_UNKNOWN"}
    started = time.monotonic()
    process = None
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-recovery-") as tmp:
            directory = Path(tmp)
            verified.write_json(directory / "input.json", {"mode": "preflight",
                "prompt": "Exercise the deterministic recovery fixture. Read a deliberately absent file, then create and read the harmless marker."})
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
            receipt["missing_file_feedback_seen"] = fixture.missing_feedback
            receipt["recovered_marker_feedback_seen"] = fixture.marker_feedback
            receipt["same_marker_patch"] = receipt["patch_sha256"] == proof["patch_sha256"]
            if (receipt["sdk_exit"] == 0 and not receipt.get("forced_stop") and
                    receipt.get("container_check", {}).get("status") == "PASS" and
                    sdk.get("status") == "COMPLETED" and sdk.get("toolCalls") == 3 and
                    sdk.get("toolFailures") == 1 and summary["attempts"] == 4 and
                    summary["accepted"] == 4 and summary["denied"] == 0 and
                    summary["in_flight"] == 0 and fixture.step == 4 and
                    fixture.missing_feedback and fixture.marker_feedback and receipt["same_marker_patch"]):
                receipt["status"] = "PASS"
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Recovery probe blocked:", type(exc).__name__, file=sys.stderr)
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
        receipt["source_hashes"] = {p.name: verified.sha(p) for p in
                                   (Path(__file__), Path(ec.__file__), Path(control.__file__))}
        receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return 0 if receipt["status"] == "PASS" else 1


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
    return run(state, image, proof)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
