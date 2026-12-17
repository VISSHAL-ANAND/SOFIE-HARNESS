"""W2: reusable host oracle and bounded isolated observation adapter.

This module never imports candidate modules on the host. Expected answers
remain in the operator's private manifest; the worker receives inputs only.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import tempfile
import time
import uuid

import sofie_runtime as runtime
import sofie_workflow as wf

ADAPTER="python-function/v1"
WORKER=Path(__file__).resolve().parent/"runtime"/"verifier_worker.py"
PYTHON="/opt/sofie-test-env/bin/python"
MAX_CHECKS=32
MAX_INVOCATIONS=128
MAX_INPUT=524288
MAX_OUTPUT=1048576
MAX_VALUE=65536
TIMEOUT=30
SHRINK_LIMIT=8
ID=re.compile(r"C[1-9][0-9]{0,2}\Z")
IDENT=re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")


class VerificationError(ValueError):
    pass


def require(ok,message):
    if not ok:
        raise VerificationError(message)


def fields(row,names):
    require(isinstance(row,dict) and set(row)==set(names),"Invalid verifier record fields.")


def strict_json(raw,limit=MAX_OUTPUT):
    require(isinstance(raw,(bytes,str)) and len(raw if isinstance(raw,bytes) else raw.encode())<=limit,
            "Observation JSON exceeds bound.")
    def unique(pairs):
        value={}
        for key,item in pairs:
            require(key not in value,"Duplicate observation JSON key.")
            value[key]=item
        return value
    def invalid(_):
        raise VerificationError("Nonfinite observation JSON.")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)


def json_value(value,depth=0):
    """Strict finite, bounded JSON types; bool is not int."""
    require(depth<=8,"JSON nesting exceeds verifier bound.")
    t=type(value)
    if value is None or t is bool:
        return
    if t is int:
        require(-(2**63)<=value<2**63,"Integer exceeds verifier bound.")
    elif t is float:
        require(math.isfinite(value),"Nonfinite verifier value.")
    elif t is str:
        require(len(value.encode())<=8192,"String exceeds verifier bound.")
    elif t is list:
        require(len(value)<=128,"Array exceeds verifier bound.")
        for item in value:
            json_value(item,depth+1)
    elif t is dict:
        require(len(value)<=128,"Object exceeds verifier bound.")
        for k,v in value.items():
            require(type(k) is str and len(k.encode())<=256,"Invalid JSON object key.")
            json_value(v,depth+1)
    else:
        raise VerificationError("Unsupported JSON value type.")


def bounded_value(value):
    json_value(value)
    require(len(wf.canonical(value).encode())<=MAX_VALUE,"Value exceeds serialized bound.")


def module_path(module,scope):
    require(type(module) is str and len(module)<=180 and all(IDENT.fullmatch(p) for p in module.split(".")),
            "Invalid module name.")
    require(module.split(".")[0] not in sys.stdlib_module_names,"Module name conflicts with standard library.")
    stem=module.replace(".","/")
    matches=[p for p in (stem+".py",stem+"/__init__.py") if p in scope]
    require(len(matches)==1,"Module must identify exactly one approved Python source file.")
    return matches[0]


def validate_manifest(manifest,view):
    fields(manifest,("schema_version","adapter","spec_sha256","checks"))
    require(type(manifest["schema_version"]) is int and manifest["schema_version"]==1
            and manifest["adapter"]==ADAPTER,"Unsupported acceptance adapter.")
    require(view.get("status")=="APPROVED" and manifest["spec_sha256"]==view["sha256"],
            "Acceptance manifest must bind the approved specification revision.")
    scope=view["scope"]
    runtime.approved_files(scope)
    require(all(p.endswith(".py") for p in scope),"V1 verifier supports Python-only source snapshots.")
    tasks={t["id"]:set(t["requirements"]) for t in view["document"]["tasks"]}
    checks=manifest["checks"]
    require(isinstance(checks,list) and 1<=len(checks)<=MAX_CHECKS,"Invalid acceptance check count.")
    seen=set()
    covered=set()
    invocations=0
    common={"id","task_id","requirement_id","module","function","kind"}
    for check in checks:
        require(isinstance(check,dict),"Invalid acceptance check.")
        kind=check.get("kind")
        if kind=="example":
            fields(check,common|{"args","kwargs","expected"})
        elif kind=="property":
            fields(check,common|{"predicate","generator"})
        else:
            raise VerificationError("Unknown acceptance check kind.")
        cid=check["id"]
        require(type(cid) is str and ID.fullmatch(cid) and cid not in seen,"Invalid or duplicate acceptance check ID.")
        seen.add(cid)
        tid,rid=check["task_id"],check["requirement_id"]
        require(type(tid) is str and type(rid) is str and tid in tasks and rid in tasks[tid],
                "Check references a task or requirement outside its approved mapping.")
        covered.add((tid,rid))
        module_path(check["module"],scope)
        require(type(check["function"]) is str and IDENT.fullmatch(check["function"]),
                "Invalid function name.")
        if kind=="example":
            require(type(check["args"]) is list and type(check["kwargs"]) is dict
                    and all(IDENT.fullmatch(k) for k in check["kwargs"] if type(k) is str)
                    and all(type(k) is str for k in check["kwargs"]),"Invalid function arguments.")
            for value in (check["args"],check["kwargs"],check["expected"]):
                bounded_value(value)
            invocations+=1
        else:
            require(check["predicate"] in ("commutative","idempotent"),"Unsupported property predicate.")
            g=check["generator"]
            fields(g,("version","seed","cases","low","high"))
            require(g["version"]=="int-v1" and all(type(g[k]) is int for k in ("seed","cases","low","high"))
                    and 0<=g["seed"]<2**63 and 1<=g["cases"]<=64
                    and -1000000<=g["low"]<=g["high"]<=1000000,"Invalid integer generator.")
            invocations+=2*g["cases"]
    require(covered=={(t,r) for t,reqs in tasks.items() for r in reqs},
            "Missing independent acceptance mapping for a task requirement.")
    require(invocations<=MAX_INVOCATIONS,"Acceptance invocation budget exceeded.")
    require(len(wf.canonical(manifest).encode())<=65536,"Acceptance manifest exceeds byte bound.")
    return manifest


def integer(g,index,slot):
    # Stable across Python versions; no dependency on the global random state.
    raw=hashlib.sha256(("sofie-int-v1:"+str(g["seed"])+":"+str(index)+":"+str(slot)).encode()).digest()
    return g["low"]+int.from_bytes(raw[:8],"big")%(g["high"]-g["low"]+1)


def cases(manifest,view,task_ids):
    validate_manifest(manifest,view)
    require(isinstance(task_ids,(list,tuple,set)) and bool(task_ids),"No tasks selected for verification.")
    wanted=set(task_ids)
    allowed={t["id"] for t in view["document"]["tasks"]}
    require(wanted<=allowed,"Unknown task selected for verification.")
    out=[]
    for check in manifest["checks"]:
        if check["task_id"] not in wanted:
            continue
        base={"module":check["module"],"path":module_path(check["module"],view["scope"]),
              "function":check["function"]}
        if check["kind"]=="example":
            call={**base,"id":check["id"]+":0","predicate":"equals",
                  "args":check["args"],"kwargs":check["kwargs"]}
            out.append((check,call))
        else:
            g=check["generator"]
            n=2 if check["predicate"]=="commutative" else 1
            for index in range(g["cases"]):
                call={**base,"id":check["id"]+":"+str(index),"predicate":check["predicate"],
                      "args":[integer(g,index,j) for j in range(n)],"kwargs":{}}
                out.append((check,call))
    return out


def identity():
    here=Path(__file__).resolve().parent
    paths=[Path(__file__),WORKER,Path(wf.__file__),here/"sofie_spec.py",
           here/"sofie_engine.py",here/"sofie_repository.py",here/"sofie.py",
           here/"sofie_workflow.py",here/"sofie_candidate.py",here/"sofie_artifacts.py",
           here/"sofie_telemetry.py",here/"sofie_resource_budget.py"]
    return {"adapter":ADAPTER,"image":runtime.IMAGE,"runtime":runtime.source_identity(),
            "components":{str(p.resolve().relative_to(here)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}


def bounded_attach(name,payload):
    """Bound host capture as bytes arrive, not after an unlimited communicate."""
    deadline=time.monotonic()+TIMEOUT
    data=bytearray()
    with tempfile.TemporaryFile() as inp:
        inp.write(payload)
        inp.seek(0)
        proc=subprocess.Popen(["docker","start","-ai",name],stdin=inp,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:
                        raise TimeoutError("Verifier deadline.")
                    if not sel.select(timeout=min(remaining,0.25)):
                        continue
                    chunk=os.read(proc.stdout.fileno(),65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data)>MAX_OUTPUT:
                        raise VerificationError("Verifier output bound.")
            remaining=max(0.01,deadline-time.monotonic())
            if proc.wait(timeout=remaining)!=0:
                raise VerificationError("Verifier worker failed.")
            return bytes(data)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()


def isolated(info,user,*,image=None,tmp_size="32m"):
    image=runtime.IMAGE if image is None else image
    h=info["HostConfig"]
    opts=h.get("SecurityOpt") or []
    tmp=h.get("Tmpfs") or {}
    flags=set(tmp.get("/tmp","").split(","))
    return (info["Image"]==image and info["Config"]["User"]==user
            and h["NetworkMode"]=="none" and not h["Privileged"] and h["ReadonlyRootfs"]
            and "ALL" in (h.get("CapDrop") or []) and not h.get("CapAdd")
            and not h.get("Binds") and not h.get("Devices") and not h.get("DeviceRequests")
            and h.get("PidMode") in ("","private") and h.get("IpcMode")=="private"
            and h.get("Memory")==512*1024**2 and h.get("MemorySwap")==512*1024**2
            and h.get("NanoCpus")==1000000000 and h.get("PidsLimit")==64
            and not h.get("OomKillDisable") and set(tmp)=={"/tmp"}
            and {"nosuid","nodev","noexec"}<=flags
            and bool(flags & {"size="+tmp_size,"size="+str(int(tmp_size[:-1])*1024**2)})
            and all(m.get("Type")=="tmpfs" and m.get("Destination")=="/tmp" for m in info["Mounts"])
            and any(o in ("no-new-privileges","no-new-privileges:true") for o in opts)
            and not any("unconfined" in o for o in opts))


def worker_transport(name,payload,image_id,python,tmp_size):
    """Shared qualified constructor; callers own unconditional cleanup."""
    phase="IMAGE_INSPECT"
    image=json.loads(subprocess.check_output(["docker","image","inspect",image_id],timeout=30))[0]
    require(image["Id"]==image_id,"Verifier image identity mismatch.")
    user=str(os.getuid())+":"+str(os.getgid())
    cmd=["docker","create","-i","--name",name,"--network","none","--cap-drop","ALL",
         "--security-opt","no-new-privileges","--read-only",
         "--tmpfs","/tmp:rw,nosuid,nodev,noexec,size="+tmp_size+",mode=1777",
         "--memory","512m","--memory-swap","512m","--cpus","1","--pids-limit","64",
         "--ipc","private","--init","--user",user,"--log-driver","local",
         "--log-opt","max-size=1m","--log-opt","max-file=1","--log-opt","compress=false",
         "--entrypoint","/usr/bin/env",image_id,"-i","HOME=/tmp",
         "PATH=/opt/sofie-test-env/bin:/usr/bin:/bin","PYTHONDONTWRITEBYTECODE=1",
         python,"-I","-B","-c",WORKER.read_text()]
    attempted=True
    phase="CREATE"
    subprocess.run(cmd,check=True,timeout=30,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    phase="ISOLATION_INSPECT"
    info=json.loads(subprocess.check_output(["docker","inspect",name],timeout=30))[0]
    require(isolated(info,user,image=image_id,tmp_size=tmp_size),"Verifier isolation mismatch.")
    phase="ATTACH"
    return bounded_attach(name,payload)


def docker_observe(files,calls):
    """One bounded batch, no model access, host mounts or expected results."""
    started=time.monotonic()
    name="sofie-oracle-"+uuid.uuid4().hex
    result={"status":"UNKNOWN","reason":"WORKER_NOT_STARTED","container_removed":False}
    attempted=False
    phase="INPUT"
    try:
        require(os.geteuid()!=0,"Run verifier as normal operator.")
        wf.snapshot_payload(files)
        require(1<=len(calls)<=MAX_INVOCATIONS,"Verifier case bound.")
        # Defense in depth: accept only the worker's input schema.
        seen=set()
        for call in calls:
            fields(call,("id","module","path","function","args","kwargs","predicate"))
            cid=call["id"]
            require(type(cid) is str and bool(re.fullmatch(r"C[1-9][0-9]{0,2}:[0-9]{1,2}(?::shrink:[0-9]{1,2})?",cid))
                    and cid not in seen,"Invalid or duplicate case ID.")
            seen.add(cid)
            require(call["path"]==module_path(call["module"],files) and type(call["function"]) is str
                    and IDENT.fullmatch(call["function"]) and call["predicate"] in ("equals","idempotent","commutative"),
                    "Invalid observation request.")
            require(type(call["args"]) is list and type(call["kwargs"]) is dict,"Invalid observation arguments.")
            if call["predicate"]!="equals":
                require(not call["kwargs"] and len(call["args"])==(2 if call["predicate"]=="commutative" else 1)
                        and all(type(x) is int for x in call["args"]),"Invalid property arguments.")
            bounded_value(call["args"])
            bounded_value(call["kwargs"])
        payload=wf.canonical({"files":files,"calls":calls}).encode()
        require(len(payload)<=MAX_INPUT,"Verifier input bound.")
        phase="ATTACH"
        attempted=True
        raw=worker_transport(name,payload,runtime.IMAGE,PYTHON,"32m")
        phase="PARSE"
        data=strict_json(raw)
        fields(data,("kind","rows"))
        require(data["kind"]=="sofie_function_observations_v1" and type(data["rows"]) is list,
                "Invalid observation envelope.")
        result={"status":"OK","rows":data["rows"]}
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,subprocess.SubprocessError,RuntimeError) as exc:
        result={"status":"UNKNOWN","reason":"ISOLATION_OR_OBSERVATION_ERROR",
                "phase":phase,"error_type":type(exc).__name__}
    finally:
        if attempted:
            try:
                result["container_removed"]=subprocess.run(["docker","rm","-f",name],timeout=30,
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False).returncode==0
            except (OSError,subprocess.SubprocessError):
                result["container_removed"]=False
        else:
            # No create was attempted, so no new container requires cleanup.
            result["container_removed"]=True
        if not result["container_removed"]:
            result.update(status="UNKNOWN",reason="CLEANUP_UNCONFIRMED",container_removed=False)
        result["elapsed_ms"]=round((time.monotonic()-started)*1000,2)
    return result


def classify(check,call,row):
    require(type(row) is dict and row.get("id")==call["id"],"Observation identity mismatch.")
    kind=row.get("kind")
    if kind in ("unknown","exception"):
        fields(row,("id","kind"))
        return "UNKNOWN" if kind=="unknown" else "FAIL"
    fields(row,("id","kind","values"))
    require(kind=="values" and type(row["values"]) is list,"Invalid value observation.")
    count=1 if call["predicate"]=="equals" else 2
    require(len(row["values"])==count,"Observation cardinality mismatch.")
    for value in row["values"]:
        bounded_value(value)
    left=row["values"][0]
    right=check["expected"] if count==1 else row["values"][1]
    return "PASS" if wf.canonical(left)==wf.canonical(right) else "FAIL"


def read_observations(pairs,transport):
    require(isinstance(transport,dict) and transport.get("status")=="OK"
            and transport.get("container_removed") is True,"Verifier transport incomplete.")
    rows=transport.get("rows")
    require(type(rows) is list and len(rows)==len(pairs),"Missing or extra case observations.")
    return [(check,call,row,classify(check,call,row)) for (check,call),row in zip(pairs,rows)]


def shrink_args(args,g):
    """One deterministic bounded shrink round; no minimality claim."""
    target=max(g["low"],min(0,g["high"]))
    seen={tuple(args)}
    out=[]
    for index,v in enumerate(args):
        midpoint=target+(v-target)//2
        for n in (target,midpoint):
            candidate=list(args)
            candidate[index]=n
            if tuple(candidate) not in seen and abs(n-target)<abs(v-target):
                out.append(candidate)
                seen.add(tuple(candidate))
            if len(out)>=SHRINK_LIMIT:
                return out
    return out


def shrink(files,check,call,runner):
    g=check["generator"]
    original=call["args"]
    candidates=shrink_args(original,g)
    report={"generator":g,"original":original,"minimized":original,"attempted":0,
            "method":"single-round-integer-toward-zero/v1","replay_case":call["id"],
            "container_removed":True}
    if not candidates:
        return report
    pairs=[(check,{**call,"id":call["id"]+":shrink:"+str(i),"args":a}) for i,a in enumerate(candidates)]
    report["attempted"]=len(pairs)
    try:
        report["container_removed"]=False
        transport=runner(files,[c for _,c in pairs])
        report["container_removed"]=isinstance(transport,dict) and transport.get("container_removed") is True
        rows=read_observations(pairs,transport)
        report["observed"]=len(rows)
        # All replacements must themselves be observed failures.
        failures=[c["args"] for _,c,_,status in rows if status=="FAIL"]
        if failures:
            target=max(g["low"],min(0,g["high"]))
            report["minimized"]=min(failures,key=lambda a:(sum(abs(x-target) for x in a),a))
    except (ValueError,TypeError,KeyError,RuntimeError,OSError):
        report["shrink_status"]="UNKNOWN"
    return report


def verify(files,manifest,view,task_ids,*,runner=docker_observe):
    """Return host-computed evidence, not a worker's claimed verdict."""
    pairs=cases(manifest,view,task_ids)
    payload=wf.snapshot_payload(files)
    require(set(files)==set(view["scope"]),"Candidate snapshot scope differs from approved specification.")
    result={"adapter":ADAPTER,"identity":identity(),"spec_sha256":view["sha256"],
            "manifest_sha256":wf.digest(manifest),"snapshot_sha256":wf.digest(payload),
            "task_ids":sorted(set(task_ids)),"case_count":len(pairs),"checks":[],
            "status":"UNKNOWN","container_removed":False}
    try:
        transport=runner(files,[call for _,call in pairs])
        result["container_removed"]=isinstance(transport,dict) and transport.get("container_removed") is True
        if isinstance(transport,dict):
            result["transport"]={k:transport.get(k) for k in ("status","reason","phase","error_type","elapsed_ms")}
        rows=read_observations(pairs,transport)
        first_property_failure=None
        checks={}
        for check,call,row,status in rows:
            group=checks.setdefault(check["id"],{"id":check["id"],"task_id":check["task_id"],
                "requirement_id":check["requirement_id"],"cases":[]})
            case={"id":call["id"],"status":status,"observation_sha256":wf.digest(row)}
            group["cases"].append(case)
            if check["kind"]=="property":
                group["predicate"]=check["predicate"]
                group["generator"]=check["generator"]
            if status=="FAIL" and check["kind"]=="property" and first_property_failure is None:
                first_property_failure=(check,call,group)
        for group in checks.values():
            states={c["status"] for c in group["cases"]}
            group["status"]="UNKNOWN" if "UNKNOWN" in states else "FAIL" if "FAIL" in states else "PASS"
        result["checks"]=list(checks.values())
        states={g["status"] for g in result["checks"]}
        result["status"]="UNKNOWN" if "UNKNOWN" in states else "FAIL" if "FAIL" in states else "PASS"
        if result["status"]=="FAIL" and first_property_failure:
            check,call,group=first_property_failure
            group["counterexample"]=shrink(files,check,call,runner)
            if group["counterexample"]["container_removed"] is not True:
                result.update(status="UNKNOWN",reason="SHRINK_CLEANUP_UNCONFIRMED",container_removed=False)
    except (ValueError,TypeError,KeyError,RuntimeError,OSError,AttributeError):
        result.update(status="UNKNOWN",reason="INCOMPLETE_OR_INVALID_OBSERVATIONS",checks=[])
    return result


