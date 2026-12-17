"""One credential-free acceptance entry point for verified execution V1.

Default: offline suite + actual retained-image native/verification controls.
No real SOFIE API calls. Scratch project and private evidence are preserved.
"""
import argparse
import contextlib
import hashlib
import subprocess
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent


def offline(report_path=None):
    import sofie_test_evidence as evidence
    from datetime import datetime,timezone
    stream=io.StringIO()
    identity=evidence.repository_identity(HERE) if report_path is not None else None
    started=datetime.now(timezone.utc).isoformat()
    suite=unittest.defaultTestLoader.discover(str(HERE/"tests"),pattern="test_sofie*.py")
    planned=evidence.inventory(suite)
    with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
        result=unittest.TextTestRunner(stream=stream,verbosity=1,resultclass=evidence.RecordingResult).run(suite)
    detail=evidence.report(result,planned,identity,started)
    if report_path is not None:
        evidence.save_and_emit(detail,report_path)
    if not result.wasSuccessful():
        print(stream.getvalue(),file=sys.stderr)
    return {"status":detail["status"],
            "tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
            "skipped":len(result.skipped)}


def isolated():
    import sofie
    import sofie_runtime as runtime
    import sofie_verifier as verifier
    import sofie_engineering as legacy

    # Keep all scratch state private and separate from the user's project.
    scratch=Path(tempfile.mkdtemp(prefix="sofie-verified-acceptance-"))
    result={"status":"BLOCKED","scratch":str(scratch),"actual_upstream_attempts":0}
    try:
        result["environment"]=verifier.identity()
        result["acceptance_source_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        sofie.init(scratch)
        sid=sofie.create_session(scratch,"Native scope acceptance fixture","sofie-code-0")
        session=sofie.get_session(scratch,sid)
        result["stage"]="native_scope"
        native=runtime.build(scratch,session,["src/app.py","src/helper.py"],writable=["src/app.py"])
        result["native_scope"]={"status":native["status"],"receipt":native["receipt_path"],
                                "container_removed":native.get("container_removed"),
                                "actual_upstream_attempts":native.get("actual_upstream_attempts")}
        if native["status"]!="MOCK_PASS" or native["actual_upstream_attempts"]!=0 or native["container_removed"] is not True:
            return result
        result["stage"]="generic_verifier"
        current=verifier.readiness()
        result["generic_verifier"]=current
        if current["status"]!="PASS":
            return result
        result["stage"]="legacy_rest_regression"
        directory=scratch/"rest-control"
        directory.mkdir(mode=0o700)
        rest=legacy.verifier_readiness(directory)
        result["legacy_rest_regression"]=rest
        if rest["status"]!="PASS":
            return result
        result.update(status="PASS",stage="COMPLETE")
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as exc:
        result["error_type"]=type(exc).__name__
    finally:
        path=scratch/"acceptance.json"
        result["receipt_path"]=str(path)
        path.write_text(json.dumps(result,indent=2)+"\n")
        path.chmod(0o600)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline",action="store_true",help="Run only the credential-free unit/integration suite")
    parser.add_argument("--repository-offline",action="store_true",help="Consolidated M02 credential-free gate; requires qualified local images")
    parser.add_argument("--evidence",type=Path)
    parser.add_argument("--test-report",type=Path,help="Write exclusive sanitized offline per-case evidence JSON")
    parser.add_argument("--relay-receipt",type=Path)
    args=parser.parse_args(argv)
    if args.repository_offline and (args.offline or args.evidence is None or args.relay_receipt is None):
        parser.error("--repository-offline requires --evidence and --relay-receipt, without --offline")
    if args.test_report is not None and not args.offline:
        parser.error("--test-report requires --offline")
    os.umask(0o077)
    report={"kind":"verified-execution-v1-acceptance","mode":"OFFLINE" if args.offline else "DETERMINISTIC",
            "model_inference":False,"offline":offline(args.test_report),"status":"BLOCKED"}
    if report["offline"]["status"]=="PASS" and not report["offline"]["skipped"]:
        if args.repository_offline:
            from sofie_repository_acceptance import run
            details=run(args.evidence,args.relay_receipt)
            details["offline_regression"]=report["offline"]
            (args.evidence/"receipt.json").write_text(json.dumps(details,indent=2)+"\n")
            report["repository"]={"status":details["status"],"receipt":str(args.evidence/"receipt.json")}
            report["status"]="PASS" if details["status"]=="REPOSITORY_OFFLINE_ACCEPTANCE_PASS" else "BLOCKED"
        elif args.offline:
            report["status"]="PASS"
        else:
            details=isolated()
            report["status"]=details["status"]
            summary={k:details[k] for k in ("status","stage","receipt_path","actual_upstream_attempts","error_type") if k in details}
            if "native_scope" in details:
                summary["native_scope"]=details["native_scope"]
            if "generic_verifier" in details:
                control=details["generic_verifier"]
                summary["generic_verifier"]={k:({p:control[k].get(p) for p in ("status","reason","transport","container_removed")}
                    if k in ("positive","negative") else control[k]) for k in ("status","positive","negative") if k in control}
            if "legacy_rest_regression" in details:
                summary["legacy_rest_regression"]=details["legacy_rest_regression"]["status"]
            report["isolated"]=summary
    print(json.dumps(report,indent=2))
    return 0 if report["status"]=="PASS" else 2


if __name__=="__main__":
    sys.exit(main())
