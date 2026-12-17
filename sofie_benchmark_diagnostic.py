#!/usr/bin/env python3
"""M03.2 auxiliary two-request diagnostic; not a comparative trial.

Reuse the exact qualified native CLI, matched request preparation and product
relay. Separate budget and disclosure grant; no retry, no accepted candidate.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import uuid

import sofie_disclosure as disclosure
import sofie_git_snapshot as snap
from sofie_engine import credential
from sofie_benchmark_live import (check_qualified,git,write_receipt,REUSED,IMAGE,PROJECT,
    ROOT,CLI_SHA,PRELOAD_SHA,BASE_SHA,LICENSE_SHA,PROTECTED,MODEL,TASK,COMMAND,TARGET)
from sofie_benchmark_preflight import fetch_public
from sofie_candidate_controls import workspace
from sofie_runtime_qualify import inspect
from sofie_runtime_stress import worker,ControlStop
from runtime import product_relay as relay
from runtime.benchmark_relay import MatchedController,MatchedPolicy,MatchedHandler
from runtime.shell_guard import ShellGuard
from runtime.gateway_diagnostics import ObservedOpener

CAP=2

def require(ok,label): snap.require(ok,label)

class DiagnosticRelay(relay.Relay):
    def __init__(self,path,controller,policy,guard,*,base,grant,operation,key):
        self.disclosure_receipt=disclosure.assert_authorized(base,grant,MODEL,operation)
        require(isinstance(controller,MatchedController) and controller.max_requests==CAP
                and controller.arm=="B" and controller.serial and policy.controller is controller
                and policy.prompt==TASK and policy.files==frozenset((TARGET,PROTECTED))
                and policy.writable==frozenset((TARGET,)) and policy.commands==frozenset((COMMAND,))
                and guard.controller is controller and isinstance(key,str) and bool(key)
                and not any(c in key for c in "\r\n"),"diagnostic profile mismatch")
        super().__init__(path,MODEL,key,controller,None,repository_policy=policy,
                         shell_guard=guard,bounded_repository=True)
        self.opener=ObservedOpener(self.opener,relay.BASE+"/chat/completions")
        self.RequestHandlerClass=MatchedHandler

def outcome(row):
    s=row.get("relay",{});obs=row.get("observations",[])
    if not (row.get("worker_removed") and row.get("workspace_removed") and
            s.get("in_flight")==0 and s.get("attempts")==s.get("settled")==len(obs)<=CAP
            and not row.get("error_type")):
        return "DIAGNOSTIC_UNKNOWN"
    requests=s.get("requests",[])
    if len(requests)<1 or requests[0].get("outcome")!="accepted" or requests[0].get("tool_names")!=["read"]:
        return "DIAGNOSTIC_FIRST_READ_NOT_ESTABLISHED"
    if len(obs)!=2:
        return "DIAGNOSTIC_SECOND_REQUEST_NOT_OBSERVED"
    shape=obs[1].get("shape",{})
    if not (shape.get("assistant_calls")==1 and shape.get("tool_results")==1
            and shape.get("matched_tool_results")==1 and shape.get("unresolved_call_ids")==0):
        return "DIAGNOSTIC_TOOL_HISTORY_MISMATCH"
    if obs[1].get("http_status")==500:
        return "DIAGNOSTIC_HTTP_500_REPRODUCED"
    if requests[1].get("outcome")=="accepted":
        return "DIAGNOSTIC_SECOND_RESPONSE_ACCEPTED"
    return "DIAGNOSTIC_SECOND_RESPONSE_REJECTED"

def run(base,source,operation,grant,key,row):
    c=MatchedController(CAP,"B");g=ShellGuard(c)
    p=MatchedPolicy([TARGET,PROTECTED],[TARGET],[COMMAND],c,TASK)
    settings={"model":MODEL,"task":TASK,"target":TARGET,"cli_entry_sha256":CLI_SHA,
              "preload_sha256":PRELOAD_SHA}
    row.update(worker_removed=False,workspace_removed=False,execution="UNKNOWN",observations=[])
    try:
        with workspace(base,operation) as (volume,keeper,kid):
            with tempfile.TemporaryDirectory(prefix="m03-diagnostic-relay-") as tmp:
                os.chmod(tmp,0o711)
                path=Path(tmp)/"api.sock"
                with DiagnosticRelay(str(path),c,p,g,base=base,grant=grant,operation=operation,key=key) as server:
                    row["disclosure"]=server.disclosure_receipt
                    os.chmod(path,0o666)
                    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
                    try:
                        try:
                            row["native"]=worker(IMAGE,["python3","-I","-B","-c",source,json.dumps(settings)],
                                seconds=180,relay_dir=tmp,stop_event=c.stop_requested,workspace_volume=volume)
                            row["execution"]="CLI_EXIT"
                        except ControlStop as exc:
                            row["execution"]=str(exc)
                        row["worker_removed"]=True
                    finally:
                        c.close();c.stop_requested.set();g.close()
                        server.shutdown();th.join(timeout=5)
                        row["invalid_requests"]=server.invalid_requests
                        row["observations"]=server.opener.rows
        row["workspace_removed"]=True
    except (Exception,KeyboardInterrupt) as exc:
        row["error_type"]=type(exc).__name__
    finally:
        c.close();c.stop_requested.set();g.close()
        row["relay"]=c.snapshot();row["shell_guard"]=g.snapshot()
        row["actual_upstream_attempts"]=row["relay"]["attempts"]
        row["settings"]=p.request_settings
        row["status"]=outcome(row)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readiness-receipt",required=True,type=Path)
    p.add_argument("--guarded-receipt",required=True,type=Path)
    p.add_argument("--evidence",required=True,type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args();a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=a.evidence/"receipt.json"
    r={"status":"UNKNOWN","model":MODEL,"maximum_requests":CAP,"actual_upstream_attempts":0,
       "purpose":"auxiliary transport diagnostic only","host_apply":False,"benchmark":False}
    key=None
    try:
        r["guarded_receipt_sha256"]=check_qualified(a.readiness_receipt,a.guarded_receipt)
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,"image identity")
        source=(ROOT/REUSED[0]).read_text()
        r["harness_commit"]=git("rev-parse","HEAD")
        r["runner_sha256"]=snap.sha(Path(__file__).read_bytes())
        r["diagnostics_sha256"]=snap.sha((ROOT/"runtime/gateway_diagnostics.py").read_bytes())
        with tempfile.TemporaryDirectory(prefix="m03-diagnostic-public-") as tmp:
            base=fetch_public(Path(tmp)/"source")
            require(base.digest()==BASE_SHA and disclosure.screen(base)["status"]=="SCREEN_CLEAR"
                    and snap.sha(next(e.data for e in base.entries if e.path=="LICENSE.txt"))==LICENSE_SHA,
                    "public source/license pin")
            r["status"]="M03_DIAGNOSTIC_PREFLIGHT_PASS";write_receipt(path,r)
            if a.live:
                require(sys.stdin.isatty(),"interactive authorization required")
                op=uuid.uuid4().hex
                def present(review):
                    print(json.dumps(review,indent=2),flush=True)
                    print("Auxiliary diagnostic only: same pinned task, two SOFIE Code requests maximum, "
                          "4096 requested output tokens/request, input usage additional. "
                          "No benchmark retry or candidate acceptance. Approve only this diagnostic.",flush=True)
                grant=disclosure.authorize(base,MODEL,op,present=present,
                    confirm=lambda challenge:input("Type "+challenge+": "))
                key=credential("SOFIE Code API key (memory only): ")
                r["status"]="DIAGNOSTIC_STARTED";r["operation"]=op;write_receipt(path,r)
                r["run"]={}
                run(base,source,op,grant,key,r["run"])
                r["status"]=r["run"]["status"]
    except (Exception,KeyboardInterrupt) as exc:
        r.update(status="UNKNOWN",error_type=type(exc).__name__)
        if isinstance(exc,snap.SnapshotError): r["error"]=str(exc)[:240]
        else: r["error"]="Inspect sanitized receipt; do not retry automatically."
    finally:
        key=None
        r["actual_upstream_attempts"]=r.get("run",{}).get("actual_upstream_attempts",0)
        write_receipt(path,r);print(json.dumps(r,indent=2))
    return 0 if r["status"] in ("M03_DIAGNOSTIC_PREFLIGHT_PASS","DIAGNOSTIC_SECOND_RESPONSE_ACCEPTED",
                               "DIAGNOSTIC_HTTP_500_REPRODUCED") else 2

if __name__=="__main__":
    raise SystemExit(main())
