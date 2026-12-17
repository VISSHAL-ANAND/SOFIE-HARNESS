#!/usr/bin/env python3
"""M04.1 retained native worker qualification, synthetic transport only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from unittest.mock import patch

import sofie
import sofie_runtime as runtime
from runtime.resource_limits import ResourceLimits
from sofie_test_evidence import repository_identity

HERE=Path(__file__).resolve().parent
MODEL="sofie-code-0"
FILES=["src/app.py","src/helper.py"]
WRITES=[FILES[0]]
PROFILES=(
    ("normal",4,3,120000,4),
    ("step",2,8,120000,8),
    ("tool",8,1,120000,8),
    ("deadline",8,8,30000,8),
)

class HeldResponse:
    """The fixture cannot initiate network traffic and never releases a tool."""
    def __init__(self,*args):
        self.entered=threading.Event()
        self.release=threading.Event()
        self.finished=threading.Event()
    def open(self,request,timeout=None):
        self.entered.set()
        try:
            self.release.wait(60)
            raise OSError("synthetic held response")
        finally:
            self.finished.set()

def check_row(row):
    if (row.get("mode")!="MOCK" or row.get("actual_upstream_attempts")!=0
            or row.get("container_removed") is not True or row.get("container_absent") is not True
            or type(row.get("worker_exit")) is not int):
        return False
    c=row.get("execution_control") or {}
    p=c.get("resource_profile") or {}
    label=row["control"]
    if p.get("limits")!=row["limits"]: return False
    if label=="normal":
        return (row.get("runtime_status")=="MOCK_PASS" and row.get("worker_exit")==0
                and c.get("attempts")==c.get("settled")==c.get("accepted")==4
                and c.get("in_flight")==0 and c.get("stop_reason") is None
                and p.get("model_steps_admitted")==4 and p.get("tool_slots_admitted")==3
                and p.get("response_admissions")==4 and row.get("native_tool_calls")==3
                and row.get("protected_preserved") is True)
    if row.get("runtime_status")!="FAILED_OR_UNKNOWN" or row.get("candidate_exported") is not False:
        return False
    if label=="step":
        return (c.get("stop_reason")=="MODEL_STEP_BUDGET_EXHAUSTED" and
                c.get("attempts")==c.get("settled")==c.get("accepted")==2
                and c.get("in_flight")==0 and c.get("denied",0)>=1
                and p.get("model_steps_admitted")==2 and p.get("tool_slots_admitted")==2)
    if label=="tool":
        return (c.get("stop_reason")=="TOOL_SLOT_BUDGET_EXHAUSTED" and
                c.get("attempts")==c.get("settled")==2 and c.get("accepted")==1
                and c.get("response_rejected")==1 and c.get("in_flight")==0
                and p.get("tool_slots_admitted")==1 and p.get("response_admissions")==1)
    if label=="deadline":
        late=row.get("after_fixture_release") or {}
        return (c.get("stop_reason")=="RESOURCE_DEADLINE"
                and row.get("worker_stop_reason")=="RESOURCE_DEADLINE"
                and row.get("held_at_worker_cleanup") is True
                and c.get("attempts")==1 and c.get("in_flight")==1 and c.get("accepted")==0
                and p.get("tool_slots_admitted")==0
                and late.get("attempts")==late.get("settled")==1
                and late.get("in_flight")==0 and late.get("accepted")==0
                and row.get("fixture_finished") is True)
    return False

def absent(build_id):
    if not isinstance(build_id,str) or len(build_id)!=32 or any(c not in "0123456789abcdef" for c in build_id):
        return False
    output=subprocess.check_output(["docker","ps","-aq","--filter","name=^/sofie-product-"+build_id+"$"],
                                   timeout=30,text=True)
    return not output.strip()

def control(scratch,session,label,steps,tools,elapsed,request_cap):
    limits=ResourceLimits(steps,tools,elapsed)
    row={"control":label,"status":"UNKNOWN","limits":limits.receipt(),"request_cap":request_cap}
    held=None;controllers=[];started=time.monotonic()
    try:
        if label=="deadline":
            held=HeldResponse()
            original=runtime.controlled.ProductController
            def capture(*args,**kwargs):
                c=original(*args,**kwargs);controllers.append(c);return c
            # Internal deterministic fixture seam. Actual build/SDK/Docker
            # supervisor and Unix relay still run unchanged.
            with patch.object(runtime,"Mock",return_value=held), \
                    patch.object(runtime.controlled,"ProductController",side_effect=capture):
                result=runtime.build(scratch,session,FILES,writable=WRITES,request_limit=request_cap,resource_limits=limits)
            row["held_at_worker_cleanup"]=held.entered.is_set() and not held.finished.is_set()
        else:
            result=runtime.build(scratch,session,FILES,writable=WRITES,request_limit=request_cap,resource_limits=limits)
        row.update(runtime_status=result.get("status"),mode=result.get("mode"),build_id=result.get("build_id"),
            actual_upstream_attempts=result.get("actual_upstream_attempts"),container_removed=result.get("container_removed"),
            container_absent=absent(result.get("build_id")),worker_exit=result.get("worker_exit"),
            worker_stop_reason=result.get("worker_stop_reason"),execution_control=result.get("execution_control"),
            candidate_exported=bool(result.get("candidate_directory")),
            native_tool_calls=(result.get("native_summary") or {}).get("toolCalls"),
            runtime_receipt_sha256=hashlib.sha256(Path(result["receipt_path"]).read_bytes()).hexdigest())
        if label=="normal" and row["candidate_exported"]:
            candidate=Path(result["candidate_directory"])
            row["protected_preserved"]=(candidate/FILES[1]).read_bytes()==runtime.READ_MARKER.encode()
            row["fixture_marker_correct"]=(candidate/FILES[0]).read_bytes()==runtime.MARKER.encode()
            if not row["fixture_marker_correct"]: return row
    except (Exception,KeyboardInterrupt) as exc:
        row["error_type"]=type(exc).__name__
    finally:
        if held is not None:
            held.release.set()
            row["fixture_finished"]=held.finished.wait(5)
            if len(controllers)==1:
                end=time.monotonic()+5
                while time.monotonic()<end and controllers[0].snapshot()["in_flight"]:
                    time.sleep(0.02)
                row["after_fixture_release"]=controllers[0].snapshot()
        row["elapsed_ms"]=round((time.monotonic()-started)*1000,2)
    row["status"]="PASS" if check_row(row) else "UNKNOWN"
    return row

def write(path,report):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(report,f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",required=True,type=Path)
    a=p.parse_args();os.umask(0o077)
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt=a.evidence/"receipt.json"
    report={"status":"UNKNOWN","model_inference":False,"actual_upstream_attempts":0,
            "runtime_image":runtime.IMAGE,"scope":"native mock supervisor only; no live workflow enablement",
            "controls":[{"control":x[0],"status":"NOT_RUN"} for x in PROFILES]}
    try:
        report["repository"]=repository_identity(HERE)
        if not report["repository"]["tracked_tree_clean"]: raise ValueError("tracked source changed")
        report["runtime_source_hashes"]=runtime.source_identity()
        report["runner_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        # No pull, rebuild or privilege change.
        image=json.loads(subprocess.check_output(["docker","image","inspect",runtime.IMAGE],timeout=30))[0]
        if image["Id"]!=runtime.IMAGE: raise ValueError("retained image unavailable")
        scratch=a.evidence/"scratch";scratch.mkdir(mode=0o700)
        sofie.init(scratch)
        sid=sofie.create_session(scratch,"Native resource control fixture",MODEL)
        session=sofie.get_session(scratch,sid)
        write(receipt,report)
        for i,profile in enumerate(PROFILES):
            row=control(scratch,session,*profile)
            report["controls"][i]=row;write(receipt,report)
            if row["status"]!="PASS": break
        report["actual_upstream_attempts"]=sum(x.get("actual_upstream_attempts") or 0 for x in report["controls"])
        if all(x["status"]=="PASS" for x in report["controls"]) and report["actual_upstream_attempts"]==0:
            report["status"]="M04_NATIVE_RESOURCE_CONTROLS_PASS"
    except (Exception,KeyboardInterrupt) as exc:
        report["error_type"]=type(exc).__name__
    finally:
        write(receipt,report);print(json.dumps(report,indent=2))
    return 0 if report["status"]=="M04_NATIVE_RESOURCE_CONTROLS_PASS" else 2

if __name__=="__main__": raise SystemExit(main())
