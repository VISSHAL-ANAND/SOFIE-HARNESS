"""P0.4b live SDK coordinator; only this process holds the SOFIE credential."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import warnings
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPSHandler, ProxyHandler
from qualify_sofie import BASE, MODELS, NoRedirect, usage_of

MAX_REQUESTS = 4
MAX_INPUT = 131072
MAX_RESPONSE = 2_000_000
MAX_OUTPUT = 512
PATH = "/v1/chat/completions"


def prepare(raw, model):
    """Restrict route payload, model, tools and requested output. No arbitrary URLs."""
    if not raw or len(raw) > MAX_INPUT:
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
    if not isinstance(tools, list) or len(tools) > 1:
        raise ValueError("tool inventory")
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or not isinstance(tool.get("function"), dict)
                or tool["function"].get("name") != "probe_add"):
            raise ValueError("unapproved tool")
    if body.get("stream") is not True and body.get("stream") is not False:
        raise ValueError("invalid stream flag")
    if body.get("n", 1) != 1:
        raise ValueError("multiple choices")
    # Preserve only fields needed by the Chat Completions smoke. No remote integrations.
    allowed = {"model", "messages", "stream", "tools", "tool_choice", "temperature",
               "top_p", "stop", "seed", "stream_options", "parallel_tool_calls",
               "presence_penalty", "frequency_penalty"}
    filtered = {k: v for k, v in body.items() if k in allowed}
    old = body.get("max_tokens", body.get("max_completion_tokens", MAX_OUTPUT))
    filtered["max_tokens"] = min(old, MAX_OUTPUT) if type(old) is int and old > 0 else MAX_OUTPUT
    return filtered


def response_identity(raw, stream, model):
    """Require matching returned aliases. Does not establish underlying weight identity."""
    if stream:
        items = []
        for line in raw.splitlines():
            if line.startswith(b"data:"):
                data = line[5:].strip()
                if data and data != b"[DONE]":
                    items.append(json.loads(data))
    else:
        items = [json.loads(raw)]
    aliases = [item["model"] for item in items
               if isinstance(item, dict) and isinstance(item.get("model"), str)]
    return bool(aliases) and all(alias == model for alias in aliases)


def reported_usage(raw, stream):
    """Provider-reported counters only; absent counters are unknown."""
    if not stream:
        return usage_of(json.loads(raw))
    usage = usage_of({})
    for line in raw.splitlines():
        if line.startswith(b"data:"):
            value = line[5:].strip()
            if value and value != b"[DONE]":
                chunk = json.loads(value)
                if isinstance(chunk.get("usage"), dict):
                    usage = usage_of(chunk)
    return usage


class Relay(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, path, model, key, *, prepare_request=prepare, max_requests=MAX_REQUESTS,
                 validate_response=None):
        self.model = model
        self.key = key
        self.prepare_request = prepare_request
        self.max_requests = max_requests
        self.validate_response = validate_response
        self.count = 0
        self.success = 0
        self.rejected = 0
        self.feedback = False
        self.receipts = []
        self.rejection_receipts = []
        self.lock = threading.Lock()
        self.opener = build_opener(ProxyHandler({}), NoRedirect(),
                                   HTTPSHandler(context=ssl.create_default_context()))
        super().__init__(path, Handler)


# Only fixed validator labels may appear in diagnostics, never raw exception
# messages (JSON decoders and transport errors can contain private data).
SAFE_REASONS = frozenset({
    "body size", "size", "model mismatch", "messages", "tool inventory",
    "unapproved tool", "duplicate tool", "invalid protocol", "invalid stream flag",
    "multiple choices", "missing stream end", "unexpected choice", "legacy function call",
    "tool index", "too many calls", "unapproved tool or call identity", "unapproved path",
    "unapproved argument", "argument bound", "missing argument",
    "unexpected upstream content type", "response bound or identity",
    "preflight fixture mismatch", "preflight tool missing",
})


def safe_reason(exc):
    return str(exc) if type(exc) is ValueError and str(exc) in SAFE_REASONS else type(exc).__name__


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self, *args):
        pass

    def answer(self, status, payload, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except OSError:
            pass

    def reject(self, status, reason="route_or_budget"):
        receipt = {"relay": "rejected", "status": status, "reason": reason}
        with self.server.lock:
            self.server.rejected += 1
            self.server.rejection_receipts.append(receipt)
        self.answer(status, b'{"error":{"message":"research relay rejected request"}}')
        print(json.dumps(receipt), flush=True)

    def do_GET(self):
        self.reject(403)

    def do_POST(self):
        if self.path != PATH or self.headers.get("Transfer-Encoding"):
            return self.reject(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_INPUT:
                raise ValueError("size")
            body = self.server.prepare_request(self.rfile.read(size), self.server.model)
        except (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError) as exc:
            return self.reject(400, safe_reason(exc))
        with self.server.lock:
            if self.server.count >= self.server.max_requests:
                index = None
            else:
                self.server.count += 1
                index = self.server.count
        if index is None:
            return self.reject(429)
        started = time.monotonic()
        roles = [m["role"] for m in body["messages"]]
        request = Request(BASE + "/chat/completions", json.dumps(body).encode(),
                          {"Authorization": "Bearer " + self.server.key,
                           "Content-Type": "application/json", "Accept-Encoding": "identity"})
        try:
            with self.server.opener.open(request, timeout=45) as response:
                content_type = response.headers.get_content_type()
                expected = "text/event-stream" if body["stream"] else "application/json"
                if content_type != expected:
                    raise ValueError("unexpected upstream content type")
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE or not response_identity(raw, body["stream"], self.server.model):
                    raise ValueError("response bound or identity")
                if self.server.validate_response is not None:
                    self.server.validate_response(raw, body["stream"])
            receipt = {"relay": "upstream", "request": index, "status": 200,
                       "roles": roles, "tool_advertised": bool(body.get("tools")),
                       "alias_matches": True, "max_tokens": body["max_tokens"],
                       "usage": reported_usage(raw, body["stream"]),
                       "elapsed_ms": round((time.monotonic() - started) * 1000, 2)}
            with self.server.lock:
                self.server.success += 1
                self.server.receipts.append(receipt)
                if roles[-1] == "tool":
                    self.server.feedback = True
            print(json.dumps(receipt), flush=True)
            # Buffer bounded SSE to simplify the smoke relay. This is NOT a streaming latency benchmark.
            self.answer(200, raw, content_type)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            receipt = {"relay": "upstream", "request": index, "status": status,
                       "elapsed_ms": round((time.monotonic() - started) * 1000, 2)}
            with self.server.lock:
                self.server.receipts.append(receipt)
            print(json.dumps(receipt), flush=True)
            self.answer(502, b'{"error":{"message":"upstream HTTP failure"}}')
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            receipt = {"relay": "upstream", "request": index, "status": "UNKNOWN",
                       "error_type": type(exc).__name__, "reason": safe_reason(exc),
                       "elapsed_ms": round((time.monotonic() - started) * 1000, 2)}
            with self.server.lock:
                self.server.receipts.append(receipt)
            print(json.dumps(receipt), flush=True)
            self.answer(502, b'{"error":{"message":"upstream protocol or transport failure"}}')


class Tests(unittest.TestCase):
    def body(self, **kwargs):
        return json.dumps({"model": MODELS[0], "messages": [{"role": "user", "content": "test"}],
                           "stream": True, **kwargs}).encode()

    def test_output_cap(self):
        self.assertEqual(prepare(self.body(max_tokens=9999), MODELS[0])["max_tokens"], 512)
        self.assertEqual(prepare(self.body(max_tokens=128), MODELS[0])["max_tokens"], 128)

    def test_wrong_model(self):
        with self.assertRaises(ValueError):
            prepare(self.body(model=MODELS[1]), MODELS[0])

    def test_tool_filter(self):
        with self.assertRaises(ValueError):
            prepare(self.body(tools=[{"type": "function", "function": {"name": "shell"}}]), MODELS[0])
        self.assertEqual(len(prepare(self.body(tools=[{"type": "function",
            "function": {"name": "probe_add"}}]), MODELS[0])["tools"]), 1)

    def test_strip_unknown_fields(self):
        self.assertNotIn("url", prepare(self.body(url="https://example.org"), MODELS[0]))
        with self.assertRaises(ValueError):
            prepare(self.body(n=2), MODELS[0])

    def test_reported_usage(self):
        self.assertIsNone(reported_usage(b'data: [DONE]\n\n', True)["total_tokens"])
        self.assertEqual(reported_usage(b'{"usage":{"total_tokens":42}}', False)["total_tokens"], 42)

    def test_safe_reason(self):
        self.assertEqual(safe_reason(ValueError("tool inventory")), "tool inventory")
        self.assertEqual(safe_reason(ValueError("private input")), "ValueError")

    def test_identity(self):
        self.assertTrue(response_identity(b'data: {"model":"sofie-code-0"}\n\ndata: [DONE]\n\n', True, MODELS[0]))
        self.assertFalse(response_identity(b'data: {"model":"other"}\n\n', True, MODELS[0]))
        self.assertFalse(response_identity(b'{"choices":[]}', False, MODELS[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--checkout", type=Path, default=Path.home() / "sofie-opencode-v2.5.1")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
        return 0
    if not args.model or not sys.stdin.isatty() or os.geteuid() == 0:
        parser.error("select a model and run as your normal user in an interactive terminal")
    here = Path(__file__).resolve().parent
    checkout = args.checkout.expanduser().resolve()
    if not (checkout / "node_modules").is_dir():
        parser.error("successful existing SDK checkout required; run mock experiment first")
    print(f"Approved endpoint {BASE}; model {args.model}; maximum {MAX_REQUESTS} upstream attempts; requested output cap {MAX_OUTPUT} per request.")
    if input("Confirm authorized access and quota [type YES]: ") != "YES":
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("SOFIE API key (hidden): ").strip()
    if not key or any(c in key for c in "\r\n"):
        parser.error("invalid key")
    print(json.dumps({"kind": "live_sdk_manifest", "model": args.model, "endpoint": BASE,
                      "max_requests": MAX_REQUESTS, "max_output": MAX_OUTPUT,
                      "relay_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "probe_sha256": hashlib.sha256((here / "live_sdk_probe.ts").read_bytes()).hexdigest(),
                      "identity_revision": None, "quantization": None}), flush=True)
    # The socket directory is private; pathname Unix sockets cross Linux network namespaces.
    with tempfile.TemporaryDirectory(prefix="sofie-relay-") as directory:
        socket = str(Path(directory) / "api.sock")
        with Relay(socket, args.model, key) as relay:
            del key
            os.chmod(socket, 0o600)
            thread = threading.Thread(target=relay.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run(["bash", str(here / "run-sdk-probe.sh"), "--sudo-net",
                                         "--live", socket, args.model, str(checkout)], check=False)
                with relay.lock:
                    ok = (result.returncode == 0 and 3 <= relay.count <= MAX_REQUESTS
                          and relay.success == relay.count and relay.rejected == 0 and relay.feedback)
                    print(json.dumps({"kind": "live_sdk_summary", "status": "PASS" if ok else "FAIL_OR_UNKNOWN",
                                      "sdk_exit": result.returncode, "requests": relay.count,
                                      "successful_requests": relay.success, "rejected": relay.rejected,
                                      "feedback_seen": relay.feedback}), flush=True)
                return 0 if ok else 1
            finally:
                relay.shutdown()
                thread.join()
                relay.key = ""


if __name__ == "__main__":
    sys.exit(main())
