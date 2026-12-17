#!/usr/bin/env python3
"""M02.6 one explicitly authorized, pinned public-repository SOFIE smoke.

Default is credential-free. --live performs the same offline preflight first,
then asks for scoped disclosure, quota authorization and a hidden credential.
The general scheduler remains offline-only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_disclosure as disclosure
import sofie_git_snapshot as snap
import sofie_runtime
import sofie_verifier as verifier
from sofie_engine import credential
from sofie_candidate_controls import workspace, stopped_collect, PROJECT
from sofie_repository_controls import IMAGE, Fixture, shell
from sofie_runtime_qualify import ROOT, inspect
from sofie_runtime_stress import worker
from runtime import product_relay as relay
from runtime.repository_policy import RepositoryPolicy
from runtime.shell_guard import ShellGuard

MODEL="sofie-code-0"
PUBLIC_URL="https://github.com/pypa/sampleproject.git"
BASE_COMMIT="621e4974ca25ce531773def586ba3ed8e736b3fc"
BASE_TREE="c7d439931f56fa21023a7a0e615b91f5699c1827"
TARGET="src/sample/simple.py"
PROTECTED="tests/test_simple.py"
MAX_REQUESTS=6
OUTPUT_CAP=4096
COMMAND="python3 -I -B -c \"import ast,pathlib;ast.parse(pathlib.Path('src/sample/simple.py').read_text());print('SYNTAX_OK')\""
TASK=("Implement add_two(number) in src/sample/simple.py, returning number + 2. "
      "Preserve add_one and all other existing files. Use native read then edit or write, "
      "then run this exact approved shell command: "+COMMAND+". "
      "For shell use workdir /workspace, timeout 10000, background false. "
      "Use one tool call per response. Finish after checking syntax. "
      "Do not modify tests, access external resources or run any other command.")
SHELL_REVISION="f443accc758420852a055d2f8a9dc94eeb748397"
SHELL_ADAPTER="12235b166b8fceefaf9dc1c60f9de89433a8baafe1a1a7ab2d26c0d1cb06d6da"
OFFLINE_DIGEST="89b5805b1cdfa68e87e6be1a2d5734be5900af8c82b7bcba7e1694df48f7fbf7"

def require(ok,label):
    snap.require(ok,label)

class BoundedPolicy(RepositoryPolicy):
    def prepare(self,raw,model):
        require(model==MODEL,"model mismatch")
        body=super().prepare(raw,model)
        body["max_tokens"]=min(body["max_tokens"],OUTPUT_CAP)
        return body

    def arguments(self,name,args):
        super().arguments(name,args)
        if name=="shell":
            require(args["workdir"] in ("/workspace",".") and args["timeout"]<=10000,
                    "bounded shell arguments")

def validate_receipts(shell_path,offline_path):
    raw=shell_path.read_bytes()
    sh=json.loads(raw)
    checks=sh.get("checks",{})
    p=checks.get("positive",{});t=checks.get("timeout",{})
    require(sh.get("status")=="SHELL_SUPERVISOR_CONTROLS_PASS" and sh.get("image_id")==IMAGE
            and sh.get("harness_commit")==SHELL_REVISION and sh.get("adapter_sha256")==SHELL_ADAPTER
            and sh.get("model_requests")==0 and p.get("container_removed") is True
            and p.get("shell_guard")=={"admitted":1,"completed":1,"pending":False,"stop_reason":None}
            and t.get("container_removed") is True and t.get("shell_guard",{}).get("stop_reason")=="SHELL_DEADLINE"
            and t.get("relay",{}).get("attempts")==1,"matching shell qualification required")
    offline_raw=offline_path.read_bytes()
    off=json.loads(offline_raw)
    require(snap.sha(offline_raw)==OFFLINE_DIGEST
            and off.get("status")=="REPOSITORY_OFFLINE_ACCEPTANCE_PASS"
            and off.get("model_requests")==0,"matching M02.6 offline receipt required")
    return {"shell_receipt_sha256":snap.sha(raw),"offline_receipt_sha256":snap.sha(offline_raw)}

def fetch_public(root):
    root.mkdir(mode=0o700)
    env=snap.git_environment()
    def run(*args,network=False):
        e={**env}
        if network:
            e["GIT_ALLOW_PROTOCOL"]="https"
        subprocess.run(["git","-C",str(root),*args],env=e,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45)
    run("init","-q","--template=","--object-format=sha1")
    run("fetch","--no-tags","--depth=1",PUBLIC_URL,BASE_COMMIT,network=True)
    base=snap.capture(root,BASE_COMMIT)
    require(base.tree==BASE_TREE,"public project tree mismatch")
    return base

def bind_adapter(base):
    files={e.path:e.data for e in base.entries}
    profile={"target":TARGET,"protected":PROTECTED,"original":files[TARGET].decode(),
             "final":"","protectedBytes":files[PROTECTED].decode()}
    source=(ROOT/"runtime/repository_agent.ts").read_text()
    replacements=(
        ('const mode=process.argv[2]','const mode="bounded"'),
        ('const seeded=false','const seeded=true'),
        ('const guarded=false','const guarded=true'),
        ('const model = {providerID:"sofie-live",id:"sofie-code-0"}',
         'const model = {providerID:"sofie-live",id:'+json.dumps(MODEL)+'}'),
    )
    for old,new in replacements:
        require(source.count(old)==1,"adapter binding mismatch")
        source=source.replace(old,new,1)
    for name,value in (("profile",profile),("task",TASK)):
        prefix="const "+name+"="
        start=source.index(prefix)
        end=source.index("\n",start)
        source=source[:start]+prefix+json.dumps(value)+source[end:]
    return source

def mock_fixture(controller,base):
    fixture=Fixture("positive",controller.stop_requested,MODEL)
    original=next(e.data.decode() for e in base.entries if e.path==TARGET)
    fixture.steps=[
        ("read",{"path":TARGET},"add_one"),
        ("edit",{"path":TARGET,"oldString":original,
                 "newString":original+"\n\ndef add_two(number):\n    return number + 2\n"},None),
        ("shell",shell(COMMAND,10000),"SYNTAX_OK"),
    ]
    return fixture

def evaluator():
    # Operator-owned functional tests, not source text matching.
    code=("import runpy; m=runpy.run_path('src/sample/simple.py'); "
          "a=m['add_one']; b=m['add_two']; "
          "assert callable(a) and callable(b); "
          "assert all(a(x)==x+1 and b(x)==x+2 for x in range(-30,31)); "
          "assert b(1.25)==3.25 and a(-1.5)==-0.5; "
          "print('FUNCTIONAL_OK')")
    return {"schema":"repository-evaluator/v1","image_id":PROJECT,"commands":[{
        "id":"C1","argv":["/usr/local/bin/python3","-I","-B","-c",code],
        "timeout":5,"returncode":0,
        "stdout_sha256":hashlib.sha256(b"FUNCTIONAL_OK\n").hexdigest()}]}

def attempt(base,parent,operation,*,key=None,grant=None,record):
    controller=relay.ProductController(MAX_REQUESTS,serial=True)
    guard=ShellGuard(controller)
    fixture=mock_fixture(controller,base) if key is None else None
    # The full public tree is visible only in the isolated workspace; relay
    # permits exact paths for the approved task, and only one shell command.
    policy=BoundedPolicy([TARGET,PROTECTED],[TARGET],[COMMAND])
    source=bind_adapter(base)
    record.update(model=MODEL,attempt_id=operation,budget={"requests":MAX_REQUESTS,
        "requested_output_per_request":OUTPUT_CAP,"request_body_max_bytes":131072,
        "worker_seconds":180},actual_upstream_attempts=0,worker_removed=False,
        workspace_removed=False,correctness="UNKNOWN")
    data={}
    try:
        with workspace(base,operation) as (volume,keeper,kid):
            if key is not None:
                record["disclosure"]=disclosure.assert_authorized(base,grant,MODEL,operation)
            with tempfile.TemporaryDirectory(prefix="sofie-bounded-relay-") as tmp:
                os.chmod(tmp,0o711)
                path=Path(tmp)/"api.sock"
                with relay.Relay(str(path),MODEL,key or "offline-fixture",controller,None,
                                 mock_opener=fixture,repository_policy=policy,
                                 shell_guard=guard,bounded_repository=True) as server:
                    os.chmod(path,0o666)
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    try:
                        def collect(info):
                            controller.seal()
                            guard.assert_clear()
                            state=controller.snapshot()
                            require(1<=state["attempts"]<=MAX_REQUESTS and
                                    state["accepted"]==state["attempts"]==state["settled"] and
                                    not state["denied"] and not state["stop_reason"] and
                                    not server.invalid_requests,"relay accounting not clean")
                            files,wid=stopped_collect(base,[TARGET],volume,keeper,kid,info,IMAGE)
                            data.update(files=files,worker_id=wid)
                        native=worker(IMAGE,["bun","-e",source],seconds=180,relay_dir=tmp,
                                      stop_event=controller.stop_requested,
                                      workspace_volume=volume,stopped_collector=collect)
                        record["native"]={k:native[k] for k in ("native_tools","fixture_requests",
                                      "tool_failures","blocked_fetches","protected_bytes_preserved")}
                    finally:
                        controller.seal()
                        guard.close()
                        server.shutdown()
                        thread.join(timeout=5)
                        record["invalid_requests"]=server.invalid_requests
                require(data and record["native"]["fixture_requests"]==controller.snapshot()["attempts"],
                        "native/relay request mismatch")
                record["worker_removed"]=True
        record["workspace_removed"]=True
        result=candidate.publish(parent,base,data["files"],[TARGET],operation,data["worker_id"],IMAGE)
        record["candidate"]=result
        require(result["changed_files"]==[TARGET] and result["status"]=="REVIEW_READY","no approved change")
        record["evaluator"]=verifier.repository_verify(parent,base,result["candidate_sha256"],evaluator())
        record["correctness"]=record["evaluator"]["status"]
    finally:
        state=controller.snapshot()
        record["relay"]=state
        record["shell_guard"]=guard.snapshot()
        record["actual_upstream_attempts"]=state["attempts"] if key is not None else 0
        guard.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--shell-receipt",type=Path,required=True)
    p.add_argument("--offline-receipt",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--live",action="store_true",help="After offline preflight, request explicit live approval")
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={"status":"UNKNOWN","model":MODEL,"actual_upstream_attempts":0,
            "live_requested":a.live,"host_apply":False,"checks":{}}
    key=None
    try:
        report.update(validate_receipts(a.shell_receipt,a.offline_receipt))
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,
                "qualified images missing")
        report["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        report["adapter_sha256"]=snap.sha((ROOT/"runtime/repository_agent.ts").read_bytes())
        with tempfile.TemporaryDirectory(prefix="sofie-public-live-") as temp:
            base=fetch_public(Path(temp)/"source")
            require(disclosure.screen(base)["status"]=="SCREEN_CLEAR","public snapshot disclosure screen blocked")
            report["public_project"]={"url":PUBLIC_URL,"commit":base.commit,"tree":base.tree,
                                      "manifest_sha256":base.digest(),"files":len(base.entries)}
            parent=a.evidence/"artifacts";parent.mkdir(mode=0o700)
            artifacts.publish(base,parent,base.digest())
            print("M02.6: offline preflight on pinned public project",flush=True)
            preflight=report["checks"]["preflight"]={}
            attempt(base,parent,uuid.uuid4().hex,record=preflight)
            require(preflight["correctness"]=="PASS" and preflight["workspace_removed"],"offline preflight failed")
            original={e.path:e.data for e in base.entries}
            bad=candidate.publish(parent,base,original,[TARGET],uuid.uuid4().hex,"b"*64,IMAGE)
            negative=verifier.repository_verify(parent,base,bad["candidate_sha256"],evaluator())
            report["checks"]["negative"]=negative
            require(negative["status"]=="FAIL" and negative["container_removed"],"negative evaluator failed")
            report["status"]="BOUNDED_LIVE_PREFLIGHT_PASS"
            if a.live:
                require(sys.stdin.isatty(),"live approval requires interactive terminal")
                operation=uuid.uuid4().hex
                def present(review):
                    print(json.dumps(review,indent=2),flush=True)
                    print("Task:",TASK,flush=True)
                    print("SOFIE only:",MODEL,"max requests:",MAX_REQUESTS,
                          "max requested output tokens/request:",OUTPUT_CAP,
                          "max request body bytes: 131072. Provider input token usage may vary.",flush=True)
                    print("Review the pinned public source and confirm authorized quota and disclosure.",flush=True)
                grant=disclosure.authorize(base,MODEL,operation,present=present,
                                            confirm=lambda challenge:input("Type "+challenge+": "))
                key=credential("SOFIE Code API key (memory only): ")
                report["status"]="UNKNOWN"
                live=report["checks"]["live"]={}
                # Persist the attempt marker before any possible inference.
                (a.evidence/"live-start.json").write_text(json.dumps({"operation":operation,
                    "model":MODEL,"max_requests":MAX_REQUESTS,"base":base.digest()})+"\n")
                attempt(base,parent,operation,key=key,grant=grant,record=live)
                report["status"]={"PASS":"REPOSITORY_LIVE_ACCEPTANCE_PASS",
                                  "FAIL":"REPOSITORY_LIVE_ACCEPTANCE_FAIL"}.get(live["correctness"],"UNKNOWN")
    except (Exception,KeyboardInterrupt) as exc:
        report.update(status="UNKNOWN",error_type=type(exc).__name__)
        # Runtime errors can include tool output; never echo raw upstream text.
        if isinstance(exc,snap.SnapshotError):
            report["error"]=str(exc)[:240]
        else:
            report["error"]="Inspect local stage and sanitized relay receipts; do not retry live automatically."
    finally:
        key=None
        report["actual_upstream_attempts"]=report["checks"].get("live",{}).get("actual_upstream_attempts",0)
        (a.evidence/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))
    return 0 if report["status"] in ("BOUNDED_LIVE_PREFLIGHT_PASS","REPOSITORY_LIVE_ACCEPTANCE_PASS") else 2

if __name__=="__main__":
    raise SystemExit(main())
