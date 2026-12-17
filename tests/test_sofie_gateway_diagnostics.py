import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError
from urllib.request import Request
from runtime.gateway_diagnostics import ObservedOpener,request_shape,http_error
import sofie_benchmark_diagnostic as d

class GatewayDiagnosticsTests(unittest.TestCase):
    def test_shape_matches_prior_call_without_content_or_id(self):
        s=request_shape({"messages":[{"role":"user","content":"private text"},
            {"role":"assistant","content":None,"tool_calls":[{"id":"private-id"}]},
            {"role":"tool","tool_call_id":"private-id","content":"private output"}]})
        self.assertEqual(s["matched_tool_results"],1)
        self.assertEqual(s["unresolved_call_ids"],0)
        self.assertNotIn("private",json.dumps(s))

    def test_error_classifies_without_leaking_text(self):
        h=Message();h["x-request-id"]="12345678-1234-1234-1234-123456789abc"
        h["x-correlation-id"]="secret-credential"
        raw=b'{"error":{"type":"server_error","message":"chat template failed: private-api-key"}}'
        e=HTTPError("https://example.invalid",500,"error",h,io.BytesIO(raw))
        s=http_error(e)
        self.assertIn("CHAT_TEMPLATE",s["classifications"])
        self.assertEqual(s["error_type"],"server_error")
        self.assertIn("x-request-id",s["correlation"])
        self.assertNotIn("private",json.dumps(s))
        self.assertNotIn("secret",json.dumps(s))

    def test_opener_exact_two_calls_no_retries(self):
        url="https://example.invalid/v1/chat/completions"
        class Fake:
            calls=0
            def open(self,request,timeout=None):
                self.calls+=1
                raise HTTPError(url,500,"error",Message(),io.BytesIO(b"internal error"))
        f=Fake();o=ObservedOpener(f,url)
        r=Request(url,b'{"messages":[]}',method="POST")
        for _ in range(2):
            with self.assertRaises(HTTPError): o.open(r)
        with self.assertRaises(ValueError): o.open(r)
        self.assertEqual(f.calls,2)
        self.assertEqual(len(o.rows),2)

    def test_distinguishes_reproduced_error_from_success(self):
        row={"worker_removed":True,"workspace_removed":True,
             "relay":{"attempts":2,"settled":2,"in_flight":0,"requests":[
               {"outcome":"accepted","tool_names":["read"]},{"outcome":"transport_error"}]},
             "observations":[{"http_status":200},{"http_status":500,"shape":{
                 "assistant_calls":1,"tool_results":1,"matched_tool_results":1,"unresolved_call_ids":0}}]}
        self.assertEqual(d.outcome(row),"DIAGNOSTIC_HTTP_500_REPRODUCED")
        row["observations"][1]["http_status"]=200
        row["relay"]["requests"][1]["outcome"]="accepted"
        self.assertEqual(d.outcome(row),"DIAGNOSTIC_SECOND_RESPONSE_ACCEPTED")
        row["workspace_removed"]=False
        self.assertEqual(d.outcome(row),"DIAGNOSTIC_UNKNOWN")
