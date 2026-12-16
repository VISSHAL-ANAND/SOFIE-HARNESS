"""Run one restricted fixed-model coding pilot with independent evaluation."""
import argparse
import getpass
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import warnings

import coding_fixtures as fixtures
import live_sdk_relay as transport
from qualify_sofie import BASE, MODELS

MAX_REQUESTS = 8
MAX_OUTPUT = 1024
TOOLS = {"read", "edit", "write"}
PIN = "d98c6c183c72d0f9aa66108721b2a27c04936df2"


def prepare(raw, model):
    # Validate all advertised tools; never silently substitute another model or tool.
    if not raw or len(raw) > transport.MAX_INPUT:
        raise ValueError("body size")
    body = json.loads(raw)
    if not isinstance(body, dict) or body.get("model") != model:
        raise ValueError("model mismatch")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages or any(
            not isinstance(m, dict) or m.get("role") not in
            ("system", "developer", "user", "assistant", "tool") for m in messages):
        raise ValueError("messages")
    tools = body.get("tools", [])
    if not isinstance(tools, list) or len(tools) > len(TOOLS):
        raise ValueError("tool inventory")
    names = set()
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or not isinstance(tool.get("function"), dict)
                or tool["function"].get("name") not in TOOLS):
            raise ValueError("unapproved tool")
        name = tool["function"]["name"]
        if name in names:
            raise ValueError("duplicate tool")
        names.add(name)
    if type(body.get("stream")) is not bool or body.get("n", 1) != 1:
        raise ValueError("invalid protocol")
    allowed = {"model", "messages", "stream", "tools", "tool_choice", "temperature",
               "top_p", "stop", "seed", "stream_options", "parallel_tool_calls",
               "presence_penalty", "frequency_penalty"}
    filtered = {k: v for k, v in body.items() if k in allowed}
    old = body.get("max_tokens", body.get("max_completion_tokens", MAX_OUTPUT))
    filtered["max_tokens"] = min(old, MAX_OUTPUT) if type(old) is int and old > 0 else MAX_OUTPUT
    return filtered


def validate_response(raw, stream, workspace, filenames):
    """Check model-emitted standard tool calls before they reach the SDK.

    Reject rather than rewrite unsafe/malformed tool arguments. Only exact
    fixture paths are permitted. This is not a general sandbox.
    """
    calls = {}
    if stream:
        chunks = []
        done = False
        for line in raw.splitlines():
            if line.startswith(b"data:"):
                data = line[5:].strip()
                if data == b"[DONE]":
                    done = True
                    break
                if data:
                    chunks.append(json.loads(data))
        if not done:
            raise ValueError("missing stream end")
        for chunk in chunks:
            for choice in chunk.get("choices", []):
                if choice.get("index", 0) != 0:
                    raise ValueError("unexpected choice")
                delta = choice.get("delta") or {}
                if delta.get("function_call") is not None:
                    raise ValueError("legacy function call")
                for item in delta.get("tool_calls") or []:
                    index = item["index"]
                    if type(index) is not int or not 0 <= index < 8:
                        raise ValueError("tool index")
                    entry = calls.setdefault(index, {"name": "", "arguments": "", "id": ""})
                    fn = item.get("function") or {}
                    for field in ("name", "arguments"):
                        entry[field] += fn.get(field) or ""
                    if item.get("id"):
                        entry["id"] += item["id"]
    else:
        choices = json.loads(raw)["choices"]
        if len(choices) != 1:
            raise ValueError("unexpected choice")
        message = choices[0]["message"]
        if message.get("function_call") is not None:
            raise ValueError("legacy function call")
        for index, item in enumerate(message.get("tool_calls") or []):
            calls[index] = {"name": item["function"]["name"], "arguments": item["function"]["arguments"],
                            "id": item["id"]}
    if len(calls) > 8:
        raise ValueError("too many calls")
    paths = set(filenames) | {"./" + name for name in filenames} | {
        str(workspace / name) for name in filenames}
    ids = set()
    for call in calls.values():
        name = call["name"]
        if name not in TOOLS or not call["id"] or call["id"] in ids:
            raise ValueError("unapproved tool or call identity")
        ids.add(call["id"])
        args = json.loads(call["arguments"])
        if not isinstance(args, dict) or args.get("path") not in paths:
            raise ValueError("unapproved path")
        keys = {"read": {"path", "offset", "limit"},
                "edit": {"path", "oldString", "newString", "replaceAll"},
                "write": {"path", "content"}}[name]
        if set(args) - keys:
            raise ValueError("unapproved argument")
        for field in ("oldString", "newString", "content"):
            if field in args and (not isinstance(args[field], str) or len(args[field].encode()) > 8192):
                raise ValueError("argument bound")
        required = {"read": {"path"}, "edit": {"path", "oldString", "newString"},
                    "write": {"path", "content"}}[name]
        if not required <= set(args):
            raise ValueError("missing argument")
    return len(calls)


