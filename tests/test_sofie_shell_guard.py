import json
import unittest

import sofie_runtime
from runtime.product_relay import ProductController
from runtime.shell_guard import ShellGuard

def call(timeout=10000):
    return [{"name":"shell","id":"call_test","arguments":json.dumps({"timeout":timeout,"background":False})}]

class ShellGuardTests(unittest.TestCase):
    def setUp(self):
        self.controller=ProductController(5)
        self.guard=ShellGuard(self.controller)
        self.addCleanup(self.guard.close)

    def test_structured_completion_and_multiple_serial_calls(self):
        for _ in range(2):
            token=self.guard.arm(call())
            self.assertFalse(self.guard.ready())
            self.guard.complete({"token":token,"id":"call_test","status":"completed"})
            self.guard.assert_clear()
        self.assertEqual(self.guard.snapshot()["completed"],2)

    def test_deadline_independent_of_feedback(self):
        self.guard.arm(call(20))
        self.assertTrue(self.controller.stop_requested.wait(2))
        self.assertEqual(self.guard.snapshot()["stop_reason"],"SHELL_DEADLINE")
        self.assertIsNone(self.controller.reserve())

    def test_wrong_or_background_completion_stops(self):
        token=self.guard.arm(call())
        with self.assertRaises(ValueError):
            self.guard.complete({"token":token,"id":"call_test","status":"running"})
        self.assertTrue(self.controller.stop_requested.is_set())

    def test_unresolved_cannot_collect(self):
        self.guard.arm(call())
        with self.assertRaises(ValueError):
            self.guard.assert_clear()
        self.assertTrue(self.controller.stop_requested.is_set())
