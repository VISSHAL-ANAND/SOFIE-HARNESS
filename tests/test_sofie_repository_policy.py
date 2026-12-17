"""Offline M02.2 policy and real host Unix relay tests; no API or Docker."""
from email.message import Message
import http.client
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest

import sofie_runtime
from runtime import product_relay as relay
from runtime.repository_policy import RepositoryPolicy, TOOLS

MODEL="sofie-code-0"
CMD="python3 -c 'print(1)'"

def policy():
    return RepositoryPolicy(["src/app.py","src/helper.py"],["src/app.py"],[CMD])

def request(**overrides):
    body={"model":MODEL,"messages":[{"role":"user","content":"control"}],"stream":False,
          "tools":[{"type":"function","function":{"name":n}} for n in sorted(TOOLS)]}
    body.update(overrides)
    return json.dumps(body).encode()

def response(name="read",args=None,model=MODEL):
    args={"path":"src/app.py"} if args is None else args
    return json.dumps({"model":model,"choices":[{"index":0,"finish_reason":"tool_calls","message":{
        "role":"assistant","tool_calls":[{"id":"call1","type":"function",
        "function":{"name":name,"arguments":json.dumps(args)}}]}}]}).encode()

class UnixHTTP(http.client.HTTPConnection):
    def __init__(self,path):
        super().__init__("localhost",timeout=5)
        self.path=path
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(self.path)

class Fixture:
    def __init__(self,payload):
        self.payload=payload
        self.calls=0
    def open(self,request,timeout=None):
        self.calls+=1
        result=io.BytesIO(self.payload)
        result.headers=Message()
        result.headers["Content-Type"]="application/json"
        return result

class RepositoryPolicyTests(unittest.TestCase):
    def test_all_six_native_arguments(self):
        p=policy()
        cases={"read":{"path":"/workspace/src/app.py"},
               "glob":{"pattern":"*.py","path":"src","limit":10},
               "grep":{"pattern":"x","path":"src/helper.py","literal":True},
               "edit":{"path":"src/app.py","oldString":"a","newString":"b"},
               "write":{"path":"src/app.py","content":"x"},
               "shell":{"command":CMD,"workdir":"/workspace","timeout":10000,"background":False}}
        for name,args in cases.items():
            with self.subTest(name=name):
                self.assertEqual(p.validate(response(name,args),False),1)

    def test_denied_paths_mutations_and_unknown_tool(self):
        p=policy()
        for name,args in (("read",{"path":"/etc/passwd"}),("read",{"path":"src/../app.py"}),
                          ("write",{"path":"src/helper.py","content":"x"}),("write",{"path":"src/new.py","content":"x"}),
                          ("glob",{"pattern":"*","path":"/tmp"}),("glob",{"pattern":"*","hidden":True}),
                          ("grep",{"pattern":"x","path":".git"}),("webfetch",{"url":"x"})):
            with self.subTest(name=name,args=args),self.assertRaises(ValueError):
                p.validate(response(name,args),False)

    def test_typed_arguments(self):
        p=policy()
        for name,args in (("read",{"path":"src/app.py","limit":True}),("read",{"path":"src/app.py","offset":0}),
                          ("edit",{"path":"src/app.py","oldString":"x","newString":"x"}),
                          ("write",{"path":"src/app.py","content":5}),("grep",{"pattern":"x","literal":"yes"}),
                          ("glob",{"pattern":"*","extra":1})):
            with self.subTest(name=name,args=args),self.assertRaises(ValueError):
                p.validate(response(name,args),False)

    def test_shell_denials(self):
        p=policy()
        base={"command":CMD,"workdir":"/workspace","timeout":10000,"background":False}
        for edit in ({"background":True},{"timeout":30001},{"timeout":True},{"workdir":"/"},
                     {"command":"sleep 30 &"},{"command":CMD+"; pwd"}):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                p.validate(response("shell",{**base,**edit}),False)
        with self.assertRaises(ValueError):
            p.validate(response("shell",{"command":CMD}),False)

    def test_request_identity_and_inventory(self):
        p=policy()
        body=p.prepare(request(max_tokens=99999),MODEL)
        self.assertEqual(body["max_tokens"],4096)
        self.assertFalse(body["parallel_tool_calls"])
        for raw in (request(model="external"),request(tools=[]),request(n=True),
                    request(max_tokens=0),request(max_tokens=True)):
            with self.assertRaises(ValueError):
                p.prepare(raw,MODEL)

    def test_strict_json_and_serial_tools(self):
        p=policy()
        raw=json.loads(response())
        calls=raw["choices"][0]["message"]["tool_calls"]
        calls.append(calls[0])
        with self.assertRaises(ValueError):
            p.validate(json.dumps(raw).encode(),False)
        raw=json.loads(response())
        raw["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]='{"path":"src/app.py","path":"src/helper.py"}'
        with self.assertRaises(ValueError):
            p.validate(json.dumps(raw).encode(),False)

    def test_stream_fragments_and_terminator(self):
        p=policy()
        chunks=[{"choices":[{"delta":{"tool_calls":[{"index":0,"id":"a","function":{"name":"read","arguments":'{"pa'}}]}}]},
                {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":'th":"src/app.py"}'}}]}}]}]
        raw=b"".join(b"data: "+json.dumps(c).encode()+b"\n\n" for c in chunks)
        self.assertEqual(p.validate(raw+b"data: [DONE]\n\n",True),1)
        with self.assertRaises(ValueError):
            p.validate(raw,True)
        with self.assertRaises(ValueError):
            p.validate(raw+b"data: [DONE]\n\n"+raw,True)

    def test_repository_profile_refuses_live_transport(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                relay.Relay(str(Path(d)/"api.sock"),MODEL,"fixture",relay.ProductController(2),
                            None,repository_policy=policy())

    def exercise(self,payload,requests,cap=2):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"api.sock")
            c=relay.ProductController(cap)
            fixture=Fixture(payload)
            with relay.Relay(path,MODEL,"fixture",c,None,mock_opener=fixture,repository_policy=policy()) as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    statuses=[]
                    for body in requests:
                        con=UnixHTTP(path)
                        try:
                            con.request("POST",relay.baseline.PATH,body,{"Content-Type":"application/json"})
                            res=con.getresponse()
                            statuses.append(res.status)
                            res.read()
                        finally:
                            con.close()
                    return statuses,c.snapshot(),fixture.calls,server.invalid_requests
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_actual_relay_admission_and_budget(self):
        statuses,s,calls,invalid=self.exercise(response(),[request(model="external"),request(),request()],cap=1)
        self.assertEqual(statuses,[400,200,429])
        self.assertEqual((s["accepted"],s["attempts"],calls,invalid),(1,1,1,1))
        self.assertEqual(s["stop_reason"],"REQUEST_BUDGET_EXHAUSTED")

    def test_actual_relay_rejects_unapproved_response_and_seals_circuit(self):
        statuses,s,calls,_=self.exercise(response("write",{"path":"src/helper.py","content":"x"}),
                                         [request(),request(),request()],cap=8)
        self.assertEqual(statuses,[502,502,429])
        self.assertEqual((s["response_rejected"],s["accepted"],calls),(2,0,2))
        self.assertEqual(s["stop_reason"],"REPEATED_UPSTREAM_FAILURE")

    def test_actual_relay_rejects_wrong_response_model(self):
        statuses,s,calls,_=self.exercise(response(model="external"),[request()])
        self.assertEqual(statuses,[502])
        self.assertEqual(s["requests"][0]["reason"],"MODEL_IDENTITY")
        self.assertEqual(calls,1)
