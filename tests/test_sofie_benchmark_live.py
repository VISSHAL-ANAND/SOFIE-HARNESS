import tempfile
import unittest
from pathlib import Path
from runtime.shell_guard import ShellGuard
from runtime.benchmark_relay import MatchedController,MatchedPolicy
import sofie_benchmark_live as live

class LivePairTests(unittest.TestCase):
    def test_fixed_order_and_budget(self):
        self.assertEqual(live.order(),["A","B"])
        self.assertEqual(2*live.CAP,12)

    def test_missing_grant_blocks_constructor(self):
        c=MatchedController(6,"A")
        g=ShellGuard(c)
        p=MatchedPolicy([live.TARGET,live.PROTECTED],[live.TARGET],[live.COMMAND],c,live.TASK)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"api.sock"
            with self.assertRaises(ValueError):
                live.LiveMatchedRelay(str(path),c,p,g,base=None,grant=None,pair="0"*32,key="fixture")
            self.assertFalse(path.exists())
        g.close();c.close()

    def test_conformance_requires_order_and_completed_shell(self):
        n={"cli_exit":0,"error_events":0,"invalid_requests":0,"shell_pending":False,
           "shell_completed":1,"tool_outcomes":[{"tool":x,"status":"completed"} for x in ("read","edit","shell")]}
        self.assertTrue(live.conformance(n))
        self.assertFalse(live.conformance({**n,"shell_pending":True}))
        self.assertFalse(live.conformance({**n,"tool_outcomes":n["tool_outcomes"][::-1]}))

    def test_second_arm_requires_safe_settlement_and_cleanup(self):
        row={"worker_removed":True,"workspace_removed":True,"invalid_requests":0,
             "relay":{"in_flight":0,"attempts":6,"settled":6,"stop_reason":"REQUEST_BUDGET_EXHAUSTED"},
             "shell_guard":{"pending":False}}
        self.assertTrue(live.safe_to_continue(row))
        self.assertFalse(live.safe_to_continue({**row,"workspace_removed":False}))
        self.assertFalse(live.safe_to_continue({**row,"relay":{**row["relay"],"stop_reason":"MATCHED_TOOL_REJECTED"}}))
        self.assertFalse(live.safe_to_continue({**row,"relay":{**row["relay"],"in_flight":1}}))
