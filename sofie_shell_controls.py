#!/usr/bin/env python3
"""Qualify host shell deadline and structured native completion without inference."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from sofie_repository_controls import IMAGE, control
from sofie_runtime_qualify import ROOT, inspect
from sofie_runtime_stress import ControlStop

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence",type=Path,required=True)
    args=parser.parse_args()
    args.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={"status":"UNKNOWN","model_requests":0,"live_repository_enabled":False,"checks":{}}
    try:
        if inspect("image",IMAGE)["Id"]!=IMAGE:
            raise RuntimeError("qualified image missing")
        report["image_id"]=IMAGE
        report["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        adapter=(ROOT/"runtime/repository_agent.ts").read_text()
        report["adapter_sha256"]=hashlib.sha256(adapter.encode()).hexdigest()
        for mode in ("positive","timeout"):
            print("M02.6 shell guard:",mode,flush=True)
            report["checks"][mode]=control(IMAGE,mode,adapter,guarded=True)
        report["status"]="SHELL_SUPERVISOR_CONTROLS_PASS"
    except Exception as exc:
        report.update(error_type=type(exc).__name__,error=str(exc)[:3000])
        if isinstance(exc,ControlStop):
            report["diagnostics"]=exc.output
        raise
    finally:
        (args.evidence/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
