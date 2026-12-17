#!/usr/bin/env python3
"""Finish credential-free M02.1 controls using the already built image."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import tempfile
import time
import uuid

from sofie_runtime_qualify import PIN, ROOT, docker, inspect, qualify, worker_flags

class ControlStop(RuntimeError):
    def __init__(self, reason, output=""):
        super().__init__(reason)
        self.output = output

def bounded(argv, *, seconds, limit=65536, stop_event=None, binary=False):
    """Bound actual attach output and elapsed time, not only saved log size."""
    deadline = time.monotonic() + seconds
    data = bytearray()
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if stop_event is not None and stop_event.is_set():
                        raise ControlStop("POLICY_STOP", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                    if remaining <= 0:
                        raise ControlStop("DEADLINE", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                    if not sel.select(min(remaining, 0.2) if stop_event is not None else remaining):
                        continue
                    chunk = os.read(proc.stdout.fileno(), min(8192, limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ControlStop("OUTPUT_LIMIT", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                if stop_event is not None and stop_event.is_set():
                    raise ControlStop("POLICY_STOP", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ControlStop("DEADLINE", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                try:
                    rc = proc.wait(timeout=remaining)
                except subprocess.TimeoutExpired as exc:
                    raise ControlStop("DEADLINE", "" if binary else data.decode("utf-8", errors="replace")[-4000:]) from exc
                if stop_event is not None and stop_event.is_set():
                    raise ControlStop("POLICY_STOP", "" if binary else data.decode("utf-8", errors="replace")[-4000:])
                return rc, bytes(data) if binary else data.decode("utf-8", errors="replace")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

VOLUME_OPTIONS={"type":"tmpfs","device":"tmpfs","o":"size=128m,uid=10001,gid=10001,mode=0700,nosuid,nodev"}

def verify_workspace_volume(volume):
    if not re.fullmatch(r"sofie-m02-work-[a-f0-9]{32}",volume):
        raise RuntimeError("unexpected workspace volume name")
    info=inspect("volume",volume)
    if (info["Name"]!=volume or info["Driver"]!="local" or
            info.get("Options")!=VOLUME_OPTIONS or
            (info.get("Labels") or {}).get("sofie.attempt")!=volume.rsplit("-",1)[1]):
        raise RuntimeError("unqualified workspace volume")
    return info

def volume_worker_flags(name, volume=None):
    flags=worker_flags(name)
    if volume is not None:
        verify_workspace_volume(volume)
        index=flags.index("--tmpfs")
        if not flags[index+1].startswith("/workspace:"):
            raise RuntimeError("workspace mount policy mismatch")
        del flags[index:index+2]
        flags += ["--mount","type=volume,src="+volume+",dst=/workspace,volume-nocopy"]
    return flags

def worker(image, command, *, seconds=45, expected_stop=None, relay_dir=None, stop_event=None,
           workspace_volume=None, stopped_collector=None):
    name = "sofie-m02-" + uuid.uuid4().hex
    try:
        flags=volume_worker_flags(name,workspace_volume)
        if relay_dir is not None:
            relay_dir=Path(relay_dir).resolve(strict=True)
            if not (relay_dir/"api.sock").is_socket() or set(p.name for p in relay_dir.iterdir())!={"api.sock"}:
                raise RuntimeError("relay mount inventory mismatch")
            flags += ["--mount", "type=bind,src="+str(relay_dir)+",dst=/relay,readonly"]
        docker("create", *flags, image, "-i",
               "PATH=/usr/local/bin:/usr/bin:/bin", "HOME=/tmp/home", *command)
        info = inspect("container", name)
        h = info["HostConfig"]
        mounts=info["Mounts"]
        if workspace_volume is not None:
            matches=[m for m in mounts if m["Destination"]=="/workspace"]
            if len(matches)!=1 or matches[0]["Type"]!="volume" or matches[0].get("Name")!=workspace_volume or not matches[0]["RW"]:
                raise RuntimeError("workspace volume mismatch")
            mounts=[m for m in mounts if m["Destination"]!="/workspace"]
        mount_ok=(not mounts if relay_dir is None else len(mounts)==1 and mounts[0]["Type"]=="bind" and mounts[0]["Source"]==str(relay_dir) and mounts[0]["Destination"]=="/relay" and mounts[0]["RW"] is False)
        if (info["Image"] != image or not h["ReadonlyRootfs"] or
                h["NetworkMode"] != "none" or h["Privileged"] or
                h.get("Binds") or not mount_ok or
                h["Memory"] != 1024**3 or h["MemorySwap"] != 1024**3 or
                h["NanoCpus"] != 10**9 or h["PidsLimit"] != 64 or
                h["CapDrop"] != ["ALL"] or
                set(h["Tmpfs"]) != ({"/tmp", "/probe"} if workspace_volume is not None else {"/workspace", "/tmp", "/probe"}) or
                info["Config"]["User"] != "10001:10001"):
            raise RuntimeError("worker configuration mismatch")
        try:
            rc, output = bounded(["docker", "start", "-a", name], seconds=seconds,stop_event=stop_event)
        except ControlStop as exc:
            if str(exc) != expected_stop:
                raise
            return {"status": "PASS", "observed_stop": str(exc)}
        if expected_stop:
            raise RuntimeError("expected stop not observed: " + expected_stop)
        state = inspect("container", name)["State"]
        if rc or state["Running"] or state["ExitCode"]:
            raise RuntimeError("worker failed: " + output[-3000:])
        rows = [line for line in output.splitlines() if line.startswith("SOFIE_CONTROL ")]
        if len(rows) != 1:
            raise RuntimeError("missing or duplicate result frame: " + output[-3000:])
        result = json.loads(rows[0][len("SOFIE_CONTROL "):])
        if result.get("status") != "PASS":
            raise RuntimeError("control failed")
        if stopped_collector is not None:
            stopped_collector(inspect("container", name))
        return result
    finally:
        if docker("ps", "-aq", "--filter", "name=^/" + name + "$"):
            docker("rm", "-f", name)
        if docker("ps", "-aq", "--filter", "name=^/" + name + "$"):
            raise RuntimeError("worker cleanup failed")

PID_CPU = r"""
import errno,json,os,pathlib,subprocess,sys,time
cg=pathlib.Path("/sys/fs/cgroup")
def stat():
    return {k:int(v) for k,v in (line.split() for line in (cg/"cpu.stat").read_text().splitlines())}
