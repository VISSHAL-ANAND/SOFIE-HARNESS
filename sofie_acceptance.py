"""One credential-free acceptance entry point for verified execution V1.

Default: offline suite + actual retained-image native/verification controls.
No real SOFIE API calls. Scratch project and private evidence are preserved.
"""
import argparse
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent


def offline():
    stream=io.StringIO()
    suite=unittest.defaultTestLoader.discover(str(HERE/"tests"),pattern="test_sofie*.py")
    result=unittest.TextTestRunner(stream=stream,verbosity=1).run(suite)
    if not result.wasSuccessful():
        print(stream.getvalue(),file=sys.stderr)
    return {"status":"PASS" if result.wasSuccessful() else "FAIL",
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
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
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
    args=parser.parse_args(argv)
    os.umask(0o077)
    report={"kind":"verified-execution-v1-acceptance","mode":"OFFLINE" if args.offline else "DETERMINISTIC",
            "model_inference":False,"offline":offline(),"status":"BLOCKED"}
    if report["offline"]["status"]=="PASS" and not report["offline"]["skipped"]:
        if args.offline:
            report["status"]="PASS"
        else:
            report["isolated"]=isolated()
            report["status"]=report["isolated"]["status"]
    print(json.dumps(report,indent=2))
    return 0 if report["status"]=="PASS" else 2


if __name__=="__main__":
    sys.exit(main())