def readiness():
    """Credential-free positive/negative control on the real isolated adapter."""
    sha="0"*64
    view={"status":"APPROVED","sha256":sha,"scope":["math_ops.py","text_ops.py"],
          "document":{"tasks":[{"id":"T1","requirements":["R1","R2"]}]}}
    checks=[{"id":"C1","task_id":"T1","requirement_id":"R1","module":"math_ops","function":"add",
             "kind":"example","args":[3,4],"kwargs":{},"expected":7},
            {"id":"C2","task_id":"T1","requirement_id":"R2","module":"text_ops","function":"clean",
             "kind":"example","args":[" a "],"kwargs":{},"expected":"a"},
            {"id":"C3","task_id":"T1","requirement_id":"R1","module":"math_ops","function":"add",
             "kind":"property","predicate":"commutative",
             "generator":{"version":"int-v1","seed":27,"cases":3,"low":-10,"high":10}}]
    manifest={"schema_version":1,"adapter":ADAPTER,"spec_sha256":sha,"checks":checks}
    good={"math_ops.py":"def add(a,b):\n    return a+b\n",
          "text_ops.py":"def clean(s):\n    return s.strip()\n"}
    bad={**good,"text_ops.py":"def clean(s):\n    print('PASS')\n    return s\n"}
    positive=verify(good,manifest,view,["T1"])
    if positive["status"]!="PASS":
        return {"status":"BLOCKED","positive":positive}
    negative=verify(bad,manifest,view,["T1"])
    ok=(negative["status"]=="FAIL" and negative["container_removed"] is True
        and [g["id"] for g in negative["checks"] if g["status"]=="FAIL"]==["C2"])
    return {"status":"PASS" if ok else "BLOCKED","positive":positive,"negative":negative}


