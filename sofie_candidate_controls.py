#!/usr/bin/env python3
"""M02.3 local gate: real native edits to a committed fixture, then trusted collection.

The volume is Docker-managed tmpfs held open by a separate trusted keeper.
No host source bind mount, no model calls, no candidate execution by collector.
"""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_git_snapshot as snap
from sofie_repository_controls import IMAGE, control
from sofie_runtime_qualify import ROOT, docker, inspect
from sofie_runtime_stress import (VOLUME_OPTIONS, volume_worker_flags, verify_workspace_volume,
                                  bounded, worker, ControlStop)

PROJECT="sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7"
WRITE=["target.py"]

STORAGE=r"""
import errno,os,pathlib
root=pathlib.Path("/workspace")
v=os.statvfs(root)
assert 64*1024**2<=v.f_blocks*v.f_frsize<=128*1024**2
assert not list(root.iterdir())
p=root/".storage-control"
try:
    with p.open("wb") as f:
        for _ in range(129): f.write(b"x"*(1024*1024))
except OSError as e:
    assert e.errno==errno.ENOSPC
else:
    raise RuntimeError("workspace quota not enforced")
finally:
    p.unlink(missing_ok=True)
print("WORKSPACE_CAP_PASS")
"""

COLLECT=r"""
import os,pathlib,stat,sys,tarfile
root=pathlib.Path("/workspace")
rootdev=root.stat().st_dev
count=0
total=0
with tarfile.open(fileobj=sys.stdout.buffer,mode="w|",format=tarfile.PAX_FORMAT) as out:
    for directory,dirs,files in os.walk(root,topdown=True,followlinks=False,
                                       onerror=lambda exc: (_ for _ in ()).throw(exc)):
        dirs.sort();files.sort()
        for name in dirs+files:
            path=pathlib.Path(directory)/name
            info=path.lstat()
            count+=1
            if count>20000 or info.st_dev!=rootdev: raise RuntimeError("workspace inventory")
            m=tarfile.TarInfo(str(path.relative_to(root)))
            m.mode=stat.S_IMODE(info.st_mode)
            if stat.S_ISDIR(info.st_mode):
                m.type=tarfile.DIRTYPE
                out.addfile(m)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink==1:
                total+=info.st_size
                if info.st_size>2*1024**2 or total>64*1024**2: raise RuntimeError("workspace byte bound")
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
                with os.fdopen(fd,"rb") as source:
                    opened=os.fstat(source.fileno())
                    if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mode,opened.st_nlink)!=(info.st_dev,info.st_ino,info.st_size,info.st_mode,info.st_nlink):
                        raise RuntimeError("workspace entry changed")
                    m.size=info.st_size
                    out.addfile(m,source)
            else:
                raise RuntimeError("link or special entry rejected")
"""

def check(ok,label):
    if not ok:
        raise RuntimeError(label)

def trusted_seed(base):
    snap.validate_snapshot(base)
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode="w",format=tarfile.PAX_FORMAT) as t:
        for path in sorted(candidate.directories(base)):
            m=tarfile.TarInfo(path);m.type=tarfile.DIRTYPE;m.mode=0o755
            t.addfile(m)
        for e in base.entries:
            m=tarfile.TarInfo(e.path);m.mode=int(e.mode,8)%4096;m.size=len(e.data)
            t.addfile(m,io.BytesIO(e.data))
    raw=out.getvalue()
    check(len(raw)<=candidate.MAX_ARCHIVE,"seed archive bound")
    return raw

def attached(volume):
    return set(docker("ps","-aq","--no-trunc","--filter","volume="+volume).splitlines())

