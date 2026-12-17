"""Pure M04.1 telemetry controls; no inference, Docker or private inputs."""
import json
import unittest
import sofie_telemetry as t

class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.row={"id":"a"*32,"binding_hash":"b"*64,
            "binding":{"policy":{"model":"sofie-code-0"}},"budget":8,"charged":4,"remaining":4}
        self.a={"id":"c"*32,"task_id":"T1","allowance":4,"actual":2}
        self.r={"execution_control":{"attempts":2,"settled":2,"in_flight":0,"denied":0,
            "elapsed_ms":20.5,"requests":[
              {"request":1,"outcome":"accepted","identity_matches":True,"http_status":200,
               "usage":{"prompt_tokens":4,"completion_tokens":1,"total_tokens":5},
               "elapsed_ms":5.5,"tool_names":["read"]},
              {"request":2,"outcome":"transport_error","identity_matches":False,"http_status":500,
               "usage":{"prompt_tokens":2,"completion_tokens":0,"total_tokens":2},
               "elapsed_ms":7.5,"reason":"UPSTREAM_HTTP","tool_names":[]}]},
            "native_summary":{"toolCalls":1,"toolFailures":0},
            "candidate_sha256":"d"*64}

    def test_partial_counters_and_proposals(self):
        r=t.attempt_report(self.row,self.a,self.r,actual=2)
        self.assertEqual(r["provider_usage"]["known_usage"]["total_tokens"],5)
        self.assertIsNone(r["provider_usage"]["complete_usage"]["total_tokens"])
        self.assertEqual(r["provider_usage"]["missing_usage"]["total_tokens"],1)
        self.assertEqual(r["request_elapsed_ms"]["complete"],13)
        self.assertEqual(r["requests"][1]["error_category"],"TRANSPORT")
        self.assertEqual(r["tools"]["proposed"],1)
        self.assertEqual(r["tools"]["native_started"],1)

    def test_legacy_unknown_and_known_zero_distinct(self):
        for actual in (None,0,2):
            r=t.attempt_report(self.row,self.a,{},actual=actual)
            self.assertEqual(r["provider_usage"]["known_usage"]["total_tokens"],0)
            self.assertEqual(r["provider_usage"]["complete_usage"]["total_tokens"],0 if actual==0 else None)
            self.assertEqual(r["provider_usage"]["missing_usage"]["total_tokens"],actual)

    def test_duplicate_rows_fail_closed(self):
        self.r["execution_control"]["requests"][1]["request"]=1
        r=t.attempt_report(self.row,self.a,self.r,actual=2)
        self.assertEqual(r["request_inventory"],"INVALID")
        self.assertIsNone(r["provider_usage"]["complete_usage"]["total_tokens"])
        self.assertEqual(r["provider_usage"]["missing_usage"]["total_tokens"],2)

    def test_redaction(self):
        secret="CANARY_PRIVATE_CONTENT_abc123"
        self.r["prompt"]=secret
        row=self.r["execution_control"]["requests"][0]
        row.update(tool_names=[secret,"read"],reason=secret,arguments=secret)
        row["usage"]["prompt_tokens"]=secret
        result={"status":"FAIL","checks":[{"status":"FAIL","expected":secret}],
            "reason":secret,"container_removed":True}
        r=t.attempt_report(self.row,self.a,self.r,result,actual=2)
        self.assertNotIn(secret,json.dumps(r))
        self.assertEqual(r["requests"][0]["error_code"],"OTHER")
        self.assertEqual(r["requests"][0]["proposed_tools"],["read"])

    def test_persisted_report_and_unsettled_attempt(self):
        self.a["receipt"]=t.persist(self.row,self.a,self.r,{"status":"PASS"},2)
        pending={"id":"e"*32,"task_id":"T2","allowance":2,"actual":None,"receipt":None}
        self.row["attempts"]=[self.a,pending]
        out=t.summarize(self.row)
        self.assertEqual(out["provider_usage"]["total_tokens"]["known"],5)
        self.assertIsNone(out["provider_usage"]["total_tokens"]["complete"])
        self.assertIsNone(out["provider_usage"]["total_tokens"]["missing"])
        self.assertEqual(out["budget"]["known_settled_requests"],2)
        self.assertIsNone(out["budget"]["complete_settled_requests"])
        self.a["receipt"]["telemetry"]["provider_usage"]["known_usage"]["total_tokens"]=999
        self.assertEqual(t.summarize(self.row)["provider_usage"]["total_tokens"]["known"],0)

    def test_complete_provider_usage(self):
        row=self.r["execution_control"]["requests"][1]
        row.update(outcome="accepted",identity_matches=True,reason=None,http_status=200)
        r=t.attempt_report(self.row,self.a,self.r,actual=2)
        self.assertEqual(r["provider_usage"]["complete_usage"],{"prompt_tokens":6,"completion_tokens":1,"total_tokens":7})
        self.assertEqual(r["provider_usage"]["missing_usage"]["total_tokens"],0)
