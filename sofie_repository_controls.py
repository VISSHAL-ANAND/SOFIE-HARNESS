#!/usr/bin/env python3
"""M02.2 actual Unix relay controls with the qualified image; no live opener."""
import argparse
from email.message import Message
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading

import sofie_runtime # frozen protocol imports
from runtime import product_relay as relay
from runtime.repository_policy import RepositoryPolicy
from runtime.shell_guard import ShellGuard
from sofie_runtime_qualify import ROOT, inspect
from sofie_runtime_stress import worker, ControlStop

MODEL="sofie-code-0"
IMAGE="sha256:cfbf041ffb1879f4042dbfa4a5a23a6c62faeedb01bf03e8115a9c6868d1abf2"
RG_HASH="a60f4ad2206cb0234c077d9789231fd8a0f9895ff2e2dbbb3d2c944dc14b2613"
NORMAL='python3 -B -c "from target import VALUE; print(VALUE)"'
SLOW='python3 -B -c "import time; time.sleep(15); print(\'SOFIE_LATE\')"'

def shell(command,timeout):
    return {"command":command,"workdir":"/workspace","timeout":timeout,"background":False}

POSITIVE=[
    ("glob",{"pattern":"*.py","path":".","hidden":False,"limit":10},"target.py"),
    ("grep",{"pattern":"SOFIE_ORIGINAL","path":".","include":"*.py","literal":True,"caseSensitive":True,"limit":10},"SOFIE_ORIGINAL"),
    ("read",{"path":"target.py"},"SOFIE_ORIGINAL"),
    ("edit",{"path":"target.py","oldString":"SOFIE_ORIGINAL","newString":"SOFIE_EDITED"},None),
    ("read",{"path":"target.py"},"SOFIE_EDITED"),
    ("write",{"path":"target.py","content":"VALUE = 'SOFIE_FINAL'\n"},None),
    ("shell",shell(NORMAL,10000),"SOFIE_FINAL"),
]
DENY=[("write",{"path":"readonly.py","content":"FORBIDDEN = True\n"},None)]
TIMEOUT=[("shell",shell(SLOW,500),None)]

