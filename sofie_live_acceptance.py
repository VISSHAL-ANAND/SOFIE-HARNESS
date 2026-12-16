"""W6: one explicitly authorized live acceptance through the product scheduler.

Creates a disposable, existing-source Python fixture and an operator-reviewed
specification/manifest. No new agent loop, mock builder, external model, or
automatic application of changes. Requires the matching deterministic receipt.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import sofie
import sofie_acceptance as acceptance
import sofie_engine as engine
import sofie_repository as repository
import sofie_spec as spec
import sofie_verifier as verifier
import sofie_workflow as wf

MODEL = "sofie-code-0"
BUDGET = 16
SOURCE = {
    "pricing.py": "from policy import MAX_DISCOUNT_PERCENT\n\n\ndef discounted_cents(amount_cents, percent):\n    return amount_cents\n",
    "invoice.py": "from pricing import discounted_cents\n\n\ndef invoice_total_cents(amounts, percent):\n    return sum(amounts)\n",
    "policy.py": "MAX_DISCOUNT_PERCENT = 30\n",
}
DOCUMENT = {
    "summary": "Correct an existing integer-cent pricing and invoice module.",
    "assumptions": ["Inputs are nonnegative integer cents and integer percentages.", "Only Python standard library is needed."],
    "issues": [],
    "requirements": [
        {"id":"R1","actor":"Caller","statement":"Calculate discounted integer cents using the read-only policy ceiling.",
         "acceptance":"Clamp percent to zero through MAX_DISCOUNT_PERCENT from policy.py; subtract floor(amount_cents * clamped percent / 100) from the original amount."},
        {"id":"R2","actor":"Caller","statement":"Calculate invoice total by summing line amounts then applying the verified pricing function once.",
         "acceptance":"invoice_total_cents(amounts, percent) returns discounted_cents(sum(amounts), percent), including an empty list."},
    ],
    "design":[
        {"id":"D1","requirements":["R1"],"approach":"Keep pricing.discounted_cents pure; import ceiling from unchanged policy.py; use integer arithmetic.","risks":["Rounding and boundary errors."]},
        {"id":"D2","requirements":["R2"],"approach":"Keep invoice.invoice_total_cents pure; delegate total to existing pricing function after summing.","risks":["Discounting individual lines can change rounding."]},
    ],
    "tasks":[
        {"id":"T1","title":"Correct pricing","requirements":["R1"],"depends_on":[],"files":["pricing.py"],
         "instructions":"Implement discounted_cents. Keep its signature and policy import. Do not edit invoice.py or policy.py.",
         "checks":[{"requirement":"R1","method":"Independent examples for normal discount, ceiling, negative percent and integer rounding."}]},
        {"id":"T2","title":"Correct invoice","requirements":["R2"],"depends_on":["T1"],"files":["invoice.py"],
         "instructions":"Implement invoice_total_cents by summing then calling discounted_cents once. Preserve verified pricing and policy.",
         "checks":[{"requirement":"R2","method":"Independent invoice examples, including empty invoice, rounding and ceiling; rerun all pricing checks."}]},
    ],
}


def require(ok,message):
    if not ok:
        raise engine.AdmissionError(message)


def gate(path):
    """Operator receipt is a local readiness record, not adversarial proof."""
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
                and st.st_nlink==1 and not st.st_mode&0o077 and st.st_size<=1048576,
                "Deterministic receipt must be a bounded private regular file.")
        raw=stream.read(1048577)
    row=verifier.strict_json(raw)
    native=row.get("native_scope",{})
    generic=row.get("generic_verifier",{})
    require(row.get("status")=="PASS" and row.get("stage")=="COMPLETE"
            and type(row.get("actual_upstream_attempts")) is int
            and row["actual_upstream_attempts"]==0
            and row.get("environment")==verifier.identity()
            and row.get("acceptance_source_sha256")==hashlib.sha256(Path(acceptance.__file__).read_bytes()).hexdigest()
            and native.get("status")=="MOCK_PASS" and native.get("container_removed") is True
            and type(native.get("actual_upstream_attempts")) is int and native["actual_upstream_attempts"]==0
            and generic.get("status")=="PASS"
            and generic.get("positive",{}).get("status")=="PASS"
            and generic.get("negative",{}).get("status")=="FAIL"
            and all(generic.get(k,{}).get("container_removed") is True for k in ("positive","negative"))
            and row.get("legacy_rest_regression",{}).get("status")=="PASS",
            "Matching successful deterministic acceptance receipt required.")
    return hashlib.sha256(raw).hexdigest()


def manifest_for(sha):
    checks=[]
    for i,(tid,rid,module,fn,args,expected) in enumerate((
        ("T1","R1","pricing","discounted_cents",[1500,20],1200),
        ("T1","R1","pricing","discounted_cents",[101,99],71),
        ("T1","R1","pricing","discounted_cents",[101,-10],101),
        ("T2","R2","invoice","invoice_total_cents",[[101,101],25],152),
        ("T2","R2","invoice","invoice_total_cents",[[],20],0),
        ("T2","R2","invoice","invoice_total_cents",[[1000,500],90],1050),
    ),1):
        checks.append({"id":"C"+str(i),"task_id":tid,"requirement_id":rid,"module":module,
                       "function":fn,"kind":"example","args":args,"kwargs":{},"expected":expected})
    return {"schema_version":1,"adapter":verifier.ADAPTER,"spec_sha256":sha,"checks":checks}


def prepare(root):
    sofie.init(root)
    for name,text in SOURCE.items():
        (root/name).write_bytes(text.encode())
    sid=sofie.create_session(root,DOCUMENT["summary"],MODEL)
    with sofie.session_lock(root,sid):
        view=spec.create(root,sofie.get_session(root,sid),list(SOURCE),DOCUMENT)
    return view,manifest_for(view["sha256"])


def run(root,gate_sha):
    view,manifest=prepare(root)
    sid=view["spec_id"]
    rid=None
    report={"kind":"verified-execution-v1-live-acceptance","status":"BLOCKED",
            "scratch":str(root),"spec_id":sid,"model":MODEL,"request_budget":BUDGET,
            "deterministic_receipt_sha256":gate_sha,"fixture":"existing pricing/invoice modules",
            "correctness":"UNKNOWN"}
    path=root/"live-acceptance.json"
    try:
        with sofie.session_lock(root,sid):
            print(json.dumps({"specification":view["document"],"revision_sha256":view["sha256"],
                              "acceptance_manifest":manifest},indent=2))
            require(sys.stdin.isatty(),"Interactive approval required.")
            require(input("Approve requirements, design and tasks of this exact fixture [type YES]: ")=="YES",
                    "Specification approval declined.")
            for stage in spec.STAGES:
                view=spec.approve(root,sid,stage,view["sha256"])
            verifier.validate_manifest(manifest,view)
            before=repository.snapshot(root,view["scope"])
            policy=engine.ExecutionPolicy(MODEL)
            engine.approve_workflow(before,policy,manifest,BUDGET)
            engine.preflight_workflow(root,view)
            # The normal workflow and budget controller, not a separate agent.
            key=engine.credential()
            try:
                rid=wf.create(root,view,manifest,before,policy.receipt(),verifier.identity(),BUDGET)
                report["run_id"]=rid
                print("SOFIE workflow ID: "+rid+" | scratch: "+str(root),file=sys.stderr)
                result=engine.execute_workflow(root,rid,key)
            finally:
                key=None
            report["workflow"]=result
            row=wf.inspect(root,rid)
            head=row["checkpoint"]
            history=wf.checkpoints(root,rid)
            report["checkpoints"]=history
            report["checks"]=[{"id":c["id"],"status":c["status"]} for c in head["evidence"]["checks"]]
            report["host_unchanged"]=repository.snapshot(root,list(SOURCE))==SOURCE
            report["policy_unchanged"]=head["payload"]["files"]["policy.py"]==SOURCE["policy.py"]
            report["review_diff_sha256"]=wf.review(root,rid)["diff_sha256"]
            accepted=(result["status"]=="VERIFIED" and result["correctness"]=="PASS"
                      and result["verified_tasks"]==["T1","T2"]
                      and 0<result["complete_upstream_attempts"]<=BUDGET
                      and len(history)==3 and result["external_fallback"] is False
                      and report["host_unchanged"] and report["policy_unchanged"]
                      and report["checks"]==[{"id":"C"+str(i),"status":"PASS"} for i in range(1,7)])
            report.update(status="PASS" if accepted else "BLOCKED",
                          correctness="PASS" if accepted else "UNKNOWN")
    except KeyboardInterrupt:
        report["status"]="INTERRUPTED"
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,sofie.SofieError) as exc:
        report["error_type"]=type(exc).__name__
        if isinstance(exc,engine.AdmissionError):
            report["diagnostic"]=str(exc)
    finally:
        if rid is not None:
            try:
                report["workflow"]=engine.current_workflow_summary(root,rid)
            except (OSError,ValueError,KeyError,TypeError,RuntimeError,sofie.SofieError):
                report["workflow_status_unavailable"]=True
        report["receipt_path"]=str(path)
        path.write_text(json.dumps(report,indent=2)+"\n")
        path.chmod(0o600)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--deterministic-receipt",required=True,type=Path)
    args=p.parse_args(argv)
    os.umask(0o077)
    try:
        gate_sha=gate(args.deterministic_receipt)
        root=Path(tempfile.mkdtemp(prefix="sofie-live-acceptance-"))
        report=run(root,gate_sha)
        print(json.dumps(report,indent=2))
        return 0 if report["status"]=="PASS" else 2
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,sofie.SofieError) as exc:
        print("W6 blocked: "+(str(exc) if isinstance(exc,engine.AdmissionError) else type(exc).__name__),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
