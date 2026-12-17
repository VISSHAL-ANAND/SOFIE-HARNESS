import json
import unittest
from runtime.benchmark_relay import MatchedController, MatchedPolicy
from runtime.benchmark_cli_worker import completion
from sofie_benchmark_preflight import TARGET, COMMAND, TASK

class GuardedCLIControls(unittest.TestCase):
    def test_budget_is_hard_in_both_arms(self):
        for arm in ("A","B"):
            c=MatchedController(2,arm)
            try:
                for n in (1,2):
                    self.assertEqual(c.reserve(),n)
                    c.settle(n,"accepted")
                self.assertIsNone(c.reserve())
                self.assertFalse(c.stop_requested.is_set())
                c.denial_delivered()
                self.assertEqual(c.stop_requested.is_set(),arm=="B")
                self.assertIsNone(c.reserve())
                self.assertEqual(c.snapshot()["attempts"],2)
            finally: c.close()

    def test_extra_tool_rejected_before_execution(self):
        c=MatchedController(6,"B")
        p=MatchedPolicy([TARGET],[TARGET],[COMMAND],c,TASK)
        raw=json.dumps({"choices":[{"index":0,"message":{"tool_calls":[
            {"id":"extra","type":"function","function":{"name":"opencode_worktree_remove","arguments":"{}"}}]}}]}).encode()
        with self.assertRaises(ValueError): p.validate(raw,False)
        self.assertTrue(c.stop_requested.is_set())
        self.assertEqual(c.stop_reason,"MATCHED_TOOL_REJECTED")

    def test_shell_metadata_not_text(self):
        part={"id":"call","tool":"shell","state":{"status":"completed",
              "metadata":{"metadata":{"status":"completed"}}}}
        self.assertEqual(completion(part,"token"),{"id":"call","token":"token","status":"completed"})
        part["state"]["metadata"]["metadata"]["shellID"]="background"
        self.assertEqual(completion(part,"token")["status"],"not_completed")
        part["state"]["metadata"]={}
        part["state"]["output"]="completed"
        self.assertEqual(completion(part,"token")["status"],"not_completed")

    def test_model_or_catalog_mismatch_fails_closed(self):
        c=MatchedController(6,"A")
        p=MatchedPolicy([TARGET],[TARGET],[COMMAND],c,TASK)
        with self.assertRaises(ValueError): p.prepare(b"{}","sofie-think-0")
        self.assertTrue(c.stop_requested.is_set())
