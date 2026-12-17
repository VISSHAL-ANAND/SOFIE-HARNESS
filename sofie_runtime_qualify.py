#!/usr/bin/env python3
"""M02.1 credential-free runtime qualification. No agent or model execution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

PIN = "d98c6c183c72d0f9aa66108721b2a27c04936df2"
ROOT = Path(__file__).resolve().parent
DOCKERFILE = """ARG BUN_IMAGE
ARG PROJECT_IMAGE
FROM ${BUN_IMAGE} AS bun
FROM ${PROJECT_IMAGE}
COPY --from=bun /usr/local/bin/bun /usr/local/bin/bun
WORKDIR /opt/opencode
COPY upstream/ ./
RUN test "$(bun --version)" = 1.4.4 && bun install --frozen-lockfile
COPY product_agent.ts packages/sdk/test/sofie-product.ts
RUN chmod -R a+rX,go-w /opt/opencode && mkdir /workspace
ENV HOME=/tmp/home
USER 10001:10001
WORKDIR /workspace
"""
PROBE = r"""
import errno, json, os, pathlib, socket, subprocess, sys
def require(condition, label):
    if not condition: raise RuntimeError(label)
require(os.getuid() == 10001 and os.getgid() == 10001, "nonroot")
status = dict(line.split(":",1) for line in pathlib.Path("/proc/self/status").read_text().splitlines() if ":" in line)
require(int(status["CapEff"],16)==0 and int(status["CapBnd"],16)==0 and status["NoNewPrivs"].strip()=="1", "privileges")
require(set(os.listdir("/sys/class/net")) == {"lo"}, "network interfaces")
require(not pathlib.Path("/var/run/docker.sock").exists(), "docker socket")
for key in os.environ:
    require(not any(s in key.upper() for s in ("API_KEY","TOKEN","PASSWORD","SECRET")), "credential env")
try:
    pathlib.Path("/root-write-canary").write_text("bad")
except OSError as e:
    require(e.errno in (errno.EROFS,errno.EACCES), "root write error")
else: raise RuntimeError("root writable")
for p, cap in (("/workspace",128*1024*1024),("/tmp",256*1024*1024),("/probe",1024*1024),("/dev/shm",16*1024*1024)):
    v=os.statvfs(p); require(v.f_blocks*v.f_frsize<=cap, "storage cap "+p)
try:
    with open("/probe/fill","wb") as f:
        for _ in range(32): f.write(b"x"*65536)
except OSError as e:
    require(e.errno==errno.ENOSPC,"disk error")
else: raise RuntimeError("disk unbounded")
finally:
    pathlib.Path("/probe/fill").unlink(missing_ok=True)
