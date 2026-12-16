"""First real engineering workflow: SOFIE -> native build -> independent REST checks -> repair.

Only the explicit rest-api profile is supported. No host project is modified.
Generated Python executes only in disposable, network-isolated test workers.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import uuid

import sofie_runtime as runtime

FILES = ["app.py", "test_app.py"]
PROFILE = "rest-api"
CONTRACT = """Acceptance profile rest-api/v1:
Use Python standard library only. app.py exports WSGI callable app(environ, start_response).
Return JSON with Content-Type application/json.
GET /health -> 200 {"status":"ok"}.
GET /items -> 200 [] initially.
POST /items with {"name":"alpha"} -> 201 {"id":1,"name":"alpha"}.
GET /items/1 -> 200 {"id":1,"name":"alpha"}.
POST /items with empty name or malformed JSON -> 400 JSON object.
GET missing item or unknown route -> 404 JSON object.
GET /items after invalid requests -> 200 [{"id":1,"name":"alpha"}].
Use in-memory state. test_app.py contains runnable standard-library unittest tests.
Do not add dependencies, other files, external services, or a server startup on import.
The independent verifier runs these behaviors; do not claim verification yourself."""
CASES = [
    ("health", "GET", "/health", None, 200, {"status": "ok"}),
    ("initial_list", "GET", "/items", None, 200, []),
    ("create", "POST", "/items", '{"name":"alpha"}', 201, {"id": 1, "name": "alpha"}),
    ("get_created", "GET", "/items/1", None, 200, {"id": 1, "name": "alpha"}),
    ("empty_name", "POST", "/items", '{"name":""}', 400, None),
    ("malformed_json", "POST", "/items", "{", 400, None),
    ("missing_item", "GET", "/items/999", None, 404, None),
    ("unknown_route", "GET", "/unknown", None, 404, None),
    ("state_unchanged", "GET", "/items", None, 200, [{"id": 1, "name": "alpha"}]),
]
MAX_LOG = 256 * 1024
# Docker local logging defaults to compression, which requires >1 file.
# Explicitly disable compression for this single-file bounded log.
VERIFIER_LOG_ARGS = ("--log-driver", "local", "--log-opt", "max-size=1m",
                     "--log-opt", "max-file=1", "--log-opt", "compress=false")
PYTHON = "/opt/sofie-test-env/bin/python"

# This trusted wrapper receives approved candidate bytes on stdin, not a host mount.
# The HTTP server is a child process. Only the wrapper emits observations.
WORKER = r"""
import http.client, json, os, pathlib, socket, subprocess, sys, tempfile, time
assert os.geteuid() != 0
status = dict(line.split(':',1) for line in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in line)
assert int(status['CapEff'].strip(),16) == 0 and status['NoNewPrivs'].strip() == '1'
assert set(os.listdir('/sys/class/net')) == {'lo'}
assert not pathlib.Path('/var/run/docker.sock').exists()
assert not pathlib.Path('/run/docker.sock').exists()
data = json.loads(sys.stdin.buffer.read(65537))
assert set(data['files']) == {'app.py','test_app.py'}
with tempfile.TemporaryDirectory(prefix='sofie-check-', dir='/tmp') as directory:
    root = pathlib.Path(directory)
    for name, text in data['files'].items():
        assert isinstance(text, str) and 0 < len(text.encode()) <= 8192
        (root / name).write_text(text, encoding='utf-8')
    env = {'PATH':'/opt/sofie-test-env/bin:/usr/bin:/bin','HOME':'/tmp',
           'PYTHONDONTWRITEBYTECODE':'1','LANG':'C.UTF-8'}
    if data['mode'] == 'authored_tests':
        command = "import sys, unittest; suite=unittest.defaultTestLoader.discover(sys.argv[1],pattern='test_app.py'); n=suite.countTestCases(); result=unittest.TextTestRunner().run(suite); sys.exit(0 if n>0 and result.wasSuccessful() else 1)"
        proc = subprocess.run([sys.executable,'-I','-B','-c',command,str(root)],
                              cwd=directory,env=env,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
        print(json.dumps({'kind':'sofie_authored_tests','exit':proc.returncode}),flush=True)
    elif data['mode'] == 'http':
        command = "import sys; sys.path.insert(0,sys.argv[1]); from app import app; from wsgiref.simple_server import make_server; make_server('127.0.0.1',18765,app).serve_forever()"
        server = subprocess.Popen([sys.executable,'-I','-B','-c',command,str(root)],
                                  cwd=directory,env=env,stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic()+5
            ready = False
            while time.monotonic()<deadline and server.poll() is None:
                try:
                    with socket.create_connection(('127.0.0.1',18765),timeout=.2):
                        ready=True
                        break
                except OSError:
                    time.sleep(.05)
            rows=[]
            if ready:
                for label, method, path, body in data['cases']:
                    conn=http.client.HTTPConnection('127.0.0.1',18765,timeout=3)
                    try:
                        conn.request(method,path,body=body,headers={'Content-Type':'application/json'})
                        response=conn.getresponse()
                        raw=response.read(8193)
                        if len(raw)>8192:
                            raise ValueError('response bound')
                        try:
                            parsed=json.loads(raw)
                            valid=True
                        except (ValueError, UnicodeError):
                            parsed=None
                            valid=False
                        rows.append({'id':label,'status':response.status,'json_valid':valid,
                            'json_type':response.getheader('Content-Type','').split(';')[0].strip().lower() == 'application/json',
                            'body':parsed})
                    except (OSError, ValueError, http.client.HTTPException):
                        rows.append({'id':label,'transport_error':True})
                    finally:
                        conn.close()
            print(json.dumps({'kind':'sofie_http_observations','ready':ready,'rows':rows}),flush=True)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=2)
    else:
        raise ValueError('unknown verifier mode')
"""


def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("Engineering state must be private and not a symlink.")
    return path


def save(path, row):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(row, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def load_candidate(root, receipt, session_id):
    rid = receipt.get("build_id")
    if (not isinstance(rid, str) or not re.fullmatch(r"[0-9a-f]{32}", rid)
            or receipt.get("session_id") != session_id or receipt.get("mode") != "LIVE"
            or receipt.get("status") != "CANDIDATE_READY" or receipt.get("container_removed") is not True
            or receipt.get("image") != runtime.IMAGE or receipt.get("source_hashes") != runtime.source_identity()
            or receipt.get("files") != FILES or set(receipt.get("artifacts", {})) != set(FILES)):
        raise ValueError("Live candidate evidence mismatch.")
    # Derive path from the trusted state root, never from arbitrary receipt paths.
    build = root / ".sofie" / "builds" / rid
    for directory in (build.parent, build, build / "candidate"):
        st = directory.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("Unsafe candidate directory.")
    dest = build / "candidate"
    if set(p.name for p in dest.iterdir()) != set(FILES):
        raise ValueError("Unexpected candidate inventory.")
    files = {}
    for name in FILES:
        fd = os.open(dest / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not 0 < st.st_size <= runtime.MAX_FILE:
                raise ValueError("Unsafe candidate file.")
            raw = stream.read(runtime.MAX_FILE + 1)
        if (len(raw) != st.st_size or b"\0" in raw
                or hashlib.sha256(raw).hexdigest() != receipt["artifacts"][name]):
            raise ValueError("Candidate bytes differ from build receipt.")
        files[name] = raw.decode("utf-8")
    return files


def verdict(observations):
    if not isinstance(observations, dict) or observations.get("kind") != "sofie_http_observations":
        return {"status": "UNKNOWN", "checks": [], "reason": "missing_observations"}
    if observations.get("ready") is False and observations.get("rows") == []:
        return {"status": "FAIL", "checks": [{"id": "server_startup", "pass": False}]}
    rows = observations.get("rows")
    if observations.get("ready") is not True or not isinstance(rows, list) or len(rows) != len(CASES):
        return {"status": "UNKNOWN", "checks": [], "reason": "incomplete_observations"}
    checks = []
    for row, (label, _, _, _, code, expected) in zip(rows, CASES):
        if not isinstance(row, dict) or row.get("id") != label:
            return {"status": "UNKNOWN", "checks": [], "reason": "observation_identity"}
        body = row.get("body")
        # JSON comparison by canonical encoding distinguishes booleans and integers.
        match = isinstance(body, dict) if expected is None else (
            json.dumps(body, sort_keys=True) == json.dumps(expected, sort_keys=True))
        ok = (row.get("status") == code and row.get("json_valid") is True
              and row.get("json_type") is True and match)
        checks.append({"id": label, "pass": ok, "expected_status": code,
                       "observed_status": row.get("status") if type(row.get("status")) is int else None})
    return {"status": "PASS" if all(c["pass"] for c in checks) else "FAIL", "checks": checks}


def sandbox(files, mode, directory):
    if mode not in ("http", "authored_tests") or set(files) != set(FILES):
        raise ValueError("Unsupported verification scope.")
    if os.geteuid() == 0:
        raise ValueError("Normal operator required.")
    name = "sofie-verify-" + uuid.uuid4().hex
    created = False
    result = {"status": "UNKNOWN", "mode": mode}
    try:
        image = json.loads(subprocess.check_output(["docker","image","inspect",runtime.IMAGE],timeout=30))[0]
        if image["Id"] != runtime.IMAGE:
            raise ValueError("Verifier image identity mismatch.")
        cmd = ["docker","create","-i","--name",name,"--network","none",
               "--cap-drop","ALL","--security-opt","no-new-privileges","--read-only",
               "--tmpfs","/tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777",
               "--memory","512m","--memory-swap","512m","--cpus","1","--pids-limit","64",
               "--ipc","private","--init","--user",str(os.getuid())+":"+str(os.getgid()),
               *VERIFIER_LOG_ARGS,
               "--entrypoint","/usr/bin/env",runtime.IMAGE,"-i","HOME=/tmp",
               "PATH=/opt/sofie-test-env/bin:/usr/bin:/bin","PYTHONDONTWRITEBYTECODE=1",
               PYTHON,"-I","-B","-c",WORKER]
        subprocess.run(cmd,check=True,timeout=30,stdout=subprocess.DEVNULL)
        created=True
        info=json.loads(subprocess.check_output(["docker","inspect",name],timeout=30))[0]
        hc=info["HostConfig"]
        if (info["Image"] != runtime.IMAGE or hc["NetworkMode"]!="none" or hc["Privileged"]
                or "ALL" not in (hc.get("CapDrop") or []) or not hc["ReadonlyRootfs"]
                or set(hc.get("Tmpfs") or {})!={"/tmp"} or hc.get("Binds")
                or any(m.get("Type")!="tmpfs" or m.get("Destination")!="/tmp" for m in info["Mounts"])
                or hc.get("Devices") or hc.get("PidMode") not in ("","private")
                or hc.get("IpcMode")!="private" or hc.get("Memory")!=512*1024**2
                or hc.get("PidsLimit")!=64 or hc.get("NanoCpus")!=1_000_000_000
                or info["Config"]["User"]!=str(os.getuid())+":"+str(os.getgid())
                or not any(str(x).startswith("no-new-privileges") for x in hc.get("SecurityOpt",[]))):
            raise ValueError("Verifier isolation mismatch.")
        payload=json.dumps({"mode":mode,"files":files,"cases":[c[:4] for c in CASES]},
                           ensure_ascii=False).encode()
        if len(payload)>65536:
            raise ValueError("Verifier input bound.")
        log=directory/(mode+".log")
        with log.open("wb") as out:
            proc=subprocess.run(["docker","start","-ai",name],input=payload,
                                stdout=out,stderr=subprocess.STDOUT,timeout=60,check=False)
        result["container_exit"]=proc.returncode
        result["log_path"]=str(log)
        with log.open("rb") as stream:
            raw=stream.read(MAX_LOG+1)
        if len(raw)>MAX_LOG:
            result["diagnostic"]="VERIFIER_LOG_LIMIT"
            raise ValueError("Verifier log exceeded bound.")
        if proc.returncode!=0:
            result["diagnostic"]="VERIFIER_CONTAINER_EXIT_NONZERO"
            raise ValueError("Verifier container failed; inspect private log.")
        rows=[]
        kind="sofie_http_observations" if mode=="http" else "sofie_authored_tests"
        for line in raw.splitlines():
            try:
                row=json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if isinstance(row,dict) and row.get("kind")==kind:
                rows.append(row)
        if len(rows)!=1:
            raise ValueError("Missing or duplicate verifier record.")
        if mode=="http":
            result.update(verdict(rows[0]))
        else:
            code=rows[0].get("exit")
            if type(code) is not int:
                raise ValueError("Malformed authored-test record.")
            result.update(status="PASS" if code==0 else "FAIL",test_process_exit=code)
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
        result.update(status="UNKNOWN",error_type=type(exc).__name__)
    finally:
        result["container_removed"]=not created or subprocess.run(
            ["docker","rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            timeout=30,check=False).returncode==0
        if not result["container_removed"]:
            result["status"]="UNKNOWN"
    return result


def evaluate(files, directory):
    http=sandbox(files,"http",directory)
    tests=sandbox(files,"authored_tests",directory) if http["status"]!="UNKNOWN" else {"status":"UNKNOWN"}
    status=("UNKNOWN" if "UNKNOWN" in (http["status"],tests["status"]) else
            "PASS" if http["status"]==tests["status"]=="PASS" else "FAIL")
    return {"status":status,"http":http,"authored_tests":tests,
            "scope":"rest-api/v1 only; authored tests are not independent evidence"}


def verifier_readiness(directory):
    # Negative control: intentionally not a REST implementation. Establish
    # that the test runtime starts, observes real HTTP failures, and can run
    # a nonempty unittest suite before spending any model requests.
    files = {
        "app.py": 'def app(environ, start_response):\n    start_response("503 Service Unavailable", [("Content-Type", "application/json")])\n    return [b"{}"]\n',
        "test_app.py": 'import unittest\nclass Smoke(unittest.TestCase):\n    def test_smoke(self):\n        self.assertEqual(1, 1)\n',
    }
    result=evaluate(files,directory)
    checks=result["http"].get("checks",[])
    ok=(result["http"]["status"]=="FAIL" and len(checks)==len(CASES)
        and all(c.get("observed_status")==503 and c["pass"] is False for c in checks)
        and result["authored_tests"]["status"]=="PASS")
    return {"status":"PASS" if ok else "BLOCKED","negative_control":result}


def repair_feedback(result):
    failed=[c["id"] for c in result["http"].get("checks",[]) if not c["pass"]]
    return "Independent failed checks: "+(", ".join(failed) or "none")+". Authored unittest suite: "+result["authored_tests"]["status"]+". Regenerate both files to satisfy the same contract."


def run(root, session, key, max_repairs=1, *, builder=runtime.build, evaluator=evaluate, readiness=verifier_readiness):
    if type(max_repairs) is not int or max_repairs not in (0,1):
        raise ValueError("At most one repair is supported.")
    if session["model"] not in runtime.protocol.MODELS or not key:
        raise ValueError("Approved SOFIE alias and credential required.")
    if not runtime.mock_qualified(root,session["id"],FILES):
        raise ValueError("Matching native mock acceptance required.")
    parent=private_directory(root/".sofie"/"engineering")
    rid=uuid.uuid4().hex
    directory=parent/rid
    directory.mkdir(mode=0o700)
    report={"engineering_id":rid,"session_id":session["id"],"model":session["model"],
            "profile":"rest-api/v1","status":"RUNNING","correctness":"UNKNOWN",
            "max_upstream_requests":runtime.CAP*(1+max_repairs),"rounds":[],
            "source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "project_modified":False,"external_fallback":False}
    path=directory/"receipt.json"
    report["receipt_path"]=str(path)
    save(path,report)
    feedback=""
    try:
        print("SOFIE engineering: isolated verifier readiness",flush=True)
        ready_dir=directory/"verifier-readiness"
        ready_dir.mkdir(mode=0o700)
        report["verifier_readiness"]=readiness(ready_dir)
        save(path,report)
        if report["verifier_readiness"]["status"]!="PASS":
            report["status"]="VERIFIER_NOT_READY"
            return report
        for index in range(max_repairs+1):
            report.update(status="RUNNING",correctness="UNKNOWN")
            save(path,report)
            round_dir=directory/("round-"+str(index+1))
            round_dir.mkdir(mode=0o700)
            task=session["task"]+"\n\n"+CONTRACT
            if feedback:
                task+="\n\nRepair feedback from previous independent evaluation:\n"+feedback
            work={**session,"task":task}
            print("SOFIE engineering round "+str(index+1)+": native implementation",flush=True)
            candidate=builder(root,work,FILES,key)
            row={"round":index+1,"build_id":candidate.get("build_id"),
                 "build_status":candidate.get("status"),"actual_upstream_attempts":candidate.get("actual_upstream_attempts")}
            control=candidate.get("execution_control")
            if isinstance(control,dict):
                row["execution_control"]={k:control.get(k) for k in (
                    "attempts","settled","in_flight","accepted","response_rejected","transport_errors",
                    "denied","stop_reason","known_usage","complete_usage","missing_usage")}
                row["response_failure_reasons"]=[
                    r.get("reason") for r in control.get("requests",[]) if r.get("reason")]
            if candidate.get("worker_stop_reason"):
                row["worker_stop_reason"]=candidate["worker_stop_reason"]
            report["rounds"].append(row)
            save(path,report)
            if candidate.get("status")!="CANDIDATE_READY":
                report.update(status="BUILD_BLOCKED",correctness="UNKNOWN")
                break
            files=load_candidate(root,candidate,session["id"])
            print("SOFIE engineering round "+str(index+1)+": independent HTTP and authored-test checks",flush=True)
            result=evaluator(files,round_dir)
            row["verification"]=result
            row["artifacts"]=candidate["artifacts"]
            row["candidate_directory"]=candidate["candidate_directory"]
            save(path,report)
            if result["status"]=="PASS":
                report.update(status="VERIFIED_PROFILE",correctness="PASS",accepted_build_id=candidate["build_id"])
                break
            if result["status"]=="UNKNOWN":
                report.update(status="VERIFICATION_BLOCKED",correctness="UNKNOWN")
                break
            report.update(status="CHECKS_FAILED",correctness="FAIL")
            feedback=repair_feedback(result)
        else:
            report["status"]="CHECKS_FAILED"
    except KeyboardInterrupt:
        report.update(status="INTERRUPTED",correctness="UNKNOWN")
        raise
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as exc:
        report.update(status="FAILED_OR_UNKNOWN",correctness="UNKNOWN",error_type=type(exc).__name__)
    finally:
        values=[r.get("actual_upstream_attempts") for r in report["rounds"]]
        report["known_upstream_attempts"]=sum(v for v in values if type(v) is int)
        report["complete_upstream_attempts"]=sum(values) if values and all(type(v) is int for v in values) else None
        save(path,report)
    return report
