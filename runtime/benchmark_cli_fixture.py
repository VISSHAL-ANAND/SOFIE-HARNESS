"""M03.1 local-only stock CLI fixture; never imported by a live runner.

Reuse the historical stock CLI preload/config/event contract inside the
qualified M02 worker. All model responses are synthetic. No host relay,
real credentials, evaluator code or network access.
"""
import hashlib
import http.server
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading

REQUIRED={"read","edit","write","glob","grep","shell"}
EXTRA="opencode_worktree_remove"
MARKER="SOFIE_STOCK_CLI_OK"

def catalog(tools):
    if type(tools) is not list or any(type(t) is not dict or t.get("type")!="function" or
                                     type(t.get("function")) is not dict for t in tools):
        raise ValueError("tool schema shape")
    names=[t["function"].get("name") for t in tools]
    if len(names)!=len(set(names)) or set(names) not in (REQUIRED,REQUIRED|{EXTRA}):
        raise ValueError("unqualified catalog")
    raw=json.dumps(sorted(tools,key=lambda t:t["function"]["name"]),sort_keys=True,
                   separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
    return {"names":sorted(names),"sha256":hashlib.sha256(raw).hexdigest()}

def payload(body,index,steps,model,prompt):
    if body.get("model")!=model or type(body.get("stream")) is not bool:
        raise ValueError("model/stream")
    messages=body.get("messages")
    if type(messages) is not list or not all(type(m) is dict for m in messages):
        raise ValueError("messages")
    if not any(m.get("role")=="user" and prompt in json.dumps(m,ensure_ascii=False).replace('\\"','"')
               for m in messages):
        # The prompt contains quotes; compare decoded content recursively too.
        def contains(value):
            if isinstance(value,str): return prompt in value
            if isinstance(value,list): return any(contains(x) for x in value)
            if isinstance(value,dict): return any(contains(x) for x in value.values())
            return False
        if not any(m.get("role")=="user" and contains(m.get("content")) for m in messages):
            raise ValueError("prompt mismatch")
    feedback=[m for m in messages if m.get("role")=="tool"]
    if not 1<=index<=len(steps)+1 or len(feedback)!=index-1:
        raise ValueError("fixture sequence")
    for i,row in enumerate(feedback,1):
        if row.get("tool_call_id")!="stock_call_"+str(i):
            raise ValueError("feedback identity")
    if feedback and steps[index-2][2] and steps[index-2][2] not in json.dumps(feedback[-1]):
        raise ValueError("missing tool feedback")
    tools=catalog(body.get("tools"))
    base={"id":"m03_fixture_"+str(index),"created":1,"model":model}
    message={"role":"assistant","content":MARKER};finish="stop"
    if index<=len(steps):
        name,args,_=steps[index-1]
        call={"id":"stock_call_"+str(index),"type":"function",
              "function":{"name":name,"arguments":json.dumps(args)}}
        if body["stream"]: call["index"]=0
        message={"role":"assistant","content":None,"tool_calls":[call]}
        finish="tool_calls"
    usage={"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}
    if body["stream"]:
        chunks=[{**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":message,"finish_reason":None}]},
                {**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":{},"finish_reason":finish}]},
                {**base,"object":"chat.completion.chunk","choices":[],"usage":usage}]
        raw=b"".join(b"data: "+json.dumps(c).encode()+b"\n\n" for c in chunks)+b"data: [DONE]\n\n"
        mime="text/event-stream"
    else:
        raw=json.dumps({**base,"object":"chat.completion","choices":[{"index":0,"message":message,
                         "finish_reason":finish}],"usage":usage}).encode()
        mime="application/json"
    return raw,mime,tools

def main(stock_source,settings):
    target=settings["target"];model=settings["model"];prompt=settings["task"]
    original=Path("/workspace",target).read_text()
    steps=[("read",{"path":target},"add_one"),
           ("edit",{"path":target,"oldString":original,"newString":original+
                    "\n\ndef clamp(value, lower, upper):\n    if lower > upper:\n        raise ValueError('invalid bounds')\n    return min(max(value, lower), upper)\n"},None),
           ("shell",{"command":settings["shell"],"workdir":"/workspace",
                     "timeout":10000,"background":False},"SYNTAX_OK")]
    rows=[];invalid=[];lock=threading.Lock()
    with tempfile.TemporaryDirectory(prefix="m03-cli-fixture-") as temp:
        root=Path(temp)
        stock_path=root/"stock.py";stock_path.write_text(stock_source)
        stock=runpy.run_path(str(stock_path))
        class Handler(stock["Handler"]):
            def do_GET(self):
                with lock: invalid.append("GET")
                self.answer(403,b'{"error":"route blocked"}')
            def do_POST(self):
                with lock:
                    try:
                        size=int(self.headers.get("Content-Length","0"))
                        if self.path!="/v1/chat/completions" or not 0<size<=131072 or self.headers.get("Transfer-Encoding"):
                            raise ValueError("route/size")
                        self.connection.settimeout(10)
                        raw=self.rfile.read(size)
                        if len(raw)!=size: raise ValueError("body size")
                        body=json.loads(raw)
                        data,mime,tools=payload(body,len(rows)+1,steps,model,prompt)
                        rows.append({"request":len(rows)+1,"catalog":tools,
                            "stream":body["stream"],"temperature":body.get("temperature"),
                            "top_p":body.get("top_p"),"max_tokens":body.get("max_tokens"),
                            "max_completion_tokens":body.get("max_completion_tokens")})
                        self.answer(200,data,mime)
                    except (ValueError,TypeError,KeyError,OSError):
                        invalid.append("POST")
                        self.answer(400,b'{"error":"fixture rejected"}')
        with http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            server.daemon_threads=True
            config=root/"config";config.mkdir()
            path=config/"opencode.json"
            provider="sofie-fixture"
            perms=[{"action":"*","resource":"*","effect":"deny"}]
            perms.extend({"action":a,"resource":"*","effect":"allow"} for a in ("read","glob","grep","shell"))
            perms.extend([{"action":"edit","resource":target,"effect":"allow"},
                          {"action":"external_directory","resource":"*","effect":"deny"}])
            path.write_text(json.dumps({"model":provider+"/"+model,
                "providers":{provider:{"package":"@opencode/ai/providers/openai-compatible",
                "settings":{"baseURL":"http://127.0.0.1:"+str(server.server_port)+"/v1",
                            "apiKey":"fixture-not-a-secret"},
                "models":{model:{"capabilities":{"tools":True},
                          "limit":{"context":8192,"output":4096}}}}},
                "permissions":perms,
                "experimental":{"full_codemode":False,"codemode_agents":False,"machine_relays":False}}))
            env=dict(os.environ,OPENCODE_CONFIG_DIR=str(config),OPENCODE_CONFIG=str(path),
                     OPENCODE_DISABLE_MODELS_FETCH="1",OPENCODE_CONFIG_PROJECT_DISABLE="1",
                     OPENCODE_DISABLE_CLAUDE_CODE="1",OPENCODE_FILEWATCHER_DISABLE="1",
                     OPENCODE_DISABLE_FFF="1",TERM="dumb",NO_COLOR="1")
            env.pop("BUN_OPTIONS",None)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                preload,env["BUN_OPTIONS"]=stock["resolve_preload"](env)
                argv=["/usr/local/bin/bun",stock["ENTRY"],"run","--standalone","--model",
                      provider+"/"+model,"--agent","build","--format","json","--title","M03 fixture",prompt]
                p=subprocess.run(argv,cwd="/workspace",env=env,stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=100,check=False)
                events=stock["parse_cli"](p.stdout.decode("utf-8","replace"))
                expected=[{"tool":n,"status":"completed"} for n in ("read","edit","shell")]
                if p.returncode or invalid or len(rows)!=4 or events["tool_outcomes"]!=expected or \
                        events["error_events"] or not events["marker_text"]:
                    print("CLI fixture diagnostics:",p.returncode,events,rows,invalid,file=sys.stderr)
                    print(p.stderr.decode("utf-8","replace")[-1800:],file=sys.stderr)
                    raise RuntimeError("stock CLI fixture incomplete")
                if len({r["catalog"]["sha256"] for r in rows})!=1:
                    raise RuntimeError("catalog changed during fixture")
                result={"status":"PASS","actual_upstream_attempts":0,
                        "cli_entry_sha256":hashlib.sha256(Path(stock["ENTRY"]).read_bytes()).hexdigest(),
                        "preload_sha256":hashlib.sha256(Path(preload).read_bytes()).hexdigest(),
                        "argv":argv,"events":events,"requests":rows,"invalid_requests":0,
                        "catalog":rows[0]["catalog"]}
                print("SOFIE_CONTROL "+json.dumps(result),flush=True)
            finally:
                server.shutdown();thread.join(timeout=5)

if __name__=="__main__":
    main(sys.argv[1],json.loads(sys.argv[2]))
