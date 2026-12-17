"""Offline regression tests for product relay; no Docker or upstream inference."""
import json
from pathlib import Path
import unittest

import sofie_runtime as runtime
from runtime import product_relay as relay

MODEL="sofie-code-0"


def sse(args='{"path":"app.py"}',finish="tool_calls",done=True):
    chunks=[
        {"model":MODEL,"choices":[{"index":0,"delta":{"tool_calls":[{
            "index":0,"id":"call1","function":{"name":"read","arguments":args}}]}}]},
        {"model":MODEL,"choices":[{"index":0,"delta":{},"finish_reason":finish}],
         "usage":{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120}},
    ]
    return b"".join(b"data: "+json.dumps(c).encode()+b"\n\n" for c in chunks)+(b"data: [DONE]\n\n" if done else b"")


def validate(raw,stream):
    return runtime.protocol.validate_response(raw,stream,Path(runtime.WORKSPACE),["app.py"])


class ProductRelayTests(unittest.TestCase):
    def test_output_cap_respects_request_and_policy(self):
        raw={"model":MODEL,"messages":[{"role":"user","content":"fixture"}],"stream":True}
        for requested, expected in ((1024,1024),(4096,4096),(99999,4096)):
            body=relay.prepare(json.dumps({**raw,"max_tokens":requested}).encode(),MODEL)
            self.assertEqual(body["max_tokens"],expected)
        with self.assertRaises(ValueError):
            relay.prepare(json.dumps({**raw,"model":"external"}).encode(),MODEL)

    def test_valid_tool(self):
        meta,reason=relay.inspect_response(sse(),True,MODEL,validate)
        self.assertIsNone(reason)
        self.assertEqual(meta["usage"]["total_tokens"],120)
        self.assertEqual(meta["tool_names"],["read"])

    def test_malformed_tool_arguments_retain_usage(self):
        meta,reason=relay.inspect_response(sse('{"path":'),True,MODEL,validate)
        self.assertEqual(reason,"TOOL_ARGUMENT_JSON")
        self.assertEqual(meta["usage"]["total_tokens"],120)

    def test_bad_stream_framing(self):
        for raw,expected in ((b"data: {bad\n\n", "SSE_FRAME_JSON"),
                             (sse(done=False),"SSE_MISSING_DONE")):
            _,reason=relay.inspect_response(raw,True,MODEL,validate)
            self.assertEqual(reason,expected)

    def test_output_limit_and_unsafe_path_rejected(self):
        _,reason=relay.inspect_response(sse(finish="length"),True,MODEL,validate)
        self.assertEqual(reason,"OUTPUT_LIMIT")
        _,reason=relay.inspect_response(sse('{"path":"../private"}'),True,MODEL,validate)
        self.assertEqual(reason,"TOOL_PROTOCOL_OR_POLICY")

    def test_failure_circuit_and_budget(self):
        c=relay.ProductController(8)
        c.settle(c.reserve(),"response_rejected",reason="TOOL_ARGUMENT_JSON")
        self.assertFalse(c.stop_requested.is_set())
        c.settle(c.reserve(),"response_rejected",reason="TOOL_ARGUMENT_JSON")
        self.assertTrue(c.stop_requested.is_set())
        self.assertIsNone(c.reserve())
        self.assertEqual(c.snapshot()["stop_reason"],"REPEATED_UPSTREAM_FAILURE")
        self.assertEqual(c.snapshot()["attempts"],2)
        d=relay.ProductController(1)
        d.settle(d.reserve(),"accepted")
        self.assertIsNone(d.reserve())
        self.assertEqual(d.snapshot()["stop_reason"],"REQUEST_BUDGET_EXHAUSTED")

    def test_sealed_relay_cannot_admit_after_accounting(self):
        c=relay.ProductController(8)
        first=c.reserve()
        c.settle(first,"accepted")
        c.seal()
        before=c.snapshot()
        self.assertIsNone(c.reserve())
        self.assertEqual(c.snapshot()["attempts"],before["attempts"])
        self.assertEqual(c.snapshot()["settled"],1)
        self.assertIsNone(c.snapshot()["stop_reason"])

    def test_success_resets_consecutive_failure_count(self):
        c=relay.ProductController(8)
        for outcome in ("response_rejected","accepted","response_rejected"):
            c.settle(c.reserve(),outcome)
        self.assertFalse(c.stop_requested.is_set())
        self.assertEqual(c.consecutive_failures,1)

    def test_late_disconnect_during_headers(self):
        from unittest.mock import Mock
        for token in (None,"fixture-token"):
            for exc in (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                with self.subTest(token=bool(token),error=exc.__name__):
                    h=object.__new__(relay.Handler)
                    h.shell_token=token
                    h.close_connection=False
                    h.send_response=Mock()
                    h.send_header=Mock()
                    h.end_headers=Mock(side_effect=exc("closed socket"))
                    h.wfile=Mock()
                    h.answer(502,b"{}")
                    self.assertTrue(h.close_connection)
                    h.end_headers.assert_called_once()
                    h.wfile.write.assert_not_called()

    def test_unexpected_header_error_propagates(self):
        from unittest.mock import Mock
        h=object.__new__(relay.Handler)
        h.send_response=Mock()
        h.send_header=Mock()
        h.end_headers=Mock(side_effect=ValueError("fixture bug"))
        with self.assertRaises(ValueError):
            h.answer(502,b"{}")


if __name__=="__main__":
    unittest.main()
