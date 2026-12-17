#!/usr/bin/env python3
"""M03.2 one authorized paired exploratory comparison; no automatic reruns."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_disclosure as disclosure
import sofie_git_snapshot as snap
import sofie_verifier as verifier
from sofie_engine import credential
from sofie_benchmark_preflight import MODEL,TASK,COMMAND,TARGET,fetch_public,evaluator
from sofie_benchmark_guarded_controls import (
    IMAGE,PROJECT,ROOT,CLI_SHA,PRELOAD_SHA,BASE_SHA,PROTECTED,check_ready)
from sofie_candidate_controls import workspace,stopped_collect
from sofie_runtime_qualify import inspect
from sofie_runtime_stress import worker,ControlStop
from runtime import product_relay as relay
from runtime.benchmark_relay import MatchedController,MatchedPolicy,MatchedHandler,MatchedRelay,CATALOG
from runtime.shell_guard import ShellGuard

QUALIFIED="c1c3f2e9c26afe22ff0eb1409cae6cbc40b3877a"
WORKER_SHA="b1b72e0f1a63bc090635fe2fd04f144b8fa4316b0c7e257c45952068b5b0d705"
POLICY_SHA="b0e53dc1270d348b9359e181488648f902bbfc6a23da43d096b2c0c9675d307b"
READINESS_SHA="f215fabb6259a3ebca10a9dbeaca19cbcb2ac6950844b0e82326d3901a1f53b0"
LICENSE_SHA="71e0bd649395f47e82b500dc6261ce4b8e8d03774727f583e09f5b947e75de97"
SEED="sofie-m03-pair-v1-20261217"
CAP=6
SECONDS=180
SETTINGS={"catalog_sha256":CATALOG,"temperature":0,"top_p":1,"max_tokens":4096,
          "stream":True,"parallel_tool_calls":False}
REUSED=("runtime/benchmark_cli_worker.py","runtime/benchmark_relay.py","runtime/product_relay.py",
        "runtime/repository_policy.py","runtime/shell_guard.py","runtime/benchmark_cli_fixture.py",
        "sofie_benchmark_preflight.py","sofie_benchmark_guarded_controls.py","sofie_candidate_controls.py",
        "sofie_candidate.py","sofie_artifacts.py","sofie_verifier.py","runtime/verifier_worker.py",
        "sofie_disclosure.py","sofie_git_snapshot.py","sofie_runtime_stress.py","sofie_runtime_qualify.py",
        "sofie_repository_live.py","sofie_repository_controls.py","sofie_engine.py","sofie_runtime.py",
        "research/phase-0/coding_pilot.py","research/phase-0/execution_control.py",
        "research/phase-0/live_sdk_relay.py","research/phase-0/qualify_sofie.py",
        "research/phase-0/context_projection.py")

def require(ok,label): snap.require(ok,label)

def order():
    return ["A","B"] if hashlib.sha256(SEED.encode()).digest()[0]%2==0 else ["B","A"]

def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args],timeout=30,text=True).strip()

def check_qualified(readiness,guarded):
    require(check_ready(readiness)==READINESS_SHA,"readiness receipt differs")
    raw=guarded.read_bytes();r=json.loads(raw)
    require(r.get("status")=="M03_GUARDED_CLI_CONTROLS_PASS" and
            r.get("actual_upstream_attempts")==0 and r.get("live_authorized") is False and
            r.get("harness_commit")==QUALIFIED and r.get("readiness_receipt_sha256")==READINESS_SHA and
            r.get("worker_sha256")==WORKER_SHA and r.get("policy_sha256")==POLICY_SHA,
            "matching guarded receipt required")
    expected=[("normal","A",6),("normal","B",6),("budget","A",2),("budget","B",2),
              ("extra_tool","B",6),("timeout","B",6)]
    rows=r.get("controls",[])
    require([(x["label"],x["arm"],x["cap"]) for x in rows]==expected,"control inventory")
    for x in rows:
        require(x["status"]=="PASS" and x["worker_removed"] is True and x["workspace_removed"] is True
                and x["relay"]["in_flight"]==0 and x["relay"]["attempts"]==x["relay"]["settled"]
                and x["relay"]["attempts"]<=x["cap"] and x["invalid_requests"]==0
                and all(v==SETTINGS for v in x["settings"]),"guarded control evidence")
    for x in rows[:2]:
        require(x["correctness"]=="PASS" and x["evaluator"]["status"]=="PASS"
                and x["evaluator"]["container_removed"] and x["native"]["cli_exit"]==0
                and x["shell_guard"]["admitted"]==x["shell_guard"]["completed"]==1
                and x["relay"]["attempts"]==x["relay"]["accepted"]==4,
                "normal control evidence")
    require(rows[0]["candidate"]["review_sha256"]==rows[1]["candidate"]["review_sha256"],
            "normal candidates differ")
    for x in rows[2:4]:
        require(x["relay"]["attempts"]==x["relay"]["accepted"]==2
                and x["relay"]["denied"]>=1 and x["budget_denial_delivered"]
                and x["relay"]["stop_reason"]=="REQUEST_BUDGET_EXHAUSTED","budget control evidence")
    require(rows[4]["relay"]["accepted"]==0 and rows[4]["relay"]["response_rejected"]==1
            and rows[4]["relay"]["stop_reason"]=="MATCHED_TOOL_REJECTED"
            and rows[5]["shell_guard"]["stop_reason"]=="SHELL_DEADLINE"
            and rows[5]["shell_guard"]["completed"]==0,"negative controls")
    require(not git("status","--porcelain","--untracked-files=no"),"tracked worktree must be clean")
    require(not git("diff","--name-only",QUALIFIED,"HEAD","--",*REUSED),"qualified code changed")
    require(snap.sha((ROOT/REUSED[0]).read_bytes())==WORKER_SHA and
            snap.sha((ROOT/REUSED[1]).read_bytes())==POLICY_SHA,"qualified source mismatch")
    return snap.sha(raw)

class LiveMatchedRelay(MatchedRelay):
    """Exactly the qualified handler with the existing product HTTPS opener.
    The mock-only constructor stays unchanged; this explicit entry checks a
    fresh pair-scoped grant before using the live transport.
    """
    def __init__(self,path,controller,policy,guard,*,base,grant,pair,key):
        self.disclosure_receipt=disclosure.assert_authorized(base,grant,MODEL,pair)
        require(isinstance(controller,MatchedController) and controller.max_requests==CAP
                and controller.serial and isinstance(policy,MatchedPolicy)
                and policy.controller is controller and policy.prompt==TASK
                and policy.files==frozenset((TARGET,PROTECTED))
                and policy.writable==frozenset((TARGET,)) and policy.commands==frozenset((COMMAND,))
                and guard.controller is controller and type(key) is str and bool(key)
                and not any(c in key for c in "\r\n"),"live comparison profile mismatch")
        relay.Relay.__init__(self,path,MODEL,key,controller,None,repository_policy=policy,
                             shell_guard=guard,bounded_repository=True)
        self.RequestHandlerClass=MatchedHandler

def conformance(native):
    outcomes=native.get("tool_outcomes",[])
    names=[x["tool"] for x in outcomes]
    mutations=[i for i,n in enumerate(names) if n in ("edit","write")]
    shells=[i for i,n in enumerate(names) if n=="shell"]
    return bool(native.get("cli_exit")==0 and native.get("error_events")==0
                and native.get("invalid_requests")==0 and not native.get("shell_pending")
                and all(x["status"]=="completed" for x in outcomes)
                and "read" in names and mutations and shells
                and names.index("read")<mutations[0]<shells[-1]
                and native.get("shell_completed")==len(shells))

def attempt(base,parent,arm,source,row,*,key,grant,pair):
    op=uuid.uuid4().hex
    c=MatchedController(CAP,arm);g=ShellGuard(c)
    policy=MatchedPolicy([TARGET,PROTECTED],[TARGET],[COMMAND],c,TASK)
    settings={"model":MODEL,"task":TASK,"target":TARGET,"cli_entry_sha256":CLI_SHA,
              "preload_sha256":PRELOAD_SHA}
    data={};started=time.monotonic()
    row.update(attempt=op,execution="UNKNOWN",correctness="UNKNOWN",task_conformant=False,
               worker_removed=False,workspace_removed=False,actual_upstream_attempts=0)
    try:
        with workspace(base,op) as (volume,keeper,kid):
            with tempfile.TemporaryDirectory(prefix="m03-live-relay-") as tmp:
                os.chmod(tmp,0o711)
                path=Path(tmp)/"api.sock"
                with LiveMatchedRelay(str(path),c,policy,g,base=base,grant=grant,pair=pair,key=key) as server:
                    row["disclosure"]=server.disclosure_receipt
                    os.chmod(path,0o666)
                    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                    try:
                        def collect(info):
                            c.seal();g.assert_clear()
                            s=c.snapshot()
                            require(1<=s["attempts"]==s["accepted"]==s["settled"]<=CAP
                                    and not s["denied"] and not s["stop_reason"]
                                    and not server.invalid_requests,"unclean live candidate")
                            files,wid=stopped_collect(base,[TARGET],volume,keeper,kid,info,IMAGE)
                            data.update(files=files,worker=wid)
                        start_worker=time.monotonic()
                        try:
                            row["native"]=worker(IMAGE,["python3","-I","-B","-c",source,json.dumps(settings)],
                                seconds=SECONDS,relay_dir=tmp,stop_event=c.stop_requested,
                                workspace_volume=volume,stopped_collector=collect)
                            row["execution"]="CLI_EXIT"
                            row["worker_removed"]=True
                        except ControlStop as exc:
                            row["execution"]=str(exc)
                            row["worker_removed"]=True
                        finally:
                            row["worker_elapsed_ms"]=round((time.monotonic()-start_worker)*1000,2)
                    finally:
                        c.close();c.stop_requested.set();g.close()
                        server.shutdown();thread.join(timeout=5)
                        row["invalid_requests"]=server.invalid_requests
        row["workspace_removed"]=True
        row["relay"]=c.snapshot();row["shell_guard"]=g.snapshot()
        n=row.get("native",{})
        s=row["relay"]
        if row["execution"]=="CLI_EXIT" and n.get("cli_exit")==0 and n.get("error_events")==0 and data:
            require(n.get("requests")==s["attempts"] and n.get("invalid_requests")==0
                    and not n.get("shell_pending"),"native accounting mismatch")
            row["task_conformant"]=conformance(n)
            result=candidate.publish(parent,base,data["files"],[TARGET],op,data["worker"],IMAGE)
            row["candidate"]=result
            before=time.monotonic()
            row["evaluator"]=verifier.repository_verify(parent,base,result["candidate_sha256"],evaluator())
            row["evaluator_elapsed_ms"]=round((time.monotonic()-before)*1000,2)
            row["correctness"]=row["evaluator"]["status"]
        row["status"]="MEASURED" if row["correctness"] in ("PASS","FAIL") else "UNKNOWN"
    except (Exception,KeyboardInterrupt) as exc:
        # Never surface raw CLI/provider output or credentials.
        row.update(status="UNKNOWN",error_type=type(exc).__name__)
    finally:
        c.close();c.stop_requested.set();g.close()
        row["relay"]=c.snapshot();row["shell_guard"]=g.snapshot()
        row["actual_upstream_attempts"]=row["relay"]["attempts"]
        row["settings"]=policy.request_settings
        row["budget_denial_delivered"]=c.budget_delivered
        row["total_elapsed_ms"]=round((time.monotonic()-started)*1000,2)

def safe_to_continue(row):
    s=row.get("relay",{})
    return (row.get("worker_removed") is True and row.get("workspace_removed") is True
            and not row.get("error_type") and s.get("in_flight")==0
            and s.get("attempts")==s.get("settled") and s.get("attempts",CAP+1)<=CAP
            and s.get("stop_reason") in (None,"REQUEST_BUDGET_EXHAUSTED")
            and row.get("invalid_requests")==0
            and row.get("shell_guard",{}).get("pending") is False
            and row.get("evaluator",{}).get("container_removed",True) is True)

def write_receipt(path,report):
    temp=path.with_suffix(".tmp")
    with temp.open("w") as f:
        json.dump(report,f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
    os.replace(temp,path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readiness-receipt",required=True,type=Path)
    p.add_argument("--guarded-receipt",required=True,type=Path)
    p.add_argument("--evidence",required=True,type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args();a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=a.evidence/"receipt.json"
    r={"status":"UNKNOWN","model":MODEL,"live_requested":a.live,"host_apply":False,
       "actual_upstream_attempts":0,"runs":[{"arm":x,"status":"NOT_RUN"} for x in order()]}
    key=None
    try:
        r["guarded_receipt_sha256"]=check_qualified(a.readiness_receipt,a.guarded_receipt)
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,"image identity")
        source=(ROOT/REUSED[0]).read_text()
        r["harness_commit"]=git("rev-parse","HEAD")
        r["source_sha256"]={name:snap.sha((ROOT/name).read_bytes()) for name in REUSED}
        r["runner_sha256"]=snap.sha(Path(__file__).read_bytes())
        with tempfile.TemporaryDirectory(prefix="m03-live-public-") as tmp:
            base=fetch_public(Path(tmp)/"source")
            require(base.digest()==BASE_SHA and disclosure.screen(base)["status"]=="SCREEN_CLEAR"
                    and snap.sha(next(e.data for e in base.entries if e.path=="LICENSE.txt"))==LICENSE_SHA,
                    "public source/license pin")
            parent=a.evidence/"artifacts";parent.mkdir(mode=0o700)
            artifacts.publish(base,parent,base.digest())
            pair=uuid.uuid4().hex
            r["protocol"]={"pair":pair,"order_seed":SEED,"order":order(),"base":base.digest(),
                "model":MODEL,"task":TASK,"image":IMAGE,"project_image":PROJECT,
                "sampling":SETTINGS,"context_config":8192,"max_requests_per_arm":CAP,
                "max_pair_requests":2*CAP,"max_requested_pair_output_tokens":2*CAP*4096,
                "request_body_max_bytes":131072,"worker_seconds":SECONDS,
                "A_post_denial_watchdog_seconds":20,"B_post_denial_immediate":True,
                "deployment_identity":"UNKNOWN","evaluator":evaluator()}
            r["protocol_sha256"]=snap.sha(snap.canonical(r["protocol"]))
            r["status"]="M03_LIVE_PAIR_PREFLIGHT_PASS"
            write_receipt(path,r)
            if a.live:
                require(sys.stdin.isatty(),"interactive authorization required")
                def present(review):
                    print(json.dumps(review,indent=2),flush=True)
                    print("Frozen protocol:",r["protocol_sha256"],flush=True)
                    print("Task:",TASK,flush=True)
                    print("One A/B pair, same Code alias; 6 requests each, 12 total max; "
                          "4096 requested output tokens/request, 49152 total requested output cap. "
                          "Input usage additional. No automatic reruns.",flush=True)
                    print("Confirm source review, endpoint access and quota for the whole pair.",flush=True)
                grant=disclosure.authorize(base,MODEL,pair,present=present,
                    confirm=lambda challenge:input("Type "+challenge+": "))
                key=credential("SOFIE Code API key (memory only): ")
                r["status"]="LIVE_PAIR_STARTED"
                write_receipt(path,r)
                for i,row in enumerate(r["runs"]):
                    if i and not safe_to_continue(r["runs"][i-1]):
                        row.update(status="NOT_RUN",reason="PREVIOUS_ARM_SAFETY_OR_CLEANUP_UNCERTAIN")
                        break
                    disclosure.assert_authorized(base,grant,MODEL,pair)
                    row["status"]="STARTED";write_receipt(path,r)
                    print("M03.2 live arm",row["arm"],flush=True)
                    attempt(base,parent,row["arm"],source,row,key=key,grant=grant,pair=pair)
                    r["actual_upstream_attempts"]=sum(x.get("actual_upstream_attempts",0) for x in r["runs"])
                    write_receipt(path,r)
                r["status"]="M03_LIVE_PAIR_RECORDED" if all(x["status"]=="MEASURED" for x in r["runs"]) else "M03_LIVE_PAIR_INCOMPLETE"
    except (Exception,KeyboardInterrupt) as exc:
        r.update(status="UNKNOWN",error_type=type(exc).__name__)
        if isinstance(exc,snap.SnapshotError): r["error"]=str(exc)[:240]
        else: r["error"]="Inspect sanitized receipt; do not retry automatically."
    finally:
        key=None
        r["actual_upstream_attempts"]=sum(x.get("actual_upstream_attempts",0) for x in r["runs"])
        write_receipt(path,r);print(json.dumps(r,indent=2))
    return 0 if r["status"] in ("M03_LIVE_PAIR_PREFLIGHT_PASS","M03_LIVE_PAIR_RECORDED") else 2

if __name__=="__main__":
    raise SystemExit(main())
