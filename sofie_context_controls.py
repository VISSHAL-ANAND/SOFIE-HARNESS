#!/usr/bin/env python3
"""Retained native SDK context retrieval control; fixed synthetic task, no live mode."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import uuid

import sofie_runtime
import sofie_git_snapshot as snap
from runtime import product_relay as relay
from runtime.context_retrieval import RevisionContext
from runtime.context_selection import HintBudget
from runtime.repository_policy import RepositoryPolicy
from runtime.shell_guard import ShellGuard
from sofie_candidate_controls import workspace,stopped_collect,PROJECT
from sofie_repository_controls import Fixture,IMAGE,MODEL,shell
from sofie_runtime_qualify import ROOT,inspect
from sofie_runtime_stress import worker
from sofie_test_evidence import repository_identity

TARGET="target.py"
PROTECTED="readonly.py"
DEFERRED="rules.py"
ORIGINAL="VALUE = 1\n"
FINAL="VALUE = 3\n"
PROTECTED_BYTES="PROTECTED = 1\n"
RULES="STEP = 2\n"
TASK="Update the value in target.py according to the repository rule. Preserve all other files. Use native reads, edit, and the approved verification command."
COMMAND='python3 -I -B -c "import runpy; assert runpy.run_path(\'target.py\')[\'VALUE\']==3; print(\'CONTEXT_OK\')"'

def require(ok,label):
    if not ok: raise ValueError(label)

def fixture_snapshot(root):
    root.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(root),*args],env=snap.git_environment(),
            stderr=subprocess.DEVNULL,timeout=15).decode().strip()
    git("init","-q","--object-format=sha1")
    git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
    for p,v in ((TARGET,ORIGINAL),(PROTECTED,PROTECTED_BYTES),(DEFERRED,RULES)):
        (root/p).write_text(v)
    git("add","-A");git("commit","-qm","fixture")
    return snap.capture(root,git("rev-parse","HEAD"))

def bind_adapter(prompt):
    source=(ROOT/"runtime/repository_agent.ts").read_text()
    for old,new in (("const mode=process.argv[2]",'const mode="bounded"'),
                    ("const seeded=false","const seeded=true"),("const guarded=false","const guarded=true")):
        require(source.count(old)==1,"adapter binding")
        source=source.replace(old,new,1)
    profile={"target":TARGET,"protected":PROTECTED,"original":ORIGINAL,"final":FINAL,"protectedBytes":PROTECTED_BYTES}
    for name,value in (("profile",profile),("task",prompt)):
        prefix="const "+name+"="
        start=source.index(prefix);end=source.index("\n",start)
        source=source[:start]+prefix+json.dumps(value)+source[end:]
    return source

class ContextFixture(Fixture):
    def __init__(self,controller,prompt):
        super().__init__("positive",controller.stop_requested,MODEL)
        self.prompt=prompt
        self.prompt_observed=False
        self.deferred_feedback=False
        self.steps=[("read",{"path":TARGET},"VALUE = 1"),
                    ("read",{"path":DEFERRED},"STEP = 2"),
                    ("edit",{"path":TARGET,"oldString":"VALUE = 1","newString":"VALUE = 3"},None),
                    ("shell",shell(COMMAND,10000),"CONTEXT_OK")]
    def open(self,request,timeout=None):
        b=json.loads(request.data)
        if self.calls==0:
            messages=[m for m in b["messages"] if m["role"]=="user"]
            require(any(self.prompt in (m["content"] if isinstance(m.get("content"),str)
                        else "".join(x.get("text","") for x in m.get("content",[]) if isinstance(x,dict)))
                        for m in messages),"task/hint not observed")
            self.prompt_observed=True
        out=super().open(request,timeout)
        if self.calls==3: self.deferred_feedback=True
        return out

def run(base,mode,row):
    policy=RepositoryPolicy([TARGET,PROTECTED,DEFERRED],[TARGET],[COMMAND])
    context=RevisionContext(base,base.digest(),policy,TASK,[TARGET],[PROTECTED],HintBudget(512,2))
    hint=context.hint()
    require(hint["status"]=="SELECTED_HINT" and DEFERRED in hint["deferred_files"],"fixture selection")
    optimized,measurement=context.native_prompt()
    require(measurement["hint_applied"],"hint not applied")
    prompt=TASK if mode=="verbatim" else optimized
    c=relay.ProductController(5,serial=True)
    guard=ShellGuard(c)
    fixture=ContextFixture(c,prompt)
    op=uuid.uuid4().hex
    data={}
    row.update(mode=mode,status="UNKNOWN",worker_removed=False,workspace_removed=False,
               actual_upstream_attempts=0,manifest_sha256=base.digest(),
               selected_files=len(hint["selected"]),deferred_files=len(hint["deferred_files"]),
               source_hint_bytes=hint["selected_source_bytes"],approved_source_bytes=hint["approved_source_bytes"],
               prompt_bytes=len(prompt.encode()),prompt_sha256=snap.sha(prompt.encode()),
               hint_applied=mode=="selected",provider_token_savings=None)
    try:
        with workspace(base,op) as (volume,keeper,kid):
            with tempfile.TemporaryDirectory(prefix="m04-context-relay-") as tmp:
                os.chmod(tmp,0o711);sock=Path(tmp)/"api.sock"
                with relay.Relay(str(sock),MODEL,"offline-fixture",c,None,mock_opener=fixture,
                                 repository_policy=policy,shell_guard=guard) as server:
                    os.chmod(sock,0o666)
                    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
                    try:
                        def collect(info):
                            guard.assert_clear()
                            data["files"],_=stopped_collect(base,[TARGET],volume,keeper,kid,info,IMAGE)
                        row["native"]=worker(IMAGE,["bun","-e",bind_adapter(prompt)],seconds=90,
                            relay_dir=tmp,stop_event=c.stop_requested,workspace_volume=volume,stopped_collector=collect)
                        row["worker_removed"]=True
                    finally:
                        c.seal();guard.close();server.shutdown();th.join(5)
                        row["invalid_requests"]=server.invalid_requests
                        row["context_receipts"]=[dict(request=i,**r) for i,r in sorted(server.context_receipts.items())]
        row["workspace_removed"]=True
        row["relay"]=c.snapshot();row["shell_guard"]=guard.snapshot()
        row["prompt_observed"]=fixture.prompt_observed;row["deferred_feedback"]=fixture.deferred_feedback
        expected={TARGET:FINAL.encode(),PROTECTED:PROTECTED_BYTES.encode(),DEFERRED:RULES.encode()}
        row["candidate_exact"]=data.get("files")==expected
        row["candidate_content_sha256"]=snap.sha(snap.canonical({p:snap.sha(v) for p,v in data.get("files",{}).items()}))
        require(row["candidate_exact"] and fixture.prompt_observed and fixture.deferred_feedback
                and row["invalid_requests"]==0 and c.snapshot()["attempts"]==c.snapshot()["settled"]==c.snapshot()["accepted"]==5
                and c.snapshot()["in_flight"]==0 and c.snapshot()["stop_reason"] is None
                and row["shell_guard"]["completed"]==1 and not row["shell_guard"]["pending"]
                and row["native"]["native_tools"]==["read","read","edit","shell"],"native context control")
        row["status"]="PASS"
    except (Exception,KeyboardInterrupt) as exc:
        row["error_type"]=type(exc).__name__
    finally:
        c.seal();guard.close()
        row["relay"]=c.snapshot();row["shell_guard"]=guard.snapshot()

def write(path,report):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(report,f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",required=True,type=Path)
    a=p.parse_args();os.umask(0o077);a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=a.evidence/"receipt.json"
    report={"status":"UNKNOWN","model_inference":False,"actual_upstream_attempts":0,"scope":"scripted native retrieval, not model quality or token benchmark",
            "controls":[{"mode":m,"status":"NOT_RUN"} for m in ("verbatim","selected")]}
    try:
        report["repository"]=repository_identity(ROOT)
        require(report["repository"]["tracked_tree_clean"],"source changed")
        require(inspect("image",IMAGE)["Id"]==IMAGE and inspect("image",PROJECT)["Id"]==PROJECT,"image identity")
        report["runtime_image"]=IMAGE;report["project_image"]=PROJECT
        report["runner_sha256"]=snap.sha(Path(__file__).read_bytes())
        report["adapter_sha256"]=snap.sha((ROOT/"runtime/repository_agent.ts").read_bytes())
        with tempfile.TemporaryDirectory(prefix="m04-context-source-") as tmp:
            base=fixture_snapshot(Path(tmp)/"repo")
            for row in report["controls"]:
                run(base,row["mode"],row);write(path,report)
                if row["status"]!="PASS": break
        arow,brow=report["controls"]
        if arow["status"]==brow["status"]=="PASS" and arow["candidate_content_sha256"]==brow["candidate_content_sha256"]:
            report["status"]="M04_NATIVE_CONTEXT_RETRIEVAL_PASS"
    except (Exception,KeyboardInterrupt) as exc:
        report["error_type"]=type(exc).__name__
    finally:
        write(path,report);print(json.dumps(report,indent=2))
    return 0 if report["status"]=="M04_NATIVE_CONTEXT_RETRIEVAL_PASS" else 2

if __name__=="__main__": raise SystemExit(main())
