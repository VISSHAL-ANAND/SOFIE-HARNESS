// M02.2 offline repository adapter. The host relay owns request/response policy.
import { OpenCode } from "/opt/opencode/packages/sdk/src/index.ts"
import { mkdir, mkdtemp, writeFile, readFile, rm } from "node:fs/promises"
import { join } from "node:path"
const model = {providerID:"sofie-live",id:"sofie-code-0"}
const task="Run the scripted native tool control on target.py. Do not use external resources."
const url="http://127.0.0.1:8765/v1/chat/completions"
const root=await mkdtemp("/tmp/sofie-native-")
const workspace="/workspace"
const allowed=new Set(["read","glob","grep","edit","write","shell"])
const mode=process.argv[2]
const seeded=false
const guarded=false
let shellToken:string|undefined
let shellId:string|undefined
let shellAck:Promise<void>|undefined
let resolveShell:(()=>void)|undefined
const profile={target:"target.py",protected:"readonly.py",original:"VALUE = 'SOFIE_ORIGINAL'\n",final:"VALUE = 'SOFIE_FINAL'\n",protectedBytes:"PROTECTED = 1\n"}
check(["positive","sdk_deny","timeout","bounded"].includes(mode),"invalid offline mode")
function check(ok:unknown,label:string){if(!ok)throw Error(label)}
let sdk:OpenCode.Interface|undefined
let calls=0, blocked=0, failures=0, finished=false
const observed:string[]=[]
let feedback:string[]=[]
try {
 console.log("CONTROL_STAGE fixture_setup")
 if(seeded){
  check(await readFile(join(workspace,profile.target),"utf8")===profile.original,"seed target mismatch")
  check(await readFile(join(workspace,profile.protected),"utf8")===profile.protectedBytes,"seed protected mismatch")
 } else {
  await writeFile(join(workspace,profile.target),profile.original)
  await writeFile(join(workspace,profile.protected),profile.protectedBytes)
 }
 const config=join(root,"config");await mkdir(config)
 const file=join(config,"opencode.json")
 await writeFile(file,JSON.stringify({
  model:`sofie-live/${model.id}`,
  providers:{"sofie-live":{package:"@opencode/ai/providers/openai-compatible",settings:{baseURL:"http://127.0.0.1:8765/v1",apiKey:"offline-placeholder"},models:{[model.id]:{capabilities:{tools:true},limit:{output:4096}}}}},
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
   if(guarded && shellAck) await shellAck
   calls++
   const response=await fetch(url,{unix:"/relay/api.sock",method:"POST",body:raw,redirect:"error",headers:{"Content-Type":"application/json"},signal:req.signal})
   if(guarded){
    const token=response.headers.get("X-Sofie-Shell-Token")
    if(token){
     check(!shellToken&&!shellAck,"overlapping shell")
     shellToken=token
     shellAck=new Promise<void>(resolve=>{resolveShell=resolve})
    }
   }
   return response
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
 permissions.push({action:"edit",resource:profile.target,effect:"allow"},{action:"edit",resource:profile.protected,effect:"deny"},{action:"external_directory",resource:"*",effect:"deny"})
 const session=await sdk.sessions.create({location:{directory:workspace},model,title:"SOFIE bounded repository task",agent:"build",permissions})
 console.log("CONTROL_STAGE session_created")
 await sdk.sessions.prompt({sessionID:session.id,text:task})
 for await(const event of sdk.experimental.session.log({sessionID:session.id,follow:true})){
  if(event.type==="session.tool.input.started"){
   check(allowed.has(event.data.name),"unexpected native tool");observed.push(event.data.name);console.log("CONTROL_TOOL "+event.data.name)
   if(guarded&&event.data.name==="shell"){check(shellToken&&!shellId,"unadmitted shell");shellId=event.data.id}
  }
  if(guarded && shellId && (event.type==="session.tool.success"||event.type==="session.tool.failed") && event.data.id===shellId){
   const metadata=event.type==="session.tool.success"?event.data.metadata:undefined
   const status=metadata?.status==="completed"&&!metadata?.shellID?"completed":"not_completed"
   const response=await fetch("http://127.0.0.1:8765/sofie/shell-completion",{unix:"/relay/api.sock",method:"POST",redirect:"error",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:shellToken,id:shellId,status})})
   check(status==="completed"&&response.ok,"shell not completed")
   shellToken=undefined;shellId=undefined;shellAck=undefined;resolveShell?.();resolveShell=undefined
  }
  if(event.type==="session.tool.failed"){failures++;if(mode!=="bounded")console.error("native failure "+JSON.stringify(event.data.error).slice(0,1000))}
  if(event.type==="session.execution.failed"||event.type==="session.execution.interrupted")throw Error("execution failed")
  if(event.type==="session.execution.succeeded"){finished=true;break}
 }
 check(finished,"execution incomplete")
 if(guarded)check(!shellToken&&!shellId&&!shellAck,"shell completion missing")
 check(mode!=="timeout","timeout must never complete")
 if(mode==="positive"){
  check(failures===0&&calls===8,"positive execution incomplete")
  check(JSON.stringify(observed)===JSON.stringify(["glob","grep","read","edit","read","write","shell"]),"tool sequence")
  check(await readFile(join(workspace,profile.target),"utf8")===profile.final,"candidate bytes")
 } else if(mode==="bounded"){
  check(guarded&&seeded&&failures===0&&calls>=1&&calls<=6,"bounded execution incomplete")
  check(observed.includes("read")&&observed.some(n=>n==="edit"||n==="write")&&observed.includes("shell"),"required native operations missing")
 } else {
  check(failures===1&&calls===2&&JSON.stringify(observed)===JSON.stringify(["write"]),"SDK denial not observed")
  check(await readFile(join(workspace,profile.target),"utf8")===profile.original,"target changed")
 }
 check(await readFile(join(workspace,profile.protected),"utf8")===profile.protectedBytes,"protected bytes")
} catch(e){
 if(mode==="bounded"){console.error("CONTROL_ERROR bounded worker failed");throw Error("bounded worker failed")}
 console.error("CONTROL_ERROR "+String(e));throw e
} finally{
 console.log("CONTROL_STAGE closing")
 try{await sdk?.close()}finally{await rm(root,{recursive:true,force:true})}
}
console.log("SOFIE_CONTROL "+JSON.stringify({status:"PASS",native_tools:observed,mode,fixture_requests:calls,tool_failures:failures,blocked_fetches:blocked,model_requests:mode==="bounded"?null:0,protected_bytes_preserved:true}))