@contextmanager
def workspace(base,attempt):
    volume="sofie-m02-work-"+attempt
    keeper="sofie-m02-keeper-"+attempt
    created=False
    try:
        opts=[]
        for key,value in VOLUME_OPTIONS.items():
            opts+=["--opt",key+"="+value]
        docker("volume","create","--driver","local","--label","sofie.attempt="+attempt,*opts,volume)
        created=True
        verify_workspace_volume(volume)
        flags=volume_worker_flags(keeper,volume)
        docker("create",*flags,PROJECT,"-i","PATH=/usr/local/bin:/usr/bin:/bin","HOME=/tmp/home",
               "python3","-c","import time;time.sleep(300)")
        info=inspect("container",keeper)
        h=info["HostConfig"]
        mounts=info["Mounts"]
        check(info["Image"]==PROJECT and h["ReadonlyRootfs"] and h["NetworkMode"]=="none"
              and not h["Privileged"] and not h.get("Binds") and h["CapDrop"]==["ALL"]
              and h["Memory"]==1024**3 and h["MemorySwap"]==1024**3 and h["PidsLimit"]==64
              and h["NanoCpus"]==10**9 and info["Config"]["User"]=="10001:10001"
              and len(mounts)==1 and mounts[0]["Type"]=="volume"
              and mounts[0].get("Name")==volume and mounts[0]["Destination"]=="/workspace"
              and mounts[0]["RW"] is True,"keeper boundary mismatch")
        docker("start",keeper)
        check(docker("exec",keeper,"python3","-c",STORAGE,timeout=45)=="WORKSPACE_CAP_PASS",
              "workspace storage cap")
        subprocess.run(["docker","exec","-i",keeper,"tar","-xf","-","-C","/workspace","--no-same-owner"],
                       input=trusted_seed(base),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
        check(attached(volume)=={info["Id"]},"unexpected workspace attachment")
        yield volume,keeper,info["Id"]
    finally:
        if created:
            if docker("ps","-aq","--filter","name=^/"+keeper+"$"):
                docker("rm","-f",keeper)
            check(not attached(volume),"workspace container remains attached")
            docker("volume","rm",volume)
            check(volume not in docker("volume","ls","-q","--filter","name="+volume).splitlines(),
                  "workspace volume cleanup failed")

def stopped_collect(base,writable,volume,keeper,keeper_id,info,image):
    worker_id=info["Id"]
    check(worker_id!=keeper_id and info["Image"]==image,"worker attempt identity")
    state=inspect("container",worker_id)
    mounts=state["Mounts"]
    check(state["Id"]==worker_id and state["Image"]==image and not state["State"]["Running"]
          and state["State"]["Status"]=="exited" and state["State"]["ExitCode"]==0
          and len([m for m in mounts if m["Type"]=="volume" and m.get("Name")==volume
                   and m["Destination"]=="/workspace"])==1,
          "collector requires matching stopped successful worker")
    k=inspect("container",keeper)
    check(k["Id"]==keeper_id and k["Image"]==PROJECT and k["State"]["Running"]
          and attached(volume)=={keeper_id,worker_id},"collector workspace identity mismatch")
    verify_workspace_volume(volume)
    rc,raw=bounded(["docker","exec",keeper,"python3","-c",COLLECT],
                   seconds=45,limit=candidate.MAX_ARCHIVE,binary=True)
    check(rc==0,"trusted collector rejected workspace")
    files=candidate.archive_files(raw,base,writable)
    check(not inspect("container",worker_id)["State"]["Running"]
          and attached(volume)=={keeper_id,worker_id},"worker restarted during collection")
    return files,worker_id

def create_fixture(root):
    root.mkdir()
    env=snap.git_environment()
    def git(*args):
        subprocess.run(["git","-C",str(root),*args],env=env,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    git("init","-q","--template=")
    (root/"target.py").write_text("VALUE = 'SOFIE_ORIGINAL'\n")
    (root/"readonly.py").write_text("PROTECTED = 1\n")
    git("add",".")
    git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","base")
    return snap.capture(root,snap.resolve_head(root))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--relay-receipt",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt={"status":"UNKNOWN","inference":False,"host_apply":False,"checks":{}}
    try:
        raw=a.relay_receipt.read_bytes()
        prior=json.loads(raw)
        check(prior.get("status")=="REPOSITORY_RELAY_CONTROLS_PASS" and prior.get("image_id")==IMAGE
              and prior.get("inference") is False,"matching M02.2 receipt required")
        check(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,
              "pinned local images missing")
        receipt["relay_receipt_sha256"]=hashlib.sha256(raw).hexdigest()
        receipt["harness_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        parent=a.evidence/"artifacts";parent.mkdir(mode=0o700)
        with tempfile.TemporaryDirectory(prefix="sofie-committed-control-") as tmp:
            root=Path(tmp)/"repo"
            base=create_fixture(root)
            before={e.path:e.data for e in base.entries}
            artifacts.publish(base,parent,base.digest())
            attempt=uuid.uuid4().hex
            data={}
            print("M02.3: bounded workspace and native repository execution",flush=True)
            with workspace(base,attempt) as (volume,keeper,kid):
                def collect(info):
                    files,wid=stopped_collect(base,WRITE,volume,keeper,kid,info,IMAGE)
                    data.update(files=files,worker_id=wid)
                result=control(IMAGE,"positive",(ROOT/"runtime/repository_agent.ts").read_text(),
                               workspace_volume=volume,stopped_collector=collect)
            check(result["status"]=="PASS" and data.get("files",{}).get("target.py")==b"VALUE = 'SOFIE_FINAL'\n",
                  "native candidate mismatch")
            candidate_result=candidate.publish(parent,base,data["files"],WRITE,attempt,data["worker_id"],IMAGE)
            check(candidate_result["changed_files"]==WRITE and candidate_result["status"]=="REVIEW_READY",
                  "candidate approval mismatch")
            manifest,after,review=candidate.load(parent,base,candidate_result["candidate_sha256"])
            check(after==data["files"] and manifest["attempt_id"]==attempt,"candidate readback")
            receipt["checks"]["positive"]={"status":"PASS","workspace_removed":True,"worker_removed":True,
                                          "candidate":candidate_result,"base_commit":base.commit}
            print("M02.3: independent negative collection control",flush=True)
            rejected=False
            bad_attempt=uuid.uuid4().hex
            with workspace(base,bad_attempt) as (volume,keeper,kid):
                def deny(info):
                    stopped_collect(base,WRITE,volume,keeper,kid,info,PROJECT)
                try:
                    worker(PROJECT,["python3","-c",
                        'import pathlib;pathlib.Path("readonly.py").write_text("BAD = True\\n");print(\'SOFIE_CONTROL {"status":"PASS"}\')'],
                        workspace_volume=volume,stopped_collector=deny)
                except snap.SnapshotError as exc:
                    if str(exc)!="Unauthorized mutation.":
                        raise
                    rejected=True
            check(rejected,"unauthorized candidate was not rejected")
            receipt["checks"]["negative"]={"status":"PASS","unauthorized_mutation_rejected":True,"workspace_removed":True}
            check(snap.capture(root,base.commit)==base and all((root/p).read_bytes()==v for p,v in before.items()),
                  "host fixture modified")
            receipt["checks"]["host_unchanged"]={"status":"PASS"}
        receipt["status"]="CANDIDATE_COLLECTION_PASS"
    except Exception as exc:
        receipt["error_type"]=type(exc).__name__
        receipt["error"]=str(exc)[:3000]
        if isinstance(exc,ControlStop):
            receipt["worker_diagnostics"]=exc.output
        raise
    finally:
        (a.evidence/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        print(json.dumps(receipt,indent=2))

if __name__=="__main__":
    main()
