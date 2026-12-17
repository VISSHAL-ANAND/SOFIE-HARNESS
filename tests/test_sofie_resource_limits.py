"""Actual local socket relay and deterministic clock controls, no upstream."""
import http.client
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request

import sofie_runtime as runtime
from runtime import product_relay as relay
from runtime.resource_limits import ResourceLimits

class Clock:
    now=0.0
    def __call__(self): return self.now

def controller(steps=2,tools=2,ms=1000):
    clock=Clock()
    return relay.ProductController(4,serial=True,limits=ResourceLimits(steps,tools,ms),clock=clock),clock

class ResourceTests(unittest.TestCase):
    def test_invalid_and_unqualified_provider_bounds(self):
        for args in ((True,1,1),(0,1,1),(1,0,1),(1,1,0),(1,1,1,50)):
            with self.subTest(args=args),self.assertRaises(ValueError): ResourceLimits(*args)
        with self.assertRaises(ValueError): relay.ProductController(4,limits=ResourceLimits(1,1,100))

    def test_step_limit_charges_failed_requests(self):
        c,_=controller(steps=1)
        self.assertEqual(c.reserve(),1)
        c.settle(1,"transport_error")
        self.assertIsNone(c.reserve())
        self.assertEqual(c.stop_reason,"MODEL_STEP_BUDGET_EXHAUSTED")
        self.assertEqual(c.snapshot()["resource_profile"]["model_steps_admitted"],1)

    def test_tool_slots_are_atomic_and_not_refunded(self):
        c,_=controller(tools=2)
        self.assertEqual(c.reserve(),1)
        self.assertIsNone(c.authorize_response(1,2))
        c.settle(1,"accepted")
        self.assertEqual(c.reserve(),2)
        self.assertEqual(c.authorize_response(2,1),"TOOL_SLOT_BUDGET_EXHAUSTED")
        c.settle(2,"response_rejected")
        self.assertEqual(c.snapshot()["resource_profile"]["tool_slots_admitted"],2)
        self.assertTrue(c.stop_requested.is_set())

    def test_deadline_blocks_admission_and_late_response(self):
        c,clock=controller()
        self.assertEqual(c.reserve(),1)
        clock.now=0.5
        self.assertEqual(c.transport_timeout(90),0.5)
        clock.now=1.0
        self.assertEqual(c.authorize_response(1,0),"RESOURCE_DEADLINE")
        c.settle(1,"response_rejected")
        self.assertIsNone(c.reserve())

    def test_invalid_count_and_duplicate_admission(self):
        for value in (None,True,-1,9):
            c,_=controller()
            self.assertEqual(c.reserve(),1)
            self.assertEqual(c.authorize_response(1,value),"RESOURCE_RESPONSE_INVALID")
        c,_=controller()
        c.reserve();self.assertIsNone(c.authorize_response(1,1))
        self.assertEqual(c.authorize_response(1,1),"RESOURCE_RESPONSE_INVALID")
        self.assertEqual(c.snapshot()["resource_profile"]["tool_slots_admitted"],1)

    def test_live_resource_profile_fails_closed(self):
        c,_=controller()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                relay.Relay(str(Path(tmp)/"sock"),"sofie-code-0","fixture",c,lambda a,b:0)
            self.assertFalse((Path(tmp)/"sock").exists())

    def test_actual_socket_rejects_second_tool_before_delivery(self):
        c,_=controller(steps=4,tools=1)
        fixture=runtime.Mock("sofie-code-0","app.py")
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"sock")
            with relay.Relay(path,"sofie-code-0","fixture",c,
                    lambda raw,stream:runtime.validate_scoped_response(raw,stream,["app.py"],["app.py"]),
                    mock_opener=fixture) as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                def send(messages):
                    data=json.dumps({"model":"sofie-code-0","messages":messages,"stream":True}).encode()
                    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
                        sock.settimeout(5);sock.connect(path)
                        sock.sendall(("POST "+relay.baseline.PATH+" HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: "+str(len(data))+"\r\nConnection: close\r\n\r\n").encode()+data)
                        response=http.client.HTTPResponse(sock);response.begin()
                        return response.status,response.read()
                try:
                    msg=[{"role":"user","content":"fixture"}]
                    status,body=send(msg);self.assertEqual(status,200)
                    self.assertIn(b"tool_calls",body)
                    msg+=[{"role":"assistant","content":""},{"role":"tool","content":"fixture"}]
                    status,body=send(msg);self.assertEqual(status,502)
                    self.assertNotIn(b'"tool_calls"',body)
                    self.assertIn(b"TOOL_SLOT_BUDGET_EXHAUSTED",body)
                    self.assertEqual(fixture.step,2)
                    self.assertEqual(c.snapshot()["resource_profile"]["tool_slots_admitted"],1)
                    self.assertEqual(c.snapshot()["response_rejected"],1)
                finally:
                    server.shutdown();thread.join(5)
