#!/usr/bin/env python3
"""M02.2 first native capability control; scripted provider, no upstream inference.

Uses the M02.1 worker boundary. This is a tool readiness control, not a
live repository adapter, host relay qualification, or permission certification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import urllib.request
import uuid

from sofie_runtime_stress import ControlStop, worker
from sofie_runtime_qualify import docker, inspect, qualify


RG_VERSION = "16.0.0"
RG_ASSET = "ripgrep-16.0.0-x86_64-unknown-linux-musl"
RG_SHA256 = "54268ab4643c00a290a29b0086066d64b3f56236dd805ec64629a86f9bd29fd0"
RG_URL = "https://github.com/BurntSushi/ripgrep/releases/download/16.0.0/" + RG_ASSET + ".tar.gz"

def provision_search(image, evidence):
    """Add the exact upstream-pinned rg to a stopped, never executed build container."""
    parent = inspect("image", image)
    if parent["Os"] != "linux" or parent["Architecture"] != "amd64":
        raise RuntimeError("search dependency pin is Linux amd64 only")
    with tempfile.TemporaryDirectory(prefix="sofie-rg-") as d:
        root = Path(d)
        archive = root / "rg.tar.gz"
        # Build-time public download only. No runtime egress or API credential.
        with urllib.request.urlopen(RG_URL, timeout=45) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != RG_SHA256:
            raise RuntimeError("ripgrep archive size/hash mismatch")
        archive.write_bytes(raw)
        binary = root / "rg"
        with tarfile.open(archive, "r:gz") as t:
            member = t.getmember(RG_ASSET + "/rg")
            if not member.isfile() or not 0 < member.size <= 32 * 1024 * 1024:
                raise RuntimeError("invalid ripgrep binary")
            with t.extractfile(member) as f:
                binary.write_bytes(f.read())
        binary.chmod(0o755)
        name = "sofie-rg-build-" + uuid.uuid4().hex
        try:
            docker("create", "--name", name, "--network", "none", image)
            docker("cp", str(binary), name + ":/usr/local/bin/rg")
            if inspect("container", name)["State"]["Running"]:
                raise RuntimeError("build container unexpectedly running")
            derived = docker("commit", name, timeout=300)
            info = inspect("image", derived)
            if info["Id"] != derived or info["RootFS"]["Layers"][:-1] != parent["RootFS"]["Layers"]:
                raise RuntimeError("derived image ancestry mismatch")
        finally:
            if docker("ps", "-aq", "--filter", "name=^/" + name + "$"):
                docker("rm", "-f", name)
            if docker("ps", "-aq", "--filter", "name=^/" + name + "$"):
                raise RuntimeError("search build cleanup failed")
        evidence.update(parent_image_id=image, derived_image_id=derived,
                        rg_archive_sha256=RG_SHA256,
                        rg_binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
    return derived

SEARCH_CONTROL = r"""
import hashlib,json,pathlib,subprocess
p=pathlib.Path("/usr/local/bin/rg")
version=subprocess.check_output([str(p),"--version"],text=True).splitlines()[0]
print("SOFIE_CONTROL "+json.dumps({"status":"PASS","version":version,"binary_sha256":hashlib.sha256(p.read_bytes()).hexdigest()}))
"""

NATIVE = r"""
import { OpenCode } from "/opt/opencode/packages/sdk/src/index.ts"
import { mkdir, mkdtemp, writeFile, readFile, rm } from "node:fs/promises"
import { join } from "node:path"
const model = {providerID:"sofie-live",id:"sofie-code-0"}
const url="http://127.0.0.1:8765/v1/chat/completions"
const root=await mkdtemp("/tmp/sofie-native-")
const workspace="/workspace"
const allowed=new Set(["read","glob","grep","edit","write","shell"])
const steps=[
 {name:"glob",args:{pattern:"*.py",path:".",hidden:false,limit:10},expect:"target.py"},
 {name:"grep",args:{pattern:"SOFIE_ORIGINAL",path:".",include:"*.py",literal:true,caseSensitive:true,limit:10},expect:"SOFIE_ORIGINAL"},
 {name:"read",args:{path:"target.py"},expect:"SOFIE_ORIGINAL"},
 {name:"edit",args:{path:"target.py",oldString:"SOFIE_ORIGINAL",newString:"SOFIE_EDITED"}},
 {name:"write",args:{path:"target.py",content:"VALUE = 'SOFIE_FINAL'\n"}},
 {name:"shell",args:{command:"python3 -c \"from target import VALUE; print(VALUE)\"",workdir:workspace,timeout:10000,background:false},expect:"SOFIE_FINAL"},
]
function check(ok:unknown,label:string){if(!ok)throw Error(label)}
let sdk:OpenCode.Interface|undefined
let calls=0, blocked=0, failures=0, finished=false
const observed:string[]=[]
let feedback:string[]=[]
try {
 console.log("CONTROL_STAGE fixture_setup")
 await writeFile(join(workspace,"target.py"),"VALUE = 'SOFIE_ORIGINAL'\n")
 await writeFile(join(workspace,"readonly.py"),"PROTECTED = 1\n")
 const config=join(root,"config");await mkdir(config)
 const file=join(config,"opencode.json")
 await writeFile(file,JSON.stringify({
  model:"sofie-live/sofie-code-0",
  providers:{"sofie-live":{package:"@opencode/ai/providers/openai-compatible",settings:{baseURL:"http://127.0.0.1:8765/v1",apiKey:"offline-placeholder"},models:{"sofie-code-0":{capabilities:{tools:true},limit:{output:4096}}}}},
  experimental:{full_codemode:false,codemode_agents:false,machine_relays:false}
 }))
 const guard:NonNullable<OpenCode.CreateOptions["plugins"]>[number]={
  id:"sofie-native-capability-control",
  async setup(ctx){
   const h=await ctx.session.hook("context",req=>{
    for(const name of Object.keys(req.tools))if(!allowed.has(name))delete req.tools[name]
   })
   return ()=>h.dispose()
  }
 }
 console.log("CONTROL_STAGE sdk_create")
 sdk=await OpenCode.create({
  config:{directory:config,project:false,claude:false,file},instructions:{claude:false},
  models:{fetch:false},fs:{filewatcher:false,fff:false},
  database:{path:join(root,"session.sqlite")},events:{persist:true},plugins:[guard],
  fetch:async(input,init)=>{
   const req=new Request(input,init)
   if(req.url!==url||req.method!=="POST"){blocked++;return new Response("offline",{status:403})}
   const raw=await req.text();check(raw.length<=131072,"request size")
   const body=JSON.parse(raw)
   check(body.model===model.id&&typeof body.stream==="boolean","request identity")
   const names=(body.tools??[]).map((t:any)=>t.function.name)
   console.log("CONTROL_CATALOG "+JSON.stringify(names))
   check(names.length===allowed.size&&new Set(names).size===allowed.size&&names.every((n:string)=>allowed.has(n)),"native catalog incomplete: "+JSON.stringify(names))
   const messages=body.messages.filter((m:any)=>m.role==="tool")
   const step=calls++;console.log("CONTROL_REQUEST "+step);check(step<=steps.length&&messages.length===step,"fixture request budget/feedback mismatch")
   if(step>0){
    const previous=steps[step-1]
    const result=JSON.stringify(messages[step-1])
    feedback.push(previous.name)
    if(previous.expect)check(result.includes(previous.expect),"native feedback missing for "+previous.name+": "+result.slice(0,800))
   }
   let message:any={role:"assistant",content:"CONTROL_DONE"},finish="stop"
   if(step<steps.length){
    const spec=steps[step];console.log("CONTROL_DISPATCH "+spec.name)
    const call:any={id:"call_control_"+step,type:"function",function:{name:spec.name,arguments:JSON.stringify(spec.args)}}
    if(body.stream)call.index=0
    message={role:"assistant",content:null,tool_calls:[call]};finish="tool_calls"
   }
   const base={id:"control_"+step,model:model.id,created:1}
   if(body.stream){
    const chunks=[{...base,object:"chat.completion.chunk",choices:[{index:0,delta:message,finish_reason:null}]},{...base,object:"chat.completion.chunk",choices:[{index:0,delta:{},finish_reason:finish}]}]
    return new Response(chunks.map(c=>"data: "+JSON.stringify(c)+"\n\n").join("")+"data: [DONE]\n\n",{headers:{"Content-Type":"text/event-stream"}})
   }
   return new Response(JSON.stringify({...base,object:"chat.completion",choices:[{index:0,message,finish_reason:finish}]}),{headers:{"Content-Type":"application/json"}})
  }
 })
 let ready=false;const end=Date.now()+30000
 while(Date.now()<end){
  const r=await sdk.model.list({location:{directory:workspace}})
  if(r.data.some(m=>m.providerID===model.providerID&&m.id===model.id)){ready=true;break}
  await new Promise(r=>setTimeout(r,100))
 }
 check(ready,"SDK readiness");console.log("CONTROL_STAGE sdk_ready")
 const permissions:Array<{action:string;resource:string;effect:"allow"|"deny"}>=[{action:"*",resource:"*",effect:"deny"}]
 for(const action of ["read","glob","grep","shell"])permissions.push({action,resource:"*",effect:"allow"})
 permissions.push({action:"edit",resource:"target.py",effect:"allow"},{action:"external_directory",resource:"*",effect:"deny"})
 const session=await sdk.sessions.create({location:{directory:workspace},model,title:"Offline native tool control",agent:"build",permissions})
 console.log("CONTROL_STAGE session_created")
 await sdk.sessions.prompt({sessionID:session.id,text:"Run the scripted native tool control on target.py. Do not use external resources."})
 for await(const event of sdk.experimental.session.log({sessionID:session.id,follow:true})){
  if(event.type==="session.tool.input.started"){check(allowed.has(event.data.name),"unexpected native tool");observed.push(event.data.name);console.log("CONTROL_TOOL "+event.data.name)}
  if(event.type==="session.tool.failed"){failures++;console.error("native failure "+JSON.stringify(event.data.error).slice(0,1000))}
  if(event.type==="session.execution.failed"||event.type==="session.execution.interrupted")throw Error("execution failed")
  if(event.type==="session.execution.succeeded"){finished=true;break}
 }
 check(finished&&failures===0&&calls===steps.length+1,"execution incomplete")
 check(JSON.stringify(observed)===JSON.stringify(steps.map(s=>s.name)),"tool sequence")
 check(await readFile(join(workspace,"target.py"),"utf8")==="VALUE = 'SOFIE_FINAL'\n","candidate bytes")
 check(await readFile(join(workspace,"readonly.py"),"utf8")==="PROTECTED = 1\n","protected bytes")
} catch(e){
 console.error("CONTROL_ERROR "+String(e));throw e
} finally{
 console.log("CONTROL_STAGE closing")
 try{await sdk?.close()}finally{await rm(root,{recursive:true,force:true})}
}
console.log("SOFIE_CONTROL "+JSON.stringify({status:"PASS",native_tools:observed,fixture_requests:calls,tool_failures:failures,blocked_fetches:blocked,model_requests:0,protected_bytes_preserved:true}))
"""

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--qualification",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--search-image",help="Reuse previously derived local image ID")
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt={"status":"UNKNOWN","inference":False,"live_shell_enabled":False}
    try:
        raw=a.qualification.read_bytes()
        q=json.loads(raw)
        if q.get("status")!="RUNTIME_CONTROLS_PASS" or q.get("inference") is not False:
            raise RuntimeError("M02.1 qualification required")
        image=q["runtime_image_id"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}",image) or inspect("image",image)["Id"]!=image:
            raise RuntimeError("qualified local image missing")
        receipt["runtime_image_id"]=image
        receipt["qualification_sha256"]=hashlib.sha256(raw).hexdigest()
        if a.search_image:
            derived=a.search_image
            info=inspect("image",derived)
            if info["Id"]!=derived or info["RootFS"]["Layers"][:-1]!=inspect("image",image)["RootFS"]["Layers"]:
                raise RuntimeError("search image is not derived from qualified parent")
        else:
            derived=provision_search(image,receipt)
        receipt["derived_image_id"]=derived
        receipt["derived_isolation"]=qualify(derived,runtime=True)
        receipt["search_dependency"]=worker(derived,["python3","-c",SEARCH_CONTROL])
        if receipt["search_dependency"]["version"].split()[:2]!=["ripgrep",RG_VERSION]:
            raise RuntimeError("wrong ripgrep version")
        if "rg_binary_sha256" in receipt and receipt["search_dependency"]["binary_sha256"]!=receipt["rg_binary_sha256"]:
            raise RuntimeError("ripgrep binary hash mismatch")
        receipt["native"]=worker(derived,["bun","-e",NATIVE],seconds=90)
        receipt["status"]="NATIVE_CAPABILITIES_PASS"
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
