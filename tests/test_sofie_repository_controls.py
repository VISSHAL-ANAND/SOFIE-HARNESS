"""Credential-free checks for the M02.2 stop-aware supervisor and fixtures."""
import json
import sys
import threading
import unittest
from urllib.request import Request

from sofie_runtime_stress import bounded, ControlStop
from sofie_repository_controls import Fixture, MODEL, NORMAL, SLOW
from runtime.repository_policy import RepositoryPolicy, TOOLS

class RepositoryControlTests(unittest.TestCase):
    def test_policy_stop_before_worker_completes(self):
        stop=threading.Event()
        stop.set()
        with self.assertRaisesRegex(ControlStop,"POLICY_STOP"):
            bounded([sys.executable,"-c","import time; time.sleep(10)"],seconds=3,stop_event=stop)

    def test_bounded_normal_and_output(self):
        rc,out=bounded([sys.executable,"-c","print('ok')"],seconds=3)
        self.assertEqual((rc,out.strip()),(0,"ok"))
        with self.assertRaisesRegex(ControlStop,"OUTPUT_LIMIT"):
            bounded([sys.executable,"-c","print('x'*4096)"],seconds=3,limit=128)

    def body(self,feedback=()):
        return {"model":MODEL,"stream":True,"messages":[{"role":"user","content":"control"}]+
                [{"role":"tool","content":v} for v in feedback],
                "tools":[{"type":"function","function":{"name":n}} for n in sorted(TOOLS)]}

    def test_fixture_timeout_stops_before_next_response(self):
        stop=threading.Event()
        fixture=Fixture("timeout",stop)
        policy=RepositoryPolicy(["target.py","readonly.py"],["target.py"],[SLOW])
        def req(body):
            return Request("https://invalid.example/",json.dumps(body).encode())
        with fixture.open(req(self.body())) as response:
            self.assertEqual(policy.validate(response.read(),True),1)
        self.assertFalse(stop.is_set())
        with self.assertRaisesRegex(ValueError,"background result stops worker"):
            fixture.open(req(self.body(["Command moved to the background (shell ID: fixture)."])))
        self.assertTrue(stop.is_set())
        self.assertTrue(fixture.background_observed)
        self.assertEqual(fixture.calls,2)

    def test_positive_fixture_validates_every_scripted_tool(self):
        fixture=Fixture("positive",threading.Event())
        p=RepositoryPolicy(["target.py","readonly.py"],["target.py"],[NORMAL])
        feedback=[]
        for _,_,expected in fixture.steps:
            request=Request("https://invalid.example/",json.dumps(self.body(feedback)).encode())
            with fixture.open(request) as response:
                self.assertEqual(p.validate(response.read(),True),1)
            feedback.append(expected or "ok")
        request=Request("https://invalid.example/",json.dumps(self.body(feedback)).encode())
        with fixture.open(request) as response:
            self.assertEqual(p.validate(response.read(),True),0)
        self.assertEqual(fixture.calls,8)
