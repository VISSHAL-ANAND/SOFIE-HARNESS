"""Fixed candidate observation worker. Run only in the approved disposable image.

Expected values, manifest, model credentials, and the host oracle never enter
this process. This is functional isolation, not adversarial attestation.
"""
import base64
import hashlib
import signal
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MAX_INPUT=96*1024**2
MAX_RESULT=65536
MAX_CALLS=128
CHILD=r"""
import contextlib, importlib, json, math, os, pathlib, resource, sys
resource.setrlimit(resource.RLIMIT_FSIZE, (65536,65536))
def valid(x,depth=0):
    if depth>8: return False
    if x is None or type(x) is bool: return True
    if type(x) is int: return -(2**63)<=x<2**63
    if type(x) is float: return math.isfinite(x)
    if type(x) is str: return len(x.encode())<=8192
    if type(x) is list: return len(x)<=128 and all(valid(v,depth+1) for v in x)
    if type(x) is dict:
        return len(x)<=128 and all(type(k) is str and len(k.encode())<=256 and valid(v,depth+1) for k,v in x.items())
    return False
data=json.loads(sys.stdin.buffer.read(65537))
root=pathlib.Path(data['root'])
emit=sys.stdout.write
try:
    with open(os.devnull,'w') as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
        sys.path.insert(0,str(root))
        module=importlib.import_module(data['module'])
        if pathlib.Path(module.__file__).resolve()!=(root/data['path']).resolve():
            raise ImportError('source identity mismatch')
        fn=getattr(module,data['function'])
        value=fn(*data['args'],**data['kwargs'])
    if not valid(value):
        row={'kind':'unknown'}
    else:
        row={'kind':'value','value':value}
except Exception:
    # Do not expose arbitrary candidate exception text or traceback.
    row={'kind':'exception'}
emit(json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':')))
"""


def strict_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("Duplicate key")
            result[key]=value
        return result
    def invalid(_):
        raise ValueError("Nonfinite JSON")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)


def validate_environment():
    status=dict(line.split(":",1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    if (os.geteuid()==0 or int(status["CapEff"].strip(),16)!=0 or status["NoNewPrivs"].strip()!="1"
            or set(os.listdir("/sys/class/net"))!={"lo"} or Path("/var/run/docker.sock").exists()
            or Path("/run/docker.sock").exists()
            or any(k in os.environ for k in ("SOFIE_API_KEY","OPENAI_API_KEY","GITHUB_TOKEN","HF_TOKEN"))):
        raise RuntimeError("Verifier isolation check failed.")


def invoke(files,call,args):
    # New process and source copy for each function invocation.
    with tempfile.TemporaryDirectory(prefix="sofie-case-",dir="/tmp") as tmp:
        root=Path(tmp)/"project"
        root.mkdir()
        for name,source in files.items():
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(source.encode())
        payload=json.dumps({"root":str(root),"module":call["module"],"path":call["path"],
                            "function":call["function"],"args":args,"kwargs":call["kwargs"]},
                           ensure_ascii=False,allow_nan=False).encode()
        if len(payload)>MAX_RESULT:
            return {"kind":"unknown"}
        env={"PATH":"/opt/sofie-test-env/bin:/usr/bin:/bin","HOME":tmp,
             "LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
        try:
            with tempfile.TemporaryFile(dir=tmp) as output:
                proc=subprocess.run([sys.executable,"-I","-B","-c",CHILD],
                                    input=payload,stdout=output,stderr=subprocess.DEVNULL,
                                    cwd=root,env=env,timeout=2,check=False)
                output.seek(0)
                raw=output.read(MAX_RESULT+1)
            if proc.returncode!=0 or len(raw)>MAX_RESULT:
                return {"kind":"unknown"}
            row=strict_json(raw)
            if not isinstance(row,dict):
                return {"kind":"unknown"}
            if set(row)=={"kind","value"} and row["kind"]=="value":
                return row
            if row=={"kind":"exception"}:
                return row
        except (OSError,ValueError,UnicodeError,subprocess.SubprocessError):
            pass
        return {"kind":"unknown"}


def observe(files,call):
    first=invoke(files,call,call["args"])
    if first["kind"]!="value":
        return {"id":call["id"],"kind":first["kind"]}
    values=[first["value"]]
    if call["predicate"]!="equals":
        args=(list(reversed(call["args"])) if call["predicate"]=="commutative"
              else [first["value"]])
        second=invoke(files,call,args)
        if second["kind"]!="value":
            return {"id":call["id"],"kind":second["kind"]}
        values.append(second["value"])
    return {"id":call["id"],"kind":"values","values":values}


def repository_observe(data):
    """Pinned operator commands; only observations leave this disposable worker."""
    rows=[]
    with tempfile.TemporaryDirectory(prefix="sofie-repository-",dir="/tmp") as tmp:
        root=Path(tmp)/"project"
        root.mkdir()
        for entry in data["files"]:
            path=root/entry["path"]
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(base64.b64decode(entry["data"],validate=True))
            path.chmod(int(entry["mode"],8)&0o777)
        for check in data["commands"]:
            row={"id":check["id"],"kind":"unknown"}
            proc=None
            try:
                with tempfile.TemporaryFile(dir=tmp) as output:
                    proc=subprocess.Popen(check["argv"],cwd=root,stdin=subprocess.DEVNULL,
                        stdout=output,stderr=subprocess.DEVNULL,start_new_session=True,
                        env={"PATH":"/usr/local/bin:/usr/bin:/bin","HOME":tmp,
                             "PYTHONDONTWRITEBYTECODE":"1","LANG":"C.UTF-8"})
                    code=proc.wait(timeout=check["timeout"])
                    background=False
                    try:
                        os.killpg(proc.pid,0)
                        background=True
                    except ProcessLookupError:
                        pass
                    output.seek(0)
                    raw=output.read(MAX_RESULT+1)
                    if not background and len(raw)<=MAX_RESULT:
                        row={"id":check["id"],"kind":"command","returncode":code,
                             "stdout_sha256":hashlib.sha256(raw).hexdigest()}
            except (OSError,subprocess.SubprocessError):
                pass
            finally:
                if proc is not None:
                    try: os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    proc.wait(timeout=2)
            rows.append(row)
            if row["kind"]=="unknown": break
    return {"kind":"sofie_repository_observations_v1","rows":rows}


def main():
    validate_environment()
    raw=sys.stdin.buffer.read(MAX_INPUT+1)
    if len(raw)>MAX_INPUT:
        return 2
    data=strict_json(raw)
    if set(data)=={"files","commands"}:
        result=repository_observe(data)
        sys.stdout.write(json.dumps(result)+"\n")
        return 0
    if set(data)!={"files","calls"} or not 1<=len(data["calls"])<=MAX_CALLS:
        return 2
    rows=[]
    for call in data["calls"]:
        row=observe(data["files"],call)
        rows.append(row)
        # Do not run additional untrusted code after an uncertain result.
        if row["kind"]=="unknown":
            break
    encoded=json.dumps({"kind":"sofie_function_observations_v1","rows":rows},
                       ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    if len(encoded)>1048576:
        return 2
    sys.stdout.buffer.write(encoded+b"\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