class LocalPreflight:
    """Deterministic B01 protocol fixture; cannot contact an upstream server."""
    def __init__(self, model):
        self.model = model
        self.calls = 0

    def open(self, request, timeout=None):
        from email.message import Message
        body = json.loads(request.data)
        names = {t["function"]["name"] for t in body.get("tools", [])}
        step = self.calls
        self.calls += 1
        feedback = sum(m["role"] == "tool" for m in body["messages"])
        if body["model"] != self.model or step != feedback or step > 2:
            raise ValueError("preflight fixture mismatch")
        if step < 2:
            name = ("read", "write")[step]
            if name not in names:
                raise ValueError("preflight tool missing")
            args = {"path": "limits.py"}
            if step == 1:
                args["content"] = "def clamp(value, low, high):\n    return min(high, max(low, value))\n"
            call = {"index": 0, "id": f"call_preflight_{step}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)}}
            message = {"role": "assistant", "tool_calls": [call], "content": None}
            finish = "tool_calls"
        else:
            message = {"role": "assistant", "content": "PREFLIGHT_DONE"}
            finish = "stop"
        base = {"id": f"preflight_{step}", "model": self.model, "created": 1}
        if body["stream"]:
            chunks = [
                {**base, "object": "chat.completion.chunk",
                 "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                {**base, "object": "chat.completion.chunk",
                 "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
            ]
            raw = b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"
            mime = "text/event-stream"
        else:
            if step < 2:
                message["tool_calls"][0].pop("index")
            raw = json.dumps({**base, "object": "chat.completion",
                             "choices": [{"index": 0, "message": message, "finish_reason": finish}]}).encode()
            mime = "application/json"
        response = io.BytesIO(raw)
        response.headers = Message()
        response.headers["Content-Type"] = mime
        return response


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Tests(unittest.TestCase):
    def body(self, **kwargs):
        return json.dumps({"model": MODELS[0], "messages": [{"role": "user", "content": "test"}],
                           "stream": True, **kwargs}).encode()

    def test_request_cap(self):
        self.assertEqual(prepare(self.body(max_tokens=9999), MODELS[0])["max_tokens"], MAX_OUTPUT)

    def test_reject_advertisement(self):
        with self.assertRaises(ValueError):
            prepare(self.body(tools=[{"type": "function", "function": {"name": "bash"}}]), MODELS[0])
        with self.assertRaises(ValueError):
            prepare(self.body(model=MODELS[1]), MODELS[0])

    def test_fragments(self):
        chunks = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "x",
                    "function": {"name": "read", "arguments": '{"pa'}}]}}]},
                  {"choices": [{"delta": {"tool_calls": [{"index": 0,
                    "function": {"arguments": 'th":"limits.py"}'}}]}}]}]
        raw = b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"
        self.assertEqual(validate_response(raw, True, Path("/tmp/work"), ["limits.py"]), 1)
        with self.assertRaises(ValueError):
            validate_response(raw.replace(b"limits.py", b"../secrets"), True, Path("/tmp/work"), ["limits.py"])

    def test_local_preflight(self):
        from urllib.request import Request
        fake = LocalPreflight(MODELS[0])
        messages = [{"role": "user", "content": "test"}]
        tools = [{"type": "function", "function": {"name": n}} for n in ("read", "write")]
        for step in range(3):
            body = {"model": MODELS[0], "stream": True, "messages": messages, "tools": tools}
            with fake.open(Request(BASE + "/chat/completions", json.dumps(body).encode())) as response:
                raw = response.read()
            self.assertTrue(transport.response_identity(raw, True, MODELS[0]))
            self.assertEqual(validate_response(raw, True, Path("/tmp/work"), ["limits.py"]), int(step < 2))
            messages += [{"role": "assistant", "content": ""}, {"role": "tool", "content": "fixture"}]

    def test_nonstream(self):
        def payload(name, args):
            return json.dumps({"choices": [{"message": {"tool_calls": [{"id": "call1",
                "function": {"name": name, "arguments": json.dumps(args)}}]}}]}).encode()
        self.assertEqual(validate_response(payload("write", {"path": "limits.py", "content": "x"}), False,
                                          Path("/tmp/work"), ["limits.py"]), 1)
        with self.assertRaises(ValueError):
            validate_response(payload("bash", {"path": "limits.py"}), False, Path("/tmp/work"), ["limits.py"])


