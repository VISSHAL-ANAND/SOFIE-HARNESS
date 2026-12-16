"""Offline contract, evidence, and bounded lifecycle tests; no Docker/API."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sofie_engineering as eng


def observations():
    return {"kind":"sofie_http_observations","ready":True,"rows":[
        {"id":label,"status":code,"json_valid":True,"json_type":True,
         "body":copy.deepcopy(expected) if expected is not None else {"error":"invalid"}}
        for label,_,_,_,code,expected in eng.CASES]}


class EngineeringTests(unittest.TestCase):
    def test_http_contract(self):
        self.assertEqual(eng.verdict(observations())["status"],"PASS")
        row=observations()
        row["rows"][2]["body"]["id"]=True
        self.assertEqual(eng.verdict(row)["status"],"FAIL")

    def test_fail_closed_observations(self):
        for row in (None,{},{"kind":"sofie_http_observations","ready":True,"rows":[]}):
            self.assertEqual(eng.verdict(row)["status"],"UNKNOWN")
        row=observations()
        row["rows"][0]["id"]="unexpected"
        self.assertEqual(eng.verdict(row)["status"],"UNKNOWN")

    def test_failed_http_status_and_startup(self):
        row=observations()
        row["rows"][4]["status"]=200
        result=eng.verdict(row)
        self.assertEqual(result["status"],"FAIL")
        self.assertFalse(result["checks"][4]["pass"])
        self.assertEqual(eng.verdict({"kind":"sofie_http_observations","ready":False,"rows":[]})["status"],"FAIL")

    def test_single_file_logging_disables_compression(self):
        args = list(eng.VERIFIER_LOG_ARGS)
        self.assertEqual(args[:2], ["--log-driver", "local"])
        self.assertEqual(args[2::2], ["--log-opt"] * 3)
        options = dict(item.split("=", 1) for item in args[3::2])
        self.assertEqual(options, {"max-size": "1m", "max-file": "1", "compress": "false"})

    def test_worker_compiles(self):
        compile(eng.WORKER,"<verification-worker>","exec")

    def test_profile_repair_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/".sofie").mkdir(mode=0o700)
            session={"id":"a"*32,"model":"sofie-code-0","task":"REST API"}
            calls=[]
            def build(root,row,files,key):
                calls.append(row["task"])
                return {"status":"CANDIDATE_READY","build_id":str(len(calls)),
                        "actual_upstream_attempts":3,"artifacts":{},"candidate_directory":"fixture"}
            fail={"status":"FAIL","http":{"checks":[{"id":"create","pass":False}]},
                  "authored_tests":{"status":"PASS"}}
            passed={"status":"PASS","http":{"checks":[]},"authored_tests":{"status":"PASS"}}
            with patch.object(eng.runtime,"mock_qualified",return_value=True), \
                 patch.object(eng,"load_candidate",return_value={}), \
                 patch("builtins.print"), patch.object(eng,"evaluate",return_value=passed):
                outcomes=iter([fail,passed])
                result=eng.run(root,session,"fixture-key",builder=build,evaluator=lambda *args:next(outcomes), readiness=lambda *args:{"status":"PASS"})
            self.assertEqual(result["status"],"VERIFIED_PROFILE")
            self.assertEqual(len(calls),2)
            self.assertIn("Independent failed checks: create",calls[1])
            self.assertEqual(result["complete_upstream_attempts"],6)
            self.assertEqual(result["max_upstream_requests"],16)
            self.assertEqual(json.loads(Path(result["receipt_path"]).read_text())["status"],"VERIFIED_PROFILE")

    def test_unknown_does_not_trigger_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/".sofie").mkdir(mode=0o700)
            session={"id":"a"*32,"model":"sofie-code-0","task":"REST API"}
            def build(*args):
                return {"status":"CANDIDATE_READY","build_id":"fixture",
                        "actual_upstream_attempts":1,"artifacts":{},"candidate_directory":"fixture"}
            with patch.object(eng.runtime,"mock_qualified",return_value=True), \
                 patch.object(eng,"load_candidate",return_value={}),patch("builtins.print"):
                result=eng.run(root,session,"fixture-key",builder=build,
                               evaluator=lambda *args:{"status":"UNKNOWN"}, readiness=lambda *args:{"status":"PASS"})
            self.assertEqual(result["status"],"VERIFICATION_BLOCKED")
            self.assertEqual(len(result["rounds"]),1)

    def test_verifier_block_prevents_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/".sofie").mkdir(mode=0o700)
            session={"id":"a"*32,"model":"sofie-code-0","task":"REST API"}
            def blocked_builder(*args):
                self.fail("Inference attempted before readiness")
            with patch.object(eng.runtime,"mock_qualified",return_value=True),patch("builtins.print"):
                result=eng.run(root,session,"fixture-key",builder=blocked_builder,
                               readiness=lambda *args:{"status":"BLOCKED"})
            self.assertEqual(result["status"],"VERIFIER_NOT_READY")
            self.assertEqual(result["rounds"],[])
            self.assertEqual(result["known_upstream_attempts"],0)

    def test_mock_receipt_not_live_candidate(self):
        with self.assertRaises(ValueError):
            eng.load_candidate(Path("/unused"),{"mode":"MOCK","build_id":"a"*32},"a"*32)


if __name__=="__main__":
    unittest.main()