children=[]
try:
    for _ in range(80):
        try: children.append(subprocess.Popen([sys.executable,"-c","import time;time.sleep(20)"]))
        except OSError as exc:
            if exc.errno != errno.EAGAIN: raise
            break
    else: raise RuntimeError("PID cap not enforced")
    count=int((cg/"pids.current").read_text())
    if count != 64: raise RuntimeError("unexpected PID count")
finally:
    for p in children: p.kill()
    for p in children: p.wait()
before=stat()
children=[]
try:
    for _ in range(2):
        children.append(subprocess.Popen([sys.executable,"-c","while True: pass"]))
    time.sleep(2.5)
finally:
    for p in children: p.kill()
    for p in children: p.wait()
after=stat()
if after["nr_throttled"] <= before["nr_throttled"]: raise RuntimeError("CPU throttling absent")
print("SOFIE_CONTROL "+json.dumps({"status":"PASS","pid_limit_observed":count,"cpu_throttled_periods":after["nr_throttled"]-before["nr_throttled"]}))
"""
MEMORY = r"""
import json,pathlib,subprocess,sys
p=pathlib.Path("/sys/fs/cgroup/memory.events")
def events(): return {k:int(v) for k,v in (line.split() for line in p.read_text().splitlines())}
before=events()
child=subprocess.run([sys.executable,"-c","x=[]\nwhile True: x.append(bytearray(16*1024*1024))"],timeout=25)
after=events()
if child.returncode != -9 or after["oom_kill"] <= before["oom_kill"]:
    raise RuntimeError("memory limit not proven")
print("SOFIE_CONTROL "+json.dumps({"status":"PASS","oom_kill_delta":after["oom_kill"]-before["oom_kill"],"child_returncode":child.returncode}))
"""
INVENTORY = r"""
import hashlib,json,os,pathlib,shutil,socket,sys
canary=sys.argv[1]
if pathlib.Path(canary).exists(): raise RuntimeError("host canary visible")
s=socket.socket(); s.settimeout(1)
try:
    s.connect(("192.0.2.1",443))
except OSError:
    pass
else:
    raise RuntimeError("unexpected external route")
finally:
    s.close()
tools={k:shutil.which(k) for k in ("python3","bun","git","bash","rg")}
result={"status":"PASS","tools":tools,"host_canary_visible":False}
if tools["bun"]:
    for key,path in (("lock_sha256","/opt/opencode/bun.lock"),("adapter_sha256","/opt/opencode/packages/sdk/test/sofie-product.ts")):
        result[key]=hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
