"""Trusted worker wrapper for the pinned unmodified stock CLI.

No model credentials, synthetic solutions or evaluator in this source.
The loopback bridge forwards only chat completions to the host Unix socket.
Shell completion uses structured CLI events, not text from model/tool output.
"""
import hashlib
import http.client
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

MAX_BODY=131072
MAX_RESPONSE=2000000
PATH="/v1/chat/completions"
SOCKET="/relay/api.sock"
ALLOWED={"read","edit","write","glob","grep","shell"}

class UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)

def relay_post(path,body):
    c=UnixHTTP("localhost",timeout=100)
    try:
        c.request("POST",path,body,{"Content-Type":"application/json"})
        r=c.getresponse()
        data=r.read(MAX_RESPONSE+1)
        if len(data)>MAX_RESPONSE: raise ValueError("relay response bound")
        return r.status,r.getheader("Content-Type","application/json"),r.getheader("X-Sofie-Shell-Token"),data
    finally:
        c.close()

def completion(part,token):
    state=part.get("state",{})
    # noninteractive.ts emits state.metadata.metadata from tool success.
    meta=state.get("metadata",{}).get("metadata",{})
    if not isinstance(meta,dict): meta={}
    ok=(part.get("tool")=="shell" and state.get("status")=="completed"
        and meta.get("status")=="completed" and not meta.get("shellID"))
    return {"token":token,"id":part.get("id"),"status":"completed" if ok else "not_completed"}

class Bridge(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self):
        self.lock=threading.RLock()
        self.condition=threading.Condition(self.lock)
        self.pending=None
        self.forward=threading.Lock()
        self.requests=0
        self.denials=0
        self.invalid=0
        self.shell_completed=0
        super().__init__(("127.0.0.1",0),Handler)

    def shell_event(self,part):
        with self.condition:
            if not self.pending: raise RuntimeError("unadmitted shell event")
            body=completion(part,self.pending)
            status,_,_,_=relay_post("/sofie/shell-completion",json.dumps(body).encode())
            if status!=200 or body["status"]!="completed":
                raise RuntimeError("shell completion rejected")
            self.pending=None
            self.shell_completed+=1
            self.condition.notify_all()

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def answer(self,status,data,mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        with self.server.lock: self.server.invalid+=1
        self.answer(403,b'{"error":{"message":"route blocked"}}')

    def do_POST(self):
        s=self.server
        try:
            size=int(self.headers.get("Content-Length","0"))
            if self.path!=PATH or self.headers.get("Transfer-Encoding") or not 0<size<=MAX_BODY:
                raise ValueError("request bounds")
            self.connection.settimeout(10)
            body=self.rfile.read(size)
            if len(body)!=size: raise ValueError("body length")
            with s.forward:
                with s.condition:
                    if not s.condition.wait_for(lambda:s.pending is None,timeout=12):
                        raise ValueError("shell acknowledgement missing")
                status,mime,token,data=relay_post(PATH,body)
                with s.condition:
                    s.requests+=1
                    if status==429: s.denials+=1
                    if token:
                        if status!=200 or s.pending: raise ValueError("shell token overlap")
                        s.pending=token
                self.answer(status,data,mime)
        except (OSError,ValueError,http.client.HTTPException):
            with s.lock: s.invalid+=1
            try: self.answer(502,b'{"error":{"message":"bridge rejected"}}')
            except OSError: pass

def main(settings):
    target=settings["target"];model=settings["model"];prompt=settings["task"]
    with tempfile.TemporaryDirectory(prefix="m03-cli-") as temp, Bridge() as server:
        root=Path(temp)
        config=root/"config";config.mkdir()
        path=config/"opencode.json";provider="sofie-fixture"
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
        preload=subprocess.check_output(["/usr/local/bin/bun","-e",
            'console.log(Bun.resolveSync("@opentui/solid/preload", "/opt/opencode/packages/cli"))'],
            cwd="/opt/opencode/packages/cli",env=env,timeout=30,text=True).strip()
        if not preload.startswith("/opt/opencode/") or any(c.isspace() for c in preload) or not Path(preload).is_file():
            raise ValueError("preload identity")
        env["BUN_OPTIONS"]="--preload="+preload
        entry="/opt/opencode/packages/cli/src/index.ts"
        if hashlib.sha256(Path(entry).read_bytes()).hexdigest()!=settings["cli_entry_sha256"] or \
                hashlib.sha256(Path(preload).read_bytes()).hexdigest()!=settings["preload_sha256"]:
            raise ValueError("CLI executable identity")
        argv=["/usr/local/bin/bun",entry,"run","--standalone","--model",provider+"/"+model,
              "--agent","build","--format","json","--title","M03 fixture",prompt]
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        events=[];errors=0;steps=0;lines=0
        proc=None
        try:
            with (root/"stderr").open("wb") as err:
                proc=subprocess.Popen(argv,cwd="/workspace",env=env,stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE,stderr=err,start_new_session=True)
                while True:
                    line=proc.stdout.readline(262145)
                    if not line: break
                    lines+=1
                    if len(line)>262144 or lines>1024: raise ValueError("CLI event bound")
                    try: row=json.loads(line)
                    except ValueError: continue
                    if not isinstance(row,dict): continue
                    kind=row.get("type")
                    if kind=="error": errors+=1
                    if kind=="step_finish": steps+=1
                    if kind=="tool_use":
                        part=row.get("part",{});name=part.get("tool")
                        if name not in ALLOWED: raise ValueError("unexpected executed tool")
                        status=part.get("state",{}).get("status")
                        events.append({"tool":name,"status":status})
                        if name=="shell": server.shell_event(part)
                rc=proc.wait(timeout=10)
                with server.lock:
                    result={"status":"PASS","cli_exit":rc,"tool_outcomes":events,
                        "error_events":errors,"step_finish_events":steps,"requests":server.requests,
                        "denials":server.denials,"invalid_requests":server.invalid,
                        "shell_completed":server.shell_completed,"shell_pending":server.pending is not None}
                print("SOFIE_CONTROL "+json.dumps(result),flush=True)
        finally:
            if proc is not None and proc.poll() is None:
                import signal
                os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=5)
            server.shutdown();thread.join(timeout=5)

if __name__=="__main__":
    main(json.loads(sys.argv[1]))
