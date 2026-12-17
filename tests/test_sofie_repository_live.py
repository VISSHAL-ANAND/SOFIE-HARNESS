"""M02.6 guardrails for the one-shot public repository acceptance."""
import tempfile
import unittest
from pathlib import Path

import sofie_repository_live as live
from runtime import product_relay as relay
from runtime.shell_guard import ShellGuard

class BoundedLiveTests(unittest.TestCase):
    def test_reject_unqualified_live_relay(self):
        with tempfile.TemporaryDirectory() as d:
            c=relay.ProductController(6)
            policy=live.BoundedPolicy([live.TARGET,live.PROTECTED],[live.TARGET],[live.COMMAND])
            with self.assertRaises(ValueError):
                relay.Relay(str(Path(d)/"a.sock"),live.MODEL,"fake",c,None,
                            repository_policy=policy,bounded_repository=True)
            c=relay.ProductController(7,serial=True)
            g=ShellGuard(c)
            with self.assertRaises(ValueError):
                relay.Relay(str(Path(d)/"b.sock"),live.MODEL,"fake",c,None,
                            repository_policy=policy,shell_guard=g,bounded_repository=True)

    def test_approved_shell_and_scope(self):
        p=live.BoundedPolicy([live.TARGET,live.PROTECTED],[live.TARGET],[live.COMMAND])
        p.arguments("shell",live.shell(live.COMMAND,10000))
        for args in (live.shell("echo nope",10000),live.shell(live.COMMAND,30000),
                     {**live.shell(live.COMMAND,10000),"background":True}):
            with self.assertRaises(ValueError):
                p.arguments("shell",args)
        with self.assertRaises(ValueError):
            p.arguments("write",{"path":live.PROTECTED,"content":"bad"})

    def test_explicit_code_model_pin(self):
        self.assertEqual(live.MODEL,"sofie-code-0")
        policy=live.BoundedPolicy([live.TARGET,live.PROTECTED],[live.TARGET],[live.COMMAND])
        with self.assertRaisesRegex(ValueError,"model mismatch"):
            policy.prepare(b"{}","sofie-think-0")

    def test_serial_request_budget(self):
        c=relay.ProductController(6,serial=True)
        self.assertEqual(c.reserve(),1)
        self.assertIsNone(c.reserve())
        self.assertTrue(c.stop_requested.is_set())
        self.assertEqual(c.snapshot()["stop_reason"],"CONCURRENT_REQUEST_DENIED")