def self_test():
    suite = unittest.TestSuite()
    for case in (fixtures.Tests, transport.Tests, Tests):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--preflight", action="store_true", help="B01 local SDK fixture; no real key or upstream API")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--task", choices=fixtures.TASKS, default="B01")
    parser.add_argument("--checkout", type=Path, default=Path.home() / "sofie-opencode-v2.5.1")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.preflight:
        if args.task != "B01":
            parser.error("local preflight supports B01 only")
        args.model = args.model or MODELS[0]
    if not args.model or not sys.stdin.isatty() or os.geteuid() == 0:
        parser.error("select model; run interactively as normal user")
    here = Path(__file__).resolve().parent
    checkout = args.checkout.expanduser().resolve()
    if not (checkout / "node_modules").is_dir():
        parser.error("existing successful OpenCode checkout required")
    if self_test():
        return 2
    print(f"Task {args.task}; {args.model}; up to {MAX_REQUESTS} requests, {MAX_OUTPUT} output tokens/request.")
    print("Only synthetic files; no shell or execution of generated Python. Use a disposable research environment.")
    if args.preflight:
        print("LOCAL PREFLIGHT: deterministic fixture; no real API calls or API key.")
        key = "local-fixture-only"
    else:
        if input("Confirm authorized access, quota and disposable environment [type YES]: ") != "YES":
            return 2
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("SOFIE API key (hidden): ").strip()
        if not key or any(c in key for c in "\r\n"):
            parser.error("invalid key")
    task = fixtures.TASKS[args.task]
    started = time.monotonic()
    report = {"kind": "coding_pilot", "mode": "local_preflight" if args.preflight else "live", "task": args.task, "model": args.model, "upstream_pin": PIN,
              "identity_revision": None, "quantization": None, "max_requests": MAX_REQUESTS,
              "max_output_per_request": MAX_OUTPUT, "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "source_hashes": {name: digest(here / name) for name in (
                  "coding_pilot.py", "coding_pilot_probe.ts", "coding_fixtures.py",
                  "live_sdk_relay.py", "run-sdk-probe.sh")}}
    with tempfile.TemporaryDirectory(prefix="sofie-coding-") as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        for name, contents in task["files"].items():
            (workspace / name).write_text(contents, encoding="utf-8")
        manifest = root / "task.json"
        manifest.write_text(json.dumps({"files": list(task["files"]), "prompt": task["prompt"]}), encoding="utf-8")
        report["initial_evaluation"] = fixtures.evaluate_directory(args.task, workspace)
        assert report["initial_evaluation"]["status"] == "FAIL", "invalid initial fixture"
        socket = str(root / "api.sock")
        with transport.Relay(socket, args.model, key, prepare_request=prepare, max_requests=MAX_REQUESTS,
                             validate_response=lambda raw, stream: validate_response(
                                 raw, stream, workspace, task["files"])) as relay:
            del key
            if args.preflight:
                relay.opener = LocalPreflight(args.model)
            os.chmod(socket, 0o600)
            thread = threading.Thread(target=relay.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run(["bash", str(here / "run-sdk-probe.sh"), "--sudo-net", "--coding",
                                         socket, args.model, str(checkout), str(workspace), str(manifest)], check=False)
                report["sdk_exit"] = result.returncode
                with relay.lock:
                    report.update(requests=relay.count, successful_requests=relay.success, rejected=relay.rejected,
                                  feedback_seen=relay.feedback, request_receipts=list(relay.receipts),
                                  rejection_receipts=list(relay.rejection_receipts),
                                  actual_upstream_attempts=0 if args.preflight else relay.count)
            finally:
                relay.shutdown()
                thread.join()
                relay.key = ""
        try:
            report["evaluation"] = fixtures.evaluate_directory(args.task, workspace)
        except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
            report["evaluation"] = {"status": "UNKNOWN", "reason": "evaluator_input_error"}
        report["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        reported = [r.get("usage", {}).get("total_tokens") for r in report["request_receipts"]]
        report["known_total_tokens"] = sum(t for t in reported if type(t) is int)
        report["requests_with_usage"] = sum(type(t) is int for t in reported)
        report["complete_token_total"] = (report["known_total_tokens"] if report["requests"] > 0 and
                                           report["requests_with_usage"] == report["requests"] else None)
        report["status"] = ("PASS" if report["sdk_exit"] == 0 and report["evaluation"]["status"] == "PASS"
                            and report["requests"] > 0 and report["requests"] == report["successful_requests"]
                            and report["rejected"] == 0 and report["feedback_seen"] else "FAIL_OR_UNKNOWN")
        # Only hashes of safe regular expected files; no source content or credentials.
        report["final_file_hashes"] = {}
        for name in task["files"]:
            path = workspace / name
            if path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1 and path.stat().st_size <= 8192:
                report["final_file_hashes"][name] = digest(path)
    fd, path = tempfile.mkstemp(prefix="sofie-coding-pilot-", suffix=".json", dir=Path.home())
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    print(json.dumps(report), flush=True)
    print("Private sanitized report:", path)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