print("SOFIE_CONTROL "+json.dumps(result))
"""
SDK = r"""
import { OpenCode } from "/opt/opencode/packages/sdk/src/index.ts"
import { mkdir, mkdtemp, writeFile, rm } from "node:fs/promises"
import { join } from "node:path"
const root = await mkdtemp("/tmp/sofie-sdk-")
let sdk: OpenCode.Interface | undefined
let blocked = 0
try {
  const config = join(root,"config")
  await mkdir(config)
  const file = join(config,"opencode.json")
  await writeFile(file, JSON.stringify({
    model:"sofie-live/sofie-code-0",
    providers:{"sofie-live":{
      package:"@opencode/ai/providers/openai-compatible",
      settings:{baseURL:"http://127.0.0.1:8765/v1",apiKey:"not-a-credential"},
      models:{"sofie-code-0":{capabilities:{tools:true},limit:{output:4096}}}
    }},
    experimental:{full_codemode:false,codemode_agents:false,machine_relays:false}
  }))
  sdk = await OpenCode.create({
    config:{directory:config,project:false,claude:false,file},
    instructions:{claude:false},models:{fetch:false},
    fs:{filewatcher:false,fff:false},
    database:{path:join(root,"session.sqlite")},events:{persist:true},
    fetch:async()=>{blocked++;return new Response("offline",{status:403})}
  })
  let ready=false
  const end=Date.now()+30000
  while(Date.now()<end){
    const result=await sdk.model.list({location:{directory:"/workspace"}})
    if(result.data.some(m=>m.providerID==="sofie-live"&&m.id==="sofie-code-0")){ready=true;break}
    await new Promise(r=>setTimeout(r,100))
  }
  if(!ready)throw Error("SDK model catalog not ready")
  await sdk.sessions.create({location:{directory:"/workspace"},model:{providerID:"sofie-live",id:"sofie-code-0"},title:"Offline readiness",agent:"build",permissions:[{action:"*",resource:"*",effect:"deny"}]})
} finally {
  try {await sdk?.close()} finally {await rm(root,{recursive:true,force:true})}
}
console.log("SOFIE_CONTROL "+JSON.stringify({status:"PASS",sdk_session_created:true,blocked_fetches:blocked,model_requests:0}))
"""

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--preflight",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt={"status":"UNKNOWN","inference":False,"checks":{}}
    try:
        raw=a.preflight.read_bytes()
        base=json.loads(raw)
        if base["status"]!="PREFLIGHT_PASS" or base["upstream"]!=PIN or base["inference"] is not False:
            raise RuntimeError("accepted preflight required")
        receipt["preflight_sha256"]=hashlib.sha256(raw).hexdigest()
        receipt["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        checks=receipt["checks"]
        for label,key in (("runtime","runtime_image_id"),("project","project_image_id")):
            image=base[key]
            if not re.fullmatch(r"sha256:[0-9a-f]{64}",image) or inspect("image",image)["Id"]!=image:
                raise RuntimeError("local pinned image required")
            receipt[key]=image
            checks[label+"_isolation"]=qualify(image,runtime=label=="runtime")
            with tempfile.TemporaryDirectory(prefix="sofie-host-canary-") as d:
                canary=Path(d)/"private"; canary.write_text("host-only")
                result=worker(image,["python3","-c",INVENTORY,str(canary)])
            if label=="runtime":
                for field in ("lock_sha256","adapter_sha256"):
                    if result.get(field)!=base[field]:
                        raise RuntimeError(field+" mismatch")
            checks[label+"_inventory"]=result
            checks[label+"_pid_cpu"]=worker(image,["python3","-c",PID_CPU])
            checks[label+"_memory"]=worker(image,["python3","-c",MEMORY],seconds=40)
            checks[label+"_deadline"]=worker(image,["python3","-c","import time;time.sleep(60)"],seconds=3,expected_stop="DEADLINE")
            checks[label+"_output"]=worker(image,["python3","-c","import sys;sys.stdout.write('x'*131072);sys.stdout.flush()"],expected_stop="OUTPUT_LIMIT")
        checks["sdk_startup"]=worker(receipt["runtime_image_id"],["bun","-e",SDK],seconds=90)
        receipt["status"]="RUNTIME_CONTROLS_PASS"
        receipt["shell_enabled"]=False
    except Exception as exc:
        receipt["error_type"]=type(exc).__name__
        receipt["error"]=str(exc)[:3000]
        raise
    finally:
        (a.evidence/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        print(json.dumps(receipt,indent=2))

if __name__=="__main__":
    main()
