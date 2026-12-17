#!/usr/bin/env python3
"""M03.1 actual CLI/host relay controls, credential-free only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_disclosure as disclosure
import sofie_git_snapshot as snap
import sofie_verifier as verifier
from sofie_candidate_controls import workspace, stopped_collect, PROJECT
from sofie_repository_controls import IMAGE, Fixture
from sofie_runtime_qualify import ROOT, inspect
from sofie_runtime_stress import worker, ControlStop
from runtime.shell_guard import ShellGuard
from runtime.benchmark_relay import MatchedController, MatchedPolicy, MatchedRelay, CATALOG
from sofie_benchmark_preflight import MODEL, TASK, COMMAND, TARGET, fetch_public, evaluator

READY_REV="4b8551485578e1a4c04d818af5585f9c7286a9ff"
CLI_SHA="11ee6891e259f71c16aab50a32b50eb15a75df136a4b05d06afc976f1692202c"
PRELOAD_SHA="11b79b276fd38ba95b2763aa4cb3af093a04f52e65617fd95d77c59a03e145e3"
BASE_SHA="3a08dd8554cc0c2631c3ec2fd4bc6ca43175466e45581f4ef414c6f62ec35ea9"
PROTECTED="tests/test_simple.py"

def require(ok,label):
    snap.require(ok,label)

def check_ready(path):
    raw=path.read_bytes();r=json.loads(raw)
    require(r["status"]=="M03_CLI_READINESS_PASS" and r["actual_upstream_attempts"]==0
            and r["harness_commit"]==READY_REV and r["image_id"]==IMAGE
            and r["project_image_id"]==PROJECT and r["base"]["manifest_sha256"]==BASE_SHA
            and r["catalog"]["sha256"]==CATALOG and r["negative"]["status"]=="FAIL"
            and len(r["runs"])==2,"matching readiness receipt required")
    for row in r["runs"]:
        require(row["status"]=="PASS" and row["worker_removed"] and row["workspace_removed"]
                and row["evaluator"]["status"]=="PASS" and row["cli"]["cli_entry_sha256"]==CLI_SHA
                and row["cli"]["preload_sha256"]==PRELOAD_SHA,"readiness scope")
    return snap.sha(raw)

def run(base,parent,label,arm,cap,source,row):
    op=uuid.uuid4().hex
    controller=MatchedController(cap,arm)
    guard=ShellGuard(controller)
    policy=MatchedPolicy([TARGET,PROTECTED],[TARGET],[COMMAND],controller,TASK)
    fixture=Fixture("positive",controller.stop_requested,MODEL)
    original=next(e.data.decode() for e in base.entries if e.path==TARGET)
    fixture.steps=[("read",{"path":TARGET},"add_one"),
        ("edit",{"path":TARGET,"oldString":original,
            "newString":original+"\n\ndef clamp(value, lower, upper):\n    if lower > upper:\n        raise ValueError('invalid bounds')\n    return min(max(value, lower), upper)\n"},None),
        ("shell",{"command":COMMAND,"workdir":"/workspace","timeout":10000,"background":False},"SYNTAX_OK")]
    if label=="extra_tool":
        fixture.steps=[("opencode_worktree_remove",{},None)]
    if label=="timeout":
        fixture.steps=[("shell",{"command":COMMAND,"workdir":"/workspace","timeout":1,"background":False},None)]
    settings={"model":MODEL,"task":TASK,"target":TARGET,"cli_entry_sha256":CLI_SHA,"preload_sha256":PRELOAD_SHA}
    data={}
    row.update(label=label,arm=arm,cap=cap,attempt=op,status="UNKNOWN",correctness="UNKNOWN",
               worker_removed=False,workspace_removed=False)
    try:
        with workspace(base,op) as (volume,keeper,kid):
            with tempfile.TemporaryDirectory(prefix="m03-relay-") as tmp:
                os.chmod(tmp,0o711)
                path=Path(tmp)/"api.sock"
                with MatchedRelay(str(path),controller,policy,guard,fixture) as server:
                    os.chmod(path,0o666)
                    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                    try:
                        def collect(info):
                            controller.seal();guard.assert_clear()
                            state=controller.snapshot()
                            require(state["attempts"]==state["accepted"]==state["settled"]==4 and
                                    not state["denied"] and not server.invalid_requests,"normal relay accounting")
                            files,wid=stopped_collect(base,[TARGET],volume,keeper,kid,info,IMAGE)
                            data.update(files=files,worker=wid)
                        try:
                            row["native"]=worker(IMAGE,["python3","-I","-B","-c",source,json.dumps(settings)],
                                seconds=100,relay_dir=tmp,stop_event=controller.stop_requested,
                                workspace_volume=volume,stopped_collector=collect if label=="normal" else None)
                            row["execution"]="CLI_EXIT"
                        except ControlStop as exc:
                            row["execution"]=str(exc)
                        row["worker_removed"]=True
                    finally:
                        controller.close();guard.close();server.shutdown();thread.join(timeout=5)
                        row["invalid_requests"]=server.invalid_requests
        row["workspace_removed"]=True
        state=controller.snapshot();g=guard.snapshot()
        row.update(relay=state,shell_guard=g,settings=policy.request_settings,
                   budget_denial_delivered=controller.budget_delivered)
        require(state["in_flight"]==0 and state["attempts"]==state["settled"] and
                state["attempts"]<=cap,"unclean request accounting")
        if label=="normal":
            n=row.get("native",{})
            require(row["execution"]=="CLI_EXIT" and n.get("cli_exit")==0
                    and n.get("error_events")==0 and n.get("invalid_requests")==0
                    and n.get("tool_outcomes")==[{"tool":x,"status":"completed"} for x in ("read","edit","shell")]
                    and n.get("requests")==4 and n.get("shell_completed")==1 and
                    not n.get("shell_pending") and g["admitted"]==g["completed"]==1
                    and not g["pending"] and not g["stop_reason"] and data,"native completion")
            c=candidate.publish(parent,base,data["files"],[TARGET],op,data["worker"],IMAGE)
            row["candidate"]=c
            row["evaluator"]=verifier.repository_verify(parent,base,c["candidate_sha256"],evaluator())
            require(c["changed_files"]==[TARGET] and row["evaluator"]["status"]=="PASS"
                    and row["evaluator"]["container_removed"],"functional evaluation")
            row["correctness"]="PASS"
        elif label=="budget":
            require(state["attempts"]==state["accepted"]==2 and state["denied"]>=1
                    and state["stop_reason"]=="REQUEST_BUDGET_EXHAUSTED"
                    and controller.budget_delivered and g["admitted"]==0,"budget control")
            if arm=="B": require(row["execution"]=="POLICY_STOP","immediate supervision missing")
            else: require(row["execution"] in ("POLICY_STOP","CLI_EXIT"),"bounded settlement missing")
            # The accepted M02 collector requires exit 0. Do not weaken it
            # for interrupted attempts: no candidate is accepted here.
        elif label=="extra_tool":
            require(state["attempts"]==1 and state["accepted"]==0 and state["response_rejected"]==1
                    and state["stop_reason"]=="MATCHED_TOOL_REJECTED"
                    and row["execution"]=="POLICY_STOP","extra tool denial")
        else:
            require(state["attempts"]==1 and g["admitted"]==1 and g["completed"]==0
                    and g["stop_reason"]=="SHELL_DEADLINE" and row["execution"]=="POLICY_STOP",
                    "independent shell deadline")
        row["status"]="PASS"
    finally:
        row.setdefault("relay",controller.snapshot());row.setdefault("shell_guard",guard.snapshot())
        controller.close();guard.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readiness-receipt",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    a=p.parse_args();a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    r={"status":"UNKNOWN","actual_upstream_attempts":0,"live_authorized":False,"controls":[]}
    try:
        r["readiness_receipt_sha256"]=check_ready(a.readiness_receipt)
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,"image pin")
        r["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        source=(ROOT/"runtime/benchmark_cli_worker.py").read_text()
        r["worker_sha256"]=snap.sha(source.encode())
        r["policy_sha256"]=snap.sha((ROOT/"runtime/benchmark_relay.py").read_bytes())
        with tempfile.TemporaryDirectory(prefix="m03-guarded-public-") as tmp:
            base=fetch_public(Path(tmp)/"source")
            require(base.digest()==BASE_SHA and disclosure.screen(base)["status"]=="SCREEN_CLEAR","public source identity")
            parent=a.evidence/"artifacts";parent.mkdir(mode=0o700)
            artifacts.publish(base,parent,base.digest())
            for label,arm,cap in (("normal","A",6),("normal","B",6),("budget","A",2),
                                  ("budget","B",2),("extra_tool","B",6),("timeout","B",6)):
                print("M03.1:",label,arm,flush=True)
                row={};r["controls"].append(row)
                run(base,parent,label,arm,cap,source,row)
            x,y=r["controls"][:2]
            require(x["settings"]==y["settings"] and x["candidate"]["review_sha256"]==y["candidate"]["review_sha256"],
                    "matched normal controls")
        r["status"]="M03_GUARDED_CLI_CONTROLS_PASS"
    except Exception as exc:
        r.update(error_type=type(exc).__name__,error=str(exc)[:1000])
    finally:
        (a.evidence/"receipt.json").write_text(json.dumps(r,indent=2)+"\n")
        print(json.dumps(r,indent=2))
    return 0 if r["status"]=="M03_GUARDED_CLI_CONTROLS_PASS" else 2

if __name__=="__main__":
    raise SystemExit(main())