PROJECT_IMAGE="sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7"


def repository_verify(parent,base,candidate_sha256,manifest):
    """Independent pinned-command adapter over a validated immutable candidate.

    Expected observations remain on the host. Candidate bytes execute only in
    a new clean project-image worker, never the agent worker or host.
    """
    import base64
    import sofie_candidate as candidate
    import sofie_git_snapshot as snap
    commands=validate_repository_evaluator(manifest)
    doc,files,_=candidate.load(parent,base,candidate_sha256)
    payload=wf.canonical({"files":[{"path":e.path,"mode":e.mode,
        "data":base64.b64encode(files[e.path]).decode()} for e in base.entries],
        "commands":[{k:c[k] for k in ("id","argv","timeout")} for c in commands]}).encode()
    require(len(payload)<=96*1024**2,"Repository verifier input bound.")
    result={"adapter":"repository-evaluator/v1","status":"UNKNOWN","container_removed":False,
        "candidate_sha256":candidate_sha256,"base_manifest_sha256":base.digest(),
        "manifest_sha256":wf.digest(manifest),"image_id":PROJECT_IMAGE,
        "evaluator_sha256":wf.digest({"host":snap.sha(Path(__file__).read_bytes()),
                                      "worker":snap.sha(WORKER.read_bytes())}),"checks":[]}
    name="sofie-repository-oracle-"+uuid.uuid4().hex
    try:
        raw=worker_transport(name,payload,PROJECT_IMAGE,"/usr/local/bin/python3","128m")
        observed=strict_json(raw)
        fields(observed,("kind","rows"))
        require(observed["kind"]=="sofie_repository_observations_v1"
                and type(observed["rows"]) is list and len(observed["rows"])==len(commands),
                "Incomplete repository observations.")
        for c,row in zip(commands,observed["rows"]):
            fields(row,("id","kind","returncode","stdout_sha256"))
            require(row["id"]==c["id"] and row["kind"]=="command", "Invalid repository observation.")
            result["checks"].append({"id":c["id"],"status":"PASS" if
                row["returncode"]==c["returncode"] and row["stdout_sha256"]==c["stdout_sha256"] else "FAIL",
                "observation_sha256":wf.digest(row)})
        result["status"]="PASS" if all(c["status"]=="PASS" for c in result["checks"]) else "FAIL"
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        result.update(status="UNKNOWN",reason="ISOLATION_OR_OBSERVATION_ERROR")
    finally:
        try:
            result["container_removed"]=subprocess.run(["docker","rm","-f",name],timeout=30,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
        except (OSError,subprocess.SubprocessError):
            pass
        if not result["container_removed"]: result.update(status="UNKNOWN",reason="CLEANUP_UNCONFIRMED")
    return result


def validate_repository_evaluator(manifest):
    fields(manifest,("schema","image_id","commands"))
    require(manifest["schema"]=="repository-evaluator/v1" and manifest["image_id"]==PROJECT_IMAGE,
            "Unqualified repository evaluator environment.")
    commands=manifest["commands"]
    require(type(commands) is list and 1<=len(commands)<=16,"Repository command bound.")
    ids=set()
    for c in commands:
        fields(c,("id","argv","timeout","returncode","stdout_sha256"))
        require(type(c["id"]) is str and ID.fullmatch(c["id"]) and c["id"] not in ids,
                "Invalid repository check identity.")
        ids.add(c["id"])
        require(type(c["argv"]) is list and 1<=len(c["argv"])<=32
                and c["argv"][0] in ("/usr/local/bin/python3","/usr/bin/python3")
                and all(type(a) is str and "\0" not in a and len(a.encode())<=16384 for a in c["argv"])
                and type(c["timeout"]) is int and 1<=c["timeout"]<=10
                and type(c["returncode"]) is int and c["returncode"]==0
                and type(c["stdout_sha256"]) is str and re.compile(r"[a-f0-9]{64}\Z").fullmatch(c["stdout_sha256"]),
                "Invalid pinned repository command.")
    require(sum(c["timeout"] for c in commands)<=20,"Repository evaluator deadline bound.")
    return commands
