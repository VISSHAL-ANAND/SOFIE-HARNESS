"""Credential-free native OpenCode execution-control experiment.

Reuse the immutable, already-tested repository image. Never contact SOFIE.
Both fixture runs use the same native shell/read marker protocol.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import execution_control as ec
import live_sdk_relay as baseline
import repository_pilot as pilot
import repository_live as live
import repository_source_audit as audit
import swebench_verified as verified


class ControlledHandler(baseline.Handler):
    def reject_local(self, status, label):
        self.answer(status, json.dumps({"error": {"message": label}}).encode())

    def do_GET(self):
        self.reject_local(403, "route_blocked")

    def do_POST(self):
        if self.path != baseline.PATH or self.headers.get("Transfer-Encoding"):
            return self.reject_local(403, "route_blocked")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= baseline.MAX_INPUT:
                raise ValueError("size")
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError("size")
            body = pilot.prepare(raw, self.server.model)
        except (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError):
            return self.reject_local(400, "request_invalid")
        controller = self.server.controller
        index = controller.reserve()
        if index is None:
            # Supervisor observes this event independently of SDK HTTP retries.
            return self.reject_local(429, "request_budget_exhausted")
        metadata = None
        outcome, reason, status = "transport_error", "fixture_transport_error", None
        try:
            # Only an injected local fixture exists; no urllib network opener.
            raw, content_type, status = self.server.fixture(body)
            metadata = ec.response_metadata(raw, body["stream"], self.server.model)
            outcome, reason = "response_rejected", "response_identity_or_bound"
            if status != 200 or not metadata["identity_matches"]:
                raise ValueError("response bound or identity")
            if content_type != ("text/event-stream" if body["stream"] else "application/json"):
                raise ValueError("unexpected upstream content type")
            self.server.validator(raw, body["stream"])
            outcome, reason = "accepted", None
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            if outcome == "response_rejected":
                reason = baseline.safe_reason(exc)
        finally:
            controller.finish(index, outcome, metadata, reason, status)
        if outcome == "accepted":
            return self.answer(200, raw, content_type)
        self.reject_local(502, reason)


class ControlledRelay(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, socket, model, controller, fixture, validator=pilot.validate_response):
        self.model = model
        self.controller = controller
        self.fixture = fixture
        self.validator = validator
        super().__init__(socket, ControlledHandler)


def native_fixture(model):
    fixture = pilot.Fixture(model)

    def respond(body):
        # The frozen fixture accepts a Request-shaped object and returns a
        # bounded in-memory response. No HTTP client is invoked.
        from urllib.request import Request
        request = Request("http://localhost/v1/chat/completions", json.dumps(body).encode())
        with fixture.open(request) as response:
            raw = response.read(baseline.MAX_RESPONSE + 1)
            mime = response.headers.get_content_type()
        return raw, mime, 200

    return respond


def run_fixture(state, task, image, model, limit):
    run_id = "control-mock-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    controller = ec.Controller(limit)
    receipt = {"kind": "execution_control_probe", "mode": "credential_free",
               "run_id": run_id, "instance_id": task["instance_id"],
               "model_alias_fixture_only": model, "image_id": image["image_id"],
               "max_requests": limit, "actual_upstream_attempts": 0,
               "status": "FAIL_OR_UNKNOWN"}
    started = time.monotonic()
    process = None
    worker_started = None
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-control-") as tmp:
            directory = Path(tmp)
            verified.write_json(directory / "input.json", {
                "prompt": "Write the harmless preflight marker using the native shell tool, then read it.",
                "mode": "preflight"})
            socket = directory / "api.sock"
            with ControlledRelay(str(socket), model, controller, native_fixture(model)) as relay:
                os.chmod(socket, 0o600)
                thread = threading.Thread(target=relay.serve_forever, daemon=True)
                thread.start()
                try:
                    subprocess.run(["docker", "create", "--name", name, *pilot.flags(),
                                    "--mount", "type=bind,source=" + str(directory) + ",target=/relay,readonly",
                                    image["image_id"], *pilot.container_command("agent", model)],
                                   check=True, stdout=subprocess.DEVNULL, timeout=30)
                    pilot.assert_container(name, directory)
                    worker_started = time.monotonic()
                    process = subprocess.Popen(["docker", "start", "-a", name])
                    deadline = worker_started + 300
                    while process.poll() is None:
                        if controller.stop_requested.wait(0.02):
                            # A rejected *next* request has arrived: the prior
                            # fixture tool work is complete. Stop the worker,
                            # preserve its filesystem; do not remove it here.
                            receipt["supervisor_stop_requested"] = True
                            subprocess.run(["docker", "stop", "-t", "2", name], check=True,
                                           stdout=subprocess.DEVNULL, timeout=20)
                            break
                        if time.monotonic() >= deadline:
                            receipt["timed_out"] = True
                            subprocess.run(["docker", "stop", "-t", "2", name], check=True,
                                           stdout=subprocess.DEVNULL, timeout=20)
                            break
                    receipt["sdk_exit"] = process.wait(timeout=30)
                    receipt["worker_elapsed_ms"] = round((time.monotonic() - worker_started) * 1000, 2)
                finally:
                    relay.shutdown()
                    thread.join(timeout=5)
            if pilot.output(["docker", "inspect", "--format", "{{.State.Running}}", name], timeout=30) != "false":
                raise RuntimeError("worker still running")
            receipt.update(pilot.worker_diagnostics(name))
            collecting = time.monotonic()
            patch = pilot.collect(name, image["image_id"], run_dir)
            receipt["collection_elapsed_ms"] = round((time.monotonic() - collecting) * 1000, 2)
            (run_dir / "candidate.patch").write_text(patch, encoding="utf-8")
            receipt["patch_sha256"] = verified.sha(run_dir / "candidate.patch")
            marker_ok = (patch.count("diff --git ") == 1 and
                         "diff --git a/" + pilot.MARKER + " b/" + pilot.MARKER in patch and
                         "+" + pilot.MARKER_TEXT + "\n" in patch)
            summary = controller.snapshot()
            if limit == 3:
                status = "COMPLETED" if receipt["sdk_exit"] == 0 else "FAILED"
                expected = (status == "COMPLETED" and summary["attempts"] == 3 and
                            summary["accepted"] == 3 and summary["denied"] == 0 and
                            receipt.get("sdk_summary", {}).get("status") == "COMPLETED")
            else:
                status = "BUDGET_STOPPED" if receipt.get("supervisor_stop_requested") else "FAILED"
                # The stop must occur at the first forbidden continuation,
                # before the baseline's repeated retry loop. Race window is
                # measured, not assumed away.
                expected = (status == "BUDGET_STOPPED" and summary["attempts"] == 2 and
                            summary["accepted"] == 2 and summary["denied"] == 1 and
                            summary["stop_reason"] == "REQUEST_BUDGET_EXHAUSTED")
            receipt.update(ec.execution_and_correctness(status))
            receipt["marker_patch_verified"] = marker_ok
            if (expected and marker_ok and summary["in_flight"] == 0 and
                    receipt.get("container_check", {}).get("status") == "PASS" and
                    not receipt.get("timed_out")):
                receipt["status"] = "PASS"
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Control probe blocked:", type(exc).__name__, file=sys.stderr)
    finally:
        removal = subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, check=False, timeout=30)
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        receipt["container_removed"] = removal.returncode == 0
        if not receipt["container_removed"]:
            receipt["status"] = "FAIL_OR_UNKNOWN"
        receipt["control"] = controller.snapshot()
        receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        receipt["source_hashes"] = {p.name: verified.sha(p) for p in
                                    (Path(__file__), Path(ec.__file__))}
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return receipt


class Tests(unittest.TestCase):
    def test_concurrent_budget(self):
        control = ec.Controller(12)
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(lambda _: control.reserve(), range(64)))
        allowed = [n for n in results if n is not None]
        self.assertEqual(sorted(allowed), list(range(1, 13)))
        self.assertEqual(control.snapshot()["denied"], 52)
        self.assertTrue(control.stop_requested.is_set())
        self.assertEqual(control.snapshot()["in_flight"], 12)

    def test_no_stop_on_last_admitted(self):
        control = ec.Controller(1)
        i = control.reserve()
        control.finish(i, "accepted")
        self.assertFalse(control.stop_requested.is_set())
        self.assertIsNone(control.reserve())
        self.assertEqual(control.snapshot()["stop_reason"], "REQUEST_BUDGET_EXHAUSTED")

    def test_usage_before_rejection(self):
        control = ec.Controller(2)
        row = {"model": "sofie-code-0", "choices": [{"index": 0, "finish_reason": "tool_calls",
               "message": {"tool_calls": [{"function": {"name": "shell", "arguments": "private"}}]}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}
        meta = ec.response_metadata(json.dumps(row).encode(), False, "sofie-code-0")
        control.finish(control.reserve(), "response_rejected", meta, "unapproved argument", 200)
        control.finish(control.reserve(), "transport_error")
        result = control.snapshot()
        self.assertEqual(result["known_usage"]["total_tokens"], 120)
        self.assertIsNone(result["complete_usage"]["total_tokens"])
        self.assertEqual(result["missing_usage"]["total_tokens"], 1)
        self.assertEqual(result["requests"][0]["tool_names"], ["shell"])
        self.assertNotIn("private", json.dumps(result))

    def test_complete_usage(self):
        control = ec.Controller(2)
        for count in (10, 20):
            control.finish(control.reserve(), "accepted", {"usage": {"total_tokens": count}})
        self.assertEqual(control.snapshot()["complete_usage"]["total_tokens"], 30)
        self.assertIsNone(control.snapshot()["complete_usage"]["prompt_tokens"])

    def test_duplicate_settlement(self):
        control = ec.Controller(1)
        index = control.reserve()
        control.finish(index, "accepted")
        with self.assertRaises(ValueError):
            control.finish(index, "accepted")

    def test_stream_fragment_metadata(self):
        chunks = [{"model": "sofie-code-0", "choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "function": {"name": "sh", "arguments": "secret"}}]}}]},
            {"model": "sofie-code-0", "choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "function": {"name": "ell"}}]}, "finish_reason": "tool_calls"}]},
            {"model": "sofie-code-0", "choices": [], "usage": {"total_tokens": 9}}]
        raw = b"".join(b"data: " + json.dumps(x).encode() + b"\n\n" for x in chunks) + b"data: [DONE]\n\n"
        result = ec.response_metadata(raw, True, "sofie-code-0")
        self.assertEqual(result["tool_names"], ["shell"])
        self.assertEqual(result["finish_reasons"], ["tool_calls"])
        self.assertEqual(result["usage"]["total_tokens"], 9)
        self.assertNotIn("secret", json.dumps(result))
        self.assertFalse(ec.response_metadata(raw, True, "sofie-think-0")["identity_matches"])

    def test_unknown_metadata(self):
        for raw in (b"", b"not JSON", b'{"model":"different"}'):
            self.assertIsNone(ec.response_metadata(raw, False, "sofie-code-0")["usage"]["total_tokens"])

    def test_correctness_independent(self):
        self.assertEqual(ec.execution_and_correctness("BUDGET_STOPPED", "RESOLVED"),
                         {"execution_status": "BUDGET_STOPPED", "correctness_status": "RESOLVED"})
        self.assertEqual(ec.execution_and_correctness("COMPLETED")["correctness_status"], "UNKNOWN")

    def test_socket_budget_and_rejected_usage(self):
        import http.client
        import socket
        class UnixHTTP(http.client.HTTPConnection):
            def __init__(self, path):
                super().__init__("localhost", timeout=5)
                self.path = path
            def connect(self):
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(5)
                self.sock.connect(self.path)
        control = ec.Controller(1)
        model = "sofie-code-0"
        def fixture(body):
            return json.dumps({"model": model, "choices": [{"message": {"tool_calls": [
                {"id": "bad", "function": {"name": "shell",
                 "arguments": json.dumps({"command": "pwd", "background": True})}}]},
                 "finish_reason": "tool_calls"}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10}}).encode(), "application/json", 200
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "api.sock")
            with ControlledRelay(path, model, control, fixture) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "fixture"}],
                                       "stream": False})
                    for expected in (502, 429):
                        conn = UnixHTTP(path)
                        try:
                            conn.request("POST", baseline.PATH, body, {"Content-Type": "application/json"})
                            response = conn.getresponse()
                            self.assertEqual(response.status, expected)
                            response.read()
                        finally:
                            conn.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
        summary = control.snapshot()
        self.assertEqual(summary["attempts"], 1)
        self.assertEqual(summary["response_rejected"], 1)
        self.assertEqual(summary["complete_usage"]["total_tokens"], 10)
        self.assertEqual(summary["requests"][0]["reason"], "unapproved argument")
        self.assertEqual(summary["denied"], 1)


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
    results = [run_fixture(state, task, image, "sofie-code-0", limit) for limit in (3, 2)]
    equivalent = (all(r["status"] == "PASS" for r in results) and
                  results[0].get("patch_sha256") == results[1].get("patch_sha256") == proof["patch_sha256"])
    summary = {"kind": "execution_control_summary", "status": "PASS" if equivalent else "FAIL_OR_UNKNOWN",
               "normal_status": results[0]["status"], "budget_stop_status": results[1]["status"],
               "same_marker_patch": equivalent, "actual_upstream_attempts": 0,
               "run_ids": [r["run_id"] for r in results]}
    print(json.dumps(summary, indent=2))
    return 0 if equivalent else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
