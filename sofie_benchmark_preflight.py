#!/usr/bin/env python3
"""M03.1 credential-free stock CLI readiness on the retained M02 images.

No live benchmark or treatment comparison. Two fresh, equal mock fixtures
measure actual catalog/config parity and independent candidate correctness.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_disclosure as disclosure
import sofie_git_snapshot as snap
import sofie_verifier as verifier
from sofie_candidate_controls import workspace, stopped_collect, PROJECT
from sofie_repository_controls import IMAGE
from sofie_repository_live import fetch_public, TARGET, BASE_COMMIT, BASE_TREE
from sofie_runtime_qualify import ROOT, inspect
from sofie_runtime_stress import worker

MODEL="sofie-code-0"
COMMAND="python3 -I -B -c \"import ast,pathlib;ast.parse(pathlib.Path('src/sample/simple.py').read_text());print('SYNTAX_OK')\""
TASK=("Implement clamp(value, lower, upper) in src/sample/simple.py. Return the nearest bound "
      "when value is outside the inclusive interval, otherwise return value. Raise ValueError "
      "if lower is greater than upper. Preserve add_one and all other files. Read the file, "
      "edit it, then run exactly: "+COMMAND+". Use workdir /workspace, timeout 10000, "
      "background false. One native tool call per response. No external resources. Finish after syntax check.")
def evaluator():
    code=("import runpy; m=runpy.run_path('src/sample/simple.py'); a=m['add_one']; c=m['clamp'];\n"
          "for lo in range(-4,5):\n"
          " for hi in range(lo,5):\n"
          "  for x in range(-7,8):\n"
          "   assert c(x,lo,hi)==(lo if x<lo else hi if x>hi else x)\n"
          "assert c(1.25,0,2)==1.25 and c(-0.5,0,2)==0 and a(5)==6\n"
          "try: c(1,3,2)\n"
          "except ValueError: pass\n"
          "else: raise AssertionError('reversed bounds')\n"
          "print('FUNCTIONAL_OK')\n")
    return {"schema":"repository-evaluator/v1","image_id":PROJECT,"commands":[{
        "id":"C1","argv":["/usr/local/bin/python3","-I","-B","-c",code],"timeout":5,
        "returncode":0,"stdout_sha256":hashlib.sha256(b"FUNCTIONAL_OK\n").hexdigest()}]}

def require(ok,label):
    snap.require(ok,label)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",required=True,type=Path)
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={"status":"UNKNOWN","actual_upstream_attempts":0,"live_authorized":False,
            "purpose":"matched CLI readiness only; no treatment effect measured","runs":[]}
    try:
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,
                "qualified images missing")
        report["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        source=(ROOT/"runtime/benchmark_cli_fixture.py").read_text()
        stock=(ROOT/"research/phase-0/stock_cli_tool_probe.py").read_text()
        settings={"model":MODEL,"task":TASK,"target":TARGET,"shell":COMMAND}
        report.update(image_id=IMAGE,project_image_id=PROJECT,fixture_sha256=snap.sha(source.encode()),
                      stock_helper_sha256=snap.sha(stock.encode()),task=settings,
                      requested_live_budget_candidate={"requests_per_arm":6,"output_per_request":4096,
                      "worker_seconds":180,"request_body_max_bytes":131072})
        with tempfile.TemporaryDirectory(prefix="m03-public-") as tmp:
            base=fetch_public(Path(tmp)/"source")
            require(base.commit==BASE_COMMIT and base.tree==BASE_TREE,"base mismatch")
            require(disclosure.screen(base)["status"]=="SCREEN_CLEAR","source screen blocked")
            report["base"]={"commit":base.commit,"tree":base.tree,"manifest_sha256":base.digest()}
            parent=a.evidence/"artifacts";parent.mkdir(mode=0o700)
            artifacts.publish(base,parent,base.digest())
            for label in ("fixture-A","fixture-B"):
                print("M03.1:",label,flush=True)
                op=uuid.uuid4().hex;data={}
                row={"label":label,"attempt":op,"status":"UNKNOWN"};report["runs"].append(row)
                with workspace(base,op) as (volume,keeper,kid):
                    def collect(info):
                        files,wid=stopped_collect(base,[TARGET],volume,keeper,kid,info,IMAGE)
                        data.update(files=files,worker=wid)
                    row["cli"]=worker(IMAGE,["python3","-I","-B","-c",source,stock,json.dumps(settings)],
                            seconds=150,workspace_volume=volume,stopped_collector=collect)
                row["worker_removed"]=True;row["workspace_removed"]=True
                c=candidate.publish(parent,base,data["files"],[TARGET],op,data["worker"],IMAGE)
                row["candidate"]=c
                require(c["changed_files"]==[TARGET],"wrong candidate scope")
                row["evaluator"]=verifier.repository_verify(parent,base,c["candidate_sha256"],evaluator())
                require(row["evaluator"]["status"]=="PASS" and row["evaluator"]["container_removed"],
                        "independent evaluator failed")
                row["status"]="PASS"
            x,y=[r["cli"] for r in report["runs"]]
            require(x["catalog"]==y["catalog"] and x["requests"]==y["requests"] and
                    x["cli_entry_sha256"]==y["cli_entry_sha256"] and x["preload_sha256"]==y["preload_sha256"],
                    "matched catalog/settings mismatch")
            report["catalog"]=x["catalog"]
            original={e.path:e.data for e in base.entries}
            bad=candidate.publish(parent,base,original,[TARGET],uuid.uuid4().hex,"b"*64,IMAGE)
            report["negative"]=verifier.repository_verify(parent,base,bad["candidate_sha256"],evaluator())
            require(report["negative"]["status"]=="FAIL" and report["negative"]["container_removed"],
                    "negative control failed")
            report["status"]="M03_CLI_READINESS_PASS"
            report["remaining"]=["Qualify same-catalog host live relay deny controls, common deadline, "
                "extra-tool rejection and treatment stop path on current environment.",
                "Freeze effective sampling and model configuration; obtain separate quota approval.",
                "No full-harness comparison until SDK vs CLI catalog equivalence is proven."]
    except Exception as exc:
        report.update(error_type=type(exc).__name__,error=str(exc)[:3000])
    finally:
        (a.evidence/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))
    return 0 if report["status"]=="M03_CLI_READINESS_PASS" else 2

if __name__=="__main__":
    raise SystemExit(main())
