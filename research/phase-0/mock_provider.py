"""Phase 0 deterministic loopback-only Chat Completions fixture; not a model."""
import argparse
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen, Request
from urllib.error import HTTPError

MODEL = "sofie-mock"


def completion(body):
    if body.get("model") != MODEL:
        raise ValueError("unknown mock model")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages required")
    if any(not isinstance(m, dict) for m in messages):
        raise ValueError("invalid message")
    tools = body.get("tools", [])
    if not isinstance(tools, list) or any(not isinstance(t, dict) for t in tools):
        raise ValueError("invalid tools")
    called = any(isinstance(t.get("function"), dict) and
                 t["function"].get("name") == "probe_echo" for t in tools)
    if messages[-1].get("role") == "tool":
        message, finish = {"role": "assistant", "content": "MOCK_TOOL_DONE"}, "stop"
    elif called:
        message, finish = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_probe", "type": "function", "function": {
                "name": "probe_echo", "arguments": '{"value":"hello"}'}}]}, "tool_calls"
    else:
        message, finish = {"role": "assistant", "content": "MOCK_READY"}, "stop"
    return {"id": "mock-completion", "object": "chat.completion", "created": 0,
            "model": MODEL, "choices": [{"index": 0, "message": message,
            "finish_reason": finish}]}


def stream_frames(result):
    message = result["choices"][0]["message"]
    base = {k: result[k] for k in ("id", "created", "model")}
    base["object"] = "chat.completion.chunk"
    deltas = [{"role": "assistant"}]
    if "tool_calls" in message:
        call = message["tool_calls"][0]
        args = call["function"]["arguments"]
        deltas += [{"tool_calls": [{"index": 0, "id": call["id"], "type": "function",
                    "function": {"name": "probe_echo", "arguments": args[:8]}}]},
                   {"tool_calls": [{"index": 0, "function": {"arguments": args[8:]}}]}]
    else:
        deltas.append({"content": message["content"]})
    for delta in deltas:
        yield {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
    yield {**base, "choices": [{"index": 0, "delta": {},
                                "finish_reason": result["choices"][0]["finish_reason"]}]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never retain request content or credentials.

    def send_bytes(self, status, kind, data):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, data):
        self.send_bytes(status, "application/json", json.dumps(data).encode())

    def do_GET(self):
        if self.path == "/v1/models":
            self.send_json(200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        else:
            self.send_json(404, {"error": {"message": "unknown path"}})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_json(404, {"error": {"message": "unknown path"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1_000_000:
                raise ValueError("invalid body length")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("object required")
            result = completion(body)
        except (ValueError, UnicodeError):
            self.send_json(400, {"error": {"message": "invalid mock request"}})
            return
        # Synthetic fixture only: record request shape, never messages, arguments or headers.
        if getattr(self.server, "trace_requests", False):
            print(json.dumps({"mock_request": True, "stream": body.get("stream") is True,
                              "roles": [m.get("role") for m in body["messages"]],
                              "echo_advertised": any(isinstance(t.get("function"), dict) and
                                  t["function"].get("name") == "probe_echo" for t in body.get("tools", [])),
                              "finish": result["choices"][0]["finish_reason"]}), flush=True)
        if body.get("stream") is True:
            data = "".join("data: " + json.dumps(f) + "\n\n" for f in stream_frames(result))
            self.send_bytes(200, "text/event-stream", (data + "data: [DONE]\n\n").encode())
        else:
            self.send_json(200, result)


class MockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def post(self, **overrides):
        body = {"model": MODEL, "messages": [{"role": "user", "content": "test"}], **overrides}
        with urlopen(Request(self.base + "/chat/completions", json.dumps(body).encode(),
                             {"Content-Type": "application/json"}), timeout=3) as response:
            return response.read().decode()

    def test_catalog(self):
        with urlopen(self.base + "/models", timeout=3) as response:
            self.assertEqual(json.load(response)["data"][0]["id"], MODEL)

    def test_text(self):
        self.assertEqual(json.loads(self.post())["choices"][0]["message"]["content"], "MOCK_READY")

    def test_stream(self):
        raw = self.post(stream=True)
        self.assertIn("MOCK_READY", raw)
        self.assertTrue(raw.endswith("data: [DONE]\n\n"))

    def test_fragmented_tool(self):
        raw = self.post(stream=True, tools=[{"type": "function", "function": {"name": "probe_echo"}}])
        frames = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: {")]
        args = "".join(call["function"]["arguments"] for f in frames
                       for call in f["choices"][0]["delta"].get("tool_calls", []))
        self.assertEqual(json.loads(args), {"value": "hello"})
        self.assertEqual(frames[-1]["choices"][0]["finish_reason"], "tool_calls")

    def test_feedback(self):
        messages = [{"role": "tool", "tool_call_id": "call_probe", "content": "hello"}]
        self.assertEqual(json.loads(self.post(messages=messages))["choices"][0]["message"]["content"], "MOCK_TOOL_DONE")

    def test_unknown_model(self):
        with self.assertRaises(HTTPError) as caught:
            self.post(model="unapproved")
        self.assertEqual(caught.exception.code, 400)

    def test_invalid_messages(self):
        with self.assertRaises(HTTPError) as caught:
            self.post(messages=[])
        self.assertEqual(caught.exception.code, 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    opts = parser.parse_args()
    if opts.self_test:
        unittest.main(argv=[__file__], verbosity=2)
    else:
        with ThreadingHTTPServer(("127.0.0.1", opts.port), Handler) as server:
            server.trace_requests = True
            print(f"Mock fixture: http://127.0.0.1:{server.server_port}/v1", flush=True)
            server.serve_forever()