cg=pathlib.Path("/sys/fs/cgroup")
require(int((cg/"memory.max").read_text())==1024**3,"memory")
require(int((cg/"pids.max").read_text())==64,"pids")
quota,period=map(int,(cg/"cpu.max").read_text().split())
require(quota==period,"cpu")
require((cg/"memory.swap.max").read_text().strip()=="0","swap")
require(not any(pathlib.Path(p).exists() for p in ("/testbed","/relay","/opt/sofie-base-commit")), "old task or relay")
require(not os.listdir("/workspace"),"workspace not empty")
print(json.dumps({"probe":"PASS","python":sys.version.split()[0],"os":pathlib.Path("/etc/os-release").read_text(),"uid":os.getuid()}))
"""
def run(args, timeout=60, **kwargs):
    return subprocess.check_output(args, text=True, timeout=timeout, **kwargs).strip()

def docker(*args, timeout=60):
    return run(["docker", *args], timeout=timeout)

def inspect(kind, ref):
    return json.loads(docker(kind, "inspect", ref))[0]

def pin_image(tag):
    docker("pull", tag, timeout=1200)
    info = inspect("image", tag)
    refs = info.get("RepoDigests", [])
    if not refs: raise RuntimeError("image lacks registry digest")
    return refs[0], info["Id"]

def worker_flags(name):
    return ["--name",name,"--network","none","--read-only","--user","10001:10001",
           "--cap-drop","ALL","--security-opt","no-new-privileges","--ipc","private",
           "--memory","1g","--memory-swap","1g","--cpus","1","--pids-limit","64",
           "--shm-size","16m","--log-driver","local","--log-opt","max-size=1m",
           "--log-opt","max-file=2","--log-opt","compress=false",
           "--tmpfs","/workspace:rw,nosuid,nodev,size=128m,mode=1777",
           "--tmpfs","/tmp:rw,nosuid,nodev,size=256m,mode=1777",
           "--tmpfs","/probe:rw,nosuid,nodev,noexec,size=1m,mode=1777",
           "--workdir","/workspace","--entrypoint","/usr/bin/env"]

def qualify(image, *, runtime):
    name="sofie-m02-"+uuid.uuid4().hex
    flags=worker_flags(name)
    clean=["-i","PATH=/usr/local/bin:/usr/bin:/bin","HOME=/tmp/home"]
    probe=PROBE
    if runtime:
        probe += '\nrequire(subprocess.check_output(["bun","--version"],text=True).strip()=="1.4.4","bun")\nrequire(pathlib.Path("/opt/opencode/packages/sdk/test/sofie-product.ts").is_file(),"adapter")\nprint("SDK_FILES_PRESENT")\n'
    created=False
    try:
        docker("create",*flags,image,*clean,"python3","-c",probe)
        created=True
        info=inspect("container",name); h=info["HostConfig"]
        if not (h["ReadonlyRootfs"] and h["NetworkMode"]=="none" and not h["Privileged"]
                and h["Memory"]==1024**3 and h["MemorySwap"]==1024**3
                and h["NanoCpus"]==10**9 and h["PidsLimit"]==64
                and h["ShmSize"]==16*1024**2 and h["CapDrop"]==["ALL"]
                and not h.get("Binds") and not info["Mounts"]
                and set(h["Tmpfs"])=={"/workspace","/tmp","/probe"}
                and info["Config"]["User"]=="10001:10001"):
            raise RuntimeError("container configuration mismatch")
        output=docker("start","-a",name,timeout=30)
        if len(output.encode())>65536: raise RuntimeError("probe output limit")
        state=inspect("container",name)["State"]
        if state["Running"] or state["ExitCode"]!=0: raise RuntimeError("probe failed")
        rows=output.splitlines()
        if runtime and rows.pop()!="SDK_FILES_PRESENT": raise RuntimeError("SDK missing")
        result=json.loads(rows.pop())
        if rows or result.get("probe")!="PASS": raise RuntimeError("probe protocol")
    finally:
        if created:
            docker("rm","-f",name)
            if docker("ps","-aq","--filter","name=^/"+name+"$"):
                raise RuntimeError("cleanup failed")
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--evidence",type=Path,required=True)
    args=p.parse_args()
    args.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt={"status":"UNKNOWN","inference":False,"upstream":PIN}
    try:
        receipt["harness_commit"]=run(["git","-C",str(ROOT),"rev-parse","HEAD"])
        receipt["adapter_sha256"]=hashlib.sha256((ROOT/"runtime/product_agent.ts").read_bytes()).hexdigest()
        bun,bun_id=pin_image("oven/bun:1.4.4")
        project,project_id=pin_image("python:3.12-bookworm")
        receipt.update(bun_image=bun,bun_image_id=bun_id,project_image=project,project_image_id=project_id)
        with tempfile.TemporaryDirectory(prefix="sofie-m02-build-") as d:
            context=Path(d)/"context"; context.mkdir()
            checkout=Path(d)/"upstream"
            env={"PATH":os.environ["PATH"],"HOME":d,"GIT_CONFIG_NOSYSTEM":"1","GIT_TERMINAL_PROMPT":"0"}
            run(["git","clone","--depth","1","--branch","v2.5.1","https://github.com/anomalyco/opencode.git",str(checkout)],timeout=300,env=env)
            if run(["git","-C",str(checkout),"rev-parse","HEAD"])!=PIN: raise RuntimeError("upstream pin mismatch")
            upstream=context/"upstream"; upstream.mkdir()
            archive=Path(d)/"source.tar"
            subprocess.run(["git","-C",str(checkout),"archive","--format=tar","-o",str(archive),PIN],check=True,timeout=60)
            subprocess.run(["tar","-xf",str(archive),"-C",str(upstream)],check=True,timeout=60)
            lock=upstream/"bun.lock"
            receipt["lock_sha256"]=hashlib.sha256(lock.read_bytes()).hexdigest()
            (context/"Dockerfile").write_text(DOCKERFILE)
            (context/"product_agent.ts").write_bytes((ROOT/"runtime/product_agent.ts").read_bytes())
            iid=Path(d)/"image-id"
            with (args.evidence/"build.log").open("w") as log:
                subprocess.run(["docker","build","--build-arg","BUN_IMAGE="+bun,"--build-arg","PROJECT_IMAGE="+project,
                    "--iidfile",str(iid),str(context)],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
            image=iid.read_text().strip()
            if not re.fullmatch(r"sha256:[0-9a-f]{64}",image): raise RuntimeError("invalid image identity")
            receipt["runtime_image_id"]=image
            receipt["runtime_probe"]=qualify(image,runtime=True)
            receipt["project_probe"]=qualify(project_id,runtime=False)
        # This initial probe does not qualify native SDK startup or active PID,
        # CPU, memory, deadline and output stress. Never unlock shell on it.
        receipt["status"]="PREFLIGHT_PASS"
    except Exception as e:
        receipt["error_type"]=type(e).__name__
        receipt["error"]=str(e)[:1000]
        raise
    finally:
        (args.evidence/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        print(json.dumps(receipt,indent=2))
if __name__=="__main__":
    main()