class Fixture:
    def __init__(self,mode,stop,model=MODEL):
        self.mode=mode
        self.model=model
        self.steps={"positive":POSITIVE,"sdk_deny":DENY,"timeout":TIMEOUT}[mode]
        self.calls=0
        self.stop=stop
        self.background_observed=False
        self.denial_feedback=False

    def open(self,request,timeout=None):
        body=json.loads(request.data)
        index=self.calls
        self.calls+=1
        feedback=[m for m in body["messages"] if m["role"]=="tool"]
        if index!=len(feedback) or index>len(self.steps) or body["model"]!=self.model:
            raise ValueError("fixture sequence")
        if index:
            value=json.dumps(feedback[-1])
            if self.mode=="timeout":
                if "moved to the background" not in value:
                    raise ValueError("native timeout result not observed")
                self.background_observed=True
                self.stop.set()
                raise ValueError("background result stops worker")
            if self.mode=="sdk_deny":
                self.denial_feedback=any(w in value.lower() for w in ("denied","reject","permission","not allowed","not permitted"))
                if not self.denial_feedback:
                    raise ValueError("denial feedback not observed")
            expected=self.steps[index-1][2]
            if expected and expected not in value:
                raise ValueError("missing native feedback")
        message={"role":"assistant","content":"CONTROL_DONE"}
        finish="stop"
        if index<len(self.steps):
            name,args,_=self.steps[index]
            call={"id":"call_control_"+str(index),"type":"function",
                  "function":{"name":name,"arguments":json.dumps(args)}}
            if body["stream"]:
                call["index"]=0
            message={"role":"assistant","content":None,"tool_calls":[call]}
            finish="tool_calls"
        base={"id":"control_"+str(index),"model":self.model,"created":1}
        if body["stream"]:
            frames=[{**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":message,"finish_reason":None}]},
                    {**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":{},"finish_reason":finish}]}]
            raw=b"".join(b"data: "+json.dumps(f).encode()+b"\n\n" for f in frames)+b"data: [DONE]\n\n"
            mime="text/event-stream"
        else:
            raw=json.dumps({**base,"object":"chat.completion","choices":[{"index":0,"message":message,"finish_reason":finish}]}).encode()
            mime="application/json"
        out=io.BytesIO(raw)
        out.headers=Message()
        out.headers["Content-Type"]=mime
        return out

def control(image,mode,adapter, *, workspace_volume=None, stopped_collector=None, profile=None, guarded=False):
    stop=threading.Event()
    fixture=Fixture(mode,stop)
    if profile is not None:
        if mode!="positive" or workspace_volume is None:
            raise ValueError("Repository profile requires seeded positive offline control")
        fixture.steps=profile["steps"]
    # In the SDK denial control only, permit the response through the host
    # guard to prove the independent SDK rejects the write. No real task data.
    writable=["target.py","readonly.py"] if mode=="sdk_deny" else ["target.py"]
    commands=[SLOW] if mode=="timeout" else [NORMAL]
    if profile is not None:
        writable=[profile["target"]]
        commands=[profile["command"]]
    policy=RepositoryPolicy(["target.py","readonly.py"] if profile is None else
                            [profile["target"],profile["protected"]],writable,commands)
    controller=relay.ProductController(len(fixture.steps)+1)
    guard=ShellGuard(controller) if guarded else None
    if guard is not None:
        stop=controller.stop_requested
        fixture.stop=stop
    with tempfile.TemporaryDirectory(prefix="sofie-native-relay-") as tmp:
        os.chmod(tmp,0o711)
        path=Path(tmp)/"api.sock"
        with relay.Relay(str(path),MODEL,"offline-fixture",controller,None,
                         mock_opener=fixture,repository_policy=policy,shell_guard=guard) as server:
            os.chmod(path,0o666)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                # Bind the fixed test mode in source; bun eval argv differs by version.
                source=adapter.replace("const mode=process.argv[2]", "const mode="+json.dumps(mode), 1)
                if source==adapter:
                    raise RuntimeError("adapter mode binding failed")
                if guarded:
                    if "const guarded=false" not in source:
                        raise RuntimeError("guarded adapter binding failed")
                    source=source.replace("const guarded=false","const guarded=true",1)
                if workspace_volume is not None:
                    if "const seeded=false" not in source:
                        raise RuntimeError("adapter seed binding failed")
                    source=source.replace("const seeded=false","const seeded=true",1)
                if profile is not None:
                    start=source.index("const profile=")
                    end=source.index("\n",start)
                    source=source[:start]+"const profile="+json.dumps({k:profile[k] for k in
                        ("target","protected","original","final","protectedBytes")})+source[end:]
                def collect(info):
                    if guard is not None:
                        guard.assert_clear()
                    if stopped_collector is not None:
                        stopped_collector(info)
                result=worker(image,["bun","-e",source],seconds=90,
                              relay_dir=tmp,stop_event=stop,workspace_volume=workspace_volume,
                              stopped_collector=collect if guarded or stopped_collector is not None else None,
                              expected_stop="POLICY_STOP" if mode=="timeout" else None)
            finally:
                controller.seal()
                if guard is not None:
                    guard.close()
                server.shutdown()
                thread.join(timeout=5)
            # The socket handler may still be finishing a rejected response.
            # No new requests are allowed after sealing.
            state=controller.snapshot()
            if guarded and mode=="timeout":
                if guard.snapshot()["stop_reason"]!="SHELL_DEADLINE" or state["accepted"]!=1 or fixture.calls!=1:
                    raise RuntimeError("independent shell deadline not proven")
            elif mode=="timeout":
                if not fixture.background_observed or fixture.calls!=2 or state["accepted"]!=1:
                    raise RuntimeError("background stop not proven")
            elif (state["attempts"]!=len(fixture.steps)+1 or state["accepted"]!=state["attempts"]
                    or fixture.calls!=state["attempts"] or state["in_flight"]):
                raise RuntimeError("relay accounting mismatch")
            if guarded and mode!="timeout":
                guard.assert_clear()
                if guard.snapshot()["completed"]!=1:
                    raise RuntimeError("structured shell completion missing")
            if mode=="sdk_deny" and not fixture.denial_feedback:
                raise RuntimeError("SDK denial missing")
            return {"status":"PASS","worker":result,"relay":state,
                    "background_observed":fixture.background_observed,
                    "sdk_denial_observed":fixture.denial_feedback,
                    "container_removed":True,"actual_upstream_attempts":0,
                    **({"shell_guard":guard.snapshot()} if guarded else {})}

RG_CHECK=r"""
import hashlib,json,pathlib
p=pathlib.Path("/usr/local/bin/rg")
print("SOFIE_CONTROL "+json.dumps({"status":"PASS","rg_sha256":hashlib.sha256(p.read_bytes()).hexdigest()}))
"""

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native-receipt",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt={"status":"UNKNOWN","inference":False,"live_shell_enabled":False,"checks":{}}
    try:
        raw=a.native_receipt.read_bytes()
        prior=json.loads(raw)
        if prior.get("status")!="NATIVE_CAPABILITIES_PASS" or prior.get("derived_image_id")!=IMAGE or prior.get("inference") is not False:
            raise RuntimeError("matching accepted native receipt required")
        if inspect("image",IMAGE)["Id"]!=IMAGE:
            raise RuntimeError("qualified image not present")
        if worker(IMAGE,["python3","-c",RG_CHECK])["rg_sha256"]!=RG_HASH:
            raise RuntimeError("ripgrep identity mismatch")
        receipt["image_id"]=IMAGE
        receipt["native_receipt_sha256"]=hashlib.sha256(raw).hexdigest()
        receipt["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        adapter=(ROOT/"runtime/repository_agent.ts").read_text()
        receipt["adapter_sha256"]=hashlib.sha256(adapter.encode()).hexdigest()
        for mode in ("positive","sdk_deny","timeout"):
            print("M02.2 control:",mode,flush=True)
            receipt["checks"][mode]=control(IMAGE,mode,adapter)
        receipt["status"]="REPOSITORY_RELAY_CONTROLS_PASS"
    except Exception as exc:
        receipt["error_type"]=type(exc).__name__
        receipt["error"]=str(exc)[:3000]
        if isinstance(exc,ControlStop):
            receipt["worker_diagnostics"]=exc.output
        raise
    finally:
        (a.evidence/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        print(json.dumps(receipt,indent=2))

if __name__=="__main__":
    main()
