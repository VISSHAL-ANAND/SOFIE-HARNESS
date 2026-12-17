"""Common M03 CLI gateway profile, using existing relay and shell guard.

Only offline construction is exposed at this stage. The seventh advertised
tool is deliberately not in RepositoryPolicy's execution allowlist.
"""
import json
import threading

import sofie_runtime  # initialize the existing pinned protocol import path
from runtime import product_relay as relay
from runtime.repository_policy import RepositoryPolicy, strict_json
from runtime.benchmark_cli_fixture import catalog

CATALOG="59a11720255ad74fe2b64220fb086a428d5f19b2da60c2d73126ba8cbb023935"
MODEL="sofie-code-0"
POST_DENIAL_SECONDS=20

class MatchedController(relay.ProductController):
    def __init__(self,cap,arm):
        if arm not in ("A","B") or cap not in (2,4,6): raise ValueError("comparison profile")
        super().__init__(cap,serial=True)
        self.arm=arm
        self.budget_timer=None
        self.budget_delivered=False

    def reserve(self):
        with self.lock:
            if not self.sealed and not self.stop_requested.is_set() and len(self.reservations)>=self.max_requests:
                self.denied+=1
                if self.stop_reason is None: self.stop_reason="REQUEST_BUDGET_EXHAUSTED"
                return None
            return super().reserve()

    def denial_delivered(self):
        with self.lock:
            if self.stop_reason!="REQUEST_BUDGET_EXHAUSTED" or self.budget_delivered: return
            self.budget_delivered=True
            if self.arm=="B":
                self.stop_requested.set()
            else:
                self.budget_timer=threading.Timer(POST_DENIAL_SECONDS,self.stop_requested.set)
                self.budget_timer.daemon=True;self.budget_timer.start()

    def fail(self,reason):
        with self.lock:
            if self.stop_reason is None: self.stop_reason=reason
            self.stop_requested.set()

    def close(self):
        with self.lock:
            self.seal()
            if self.budget_timer: self.budget_timer.cancel()

class MatchedPolicy(RepositoryPolicy):
    def __init__(self,files,writable,commands,controller,prompt):
        super().__init__(files,writable,commands)
        self.controller=controller
        self.prompt=prompt
        self.request_settings=[]

    def prepare(self,raw,model):
        try:
            b=strict_json(raw)
            if model!=MODEL or catalog(b.get("tools"))["sha256"]!=CATALOG:
                raise ValueError("matched catalog/model")
            if b.get("stream") is not True or b.get("max_completion_tokens")!=4096:
                raise ValueError("matched stream/output")
            if b.get("temperature") is not None or b.get("top_p") is not None:
                raise ValueError("unexpected CLI sampling override")
            def contains(value):
                if isinstance(value,str): return self.prompt in value
                if isinstance(value,list): return any(contains(x) for x in value)
                if isinstance(value,dict): return any(contains(x) for x in value.values())
                return False
            if not any(m.get("role")=="user" and contains(m.get("content")) for m in b.get("messages",[])):
                raise ValueError("task mismatch")
            # Validate the existing six-tool typed policy without dropping the
            # identical advertised seventh tool from either outgoing catalog.
            six=[x for x in b["tools"] if x["function"]["name"]!="opencode_worktree_remove"]
            prepared=super().prepare(json.dumps({**b,"tools":six}).encode(),model)
            prepared.update(tools=b["tools"],temperature=0,top_p=1,max_tokens=4096)
            prepared.pop("seed",None)
            self.request_settings.append({"catalog_sha256":CATALOG,"temperature":0,"top_p":1,
                                          "max_tokens":4096,"stream":True,"parallel_tool_calls":False})
            return prepared
        except (ValueError,TypeError,KeyError,AttributeError):
            self.controller.fail("MATCHED_REQUEST_REJECTED")
            raise

    def calls(self,raw,stream):
        try:
            return super().calls(raw,stream)
        except (ValueError,TypeError,KeyError,AttributeError,IndexError):
            self.controller.fail("MATCHED_TOOL_REJECTED")
            raise

    def arguments(self,name,args):
        super().arguments(name,args)
        if name=="shell" and (args["timeout"]>10000 or args["workdir"] not in ("/workspace",".")):
            raise ValueError("matched shell limits")

class MatchedHandler(relay.Handler):
    def local_reject(self,status,label):
        if status==429 and self.server.controller.stop_reason=="REQUEST_BUDGET_EXHAUSTED":
            try:
                return self.answer(429,b'{"error":{"message":"Request budget exhausted","type":"rate_limit_error","code":"rate_limit_exceeded"}}')
            finally:
                self.server.controller.denial_delivered()
        self.server.controller.fail("MATCHED_RELAY_REJECTED")
        return super().local_reject(status,label)

class MatchedRelay(relay.Relay):
    def __init__(self,path,controller,policy,guard,fixture):
        if fixture is None: raise ValueError("live matched relay not authorized")
        super().__init__(path,MODEL,"offline-fixture",controller,None,
                         mock_opener=fixture,repository_policy=policy,shell_guard=guard)
        # Reuse the same underlying product transport and validation stages.
        # The subclass changes denial reporting/watchdog only.
        self.RequestHandlerClass=MatchedHandler
