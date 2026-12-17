"""M02.2 repository tool admission for the credential-free relay profile.

Validate native arguments, not a shell sandbox. The repository profile is
deliberately mock-only until the actual worker, timeout/background handling,
and stopped-worker collector are independently qualified.
"""
import json
from pathlib import PurePosixPath

TOOLS=frozenset(("read","glob","grep","edit","write","shell"))
WORKSPACE="/workspace"
MAX_INPUT=131072
MAX_OUTPUT=4096
MAX_ARGUMENT=65536
MAX_SHELL_MS=30000

def strict_json(raw):
    def unique(items):
        out={}
        for k,v in items:
            if k in out:
                raise ValueError("duplicate JSON key")
            out[k]=v
        return out
    def invalid(_):
        raise ValueError("nonfinite JSON")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)

def require(ok,label):
    if not ok:
        raise ValueError(label)

def relative(value):
    require(isinstance(value,str) and 0<len(value)<=4096 and
            not any(c in value for c in ("\0","\\","\n","\r")),"path")
    if value==WORKSPACE:
        return "."
    if value.startswith(WORKSPACE+"/"):
        value=value[len(WORKSPACE)+1:]
    elif value.startswith("./"):
        value=value[2:]
    require(not value.startswith("/"),"external path")
    if value==".":
        return value
    parts=value.split("/")
    require(all(p and p not in (".","..") and not p.startswith(".") for p in parts),"path component")
    return value

def text(value,limit=MAX_ARGUMENT,empty=False):
    require(isinstance(value,str) and (empty or bool(value)) and
            "\0" not in value and len(value.encode())<=limit,"string argument")

def integer(value,lo,hi):
    require(type(value) is int and lo<=value<=hi,"integer argument")

class RepositoryPolicy:
    def __init__(self,files,writable,commands=()):
        require(type(files) in (list,tuple) and 0<len(files)<=10000,"file inventory")
        self.files=frozenset(relative(p) for p in files)
        self.writable=frozenset(relative(p) for p in writable)
        require("." not in self.files and len(self.files)==len(files)
                and self.writable<=self.files and bool(self.writable),"scope")
        self.directories=frozenset({"."}|{str(parent) for p in self.files for parent in PurePosixPath(p).parents})
        self.commands=frozenset(commands)
        for cmd in self.commands:
            text(cmd,4096)

    def prepare(self,raw,model):
        require(0<len(raw)<=MAX_INPUT,"request size")
        body=strict_json(raw)
        require(type(body) is dict and body.get("model")==model and model in ("sofie-code-0","sofie-think-0"),"model pin")
        messages=body.get("messages")
        require(type(messages) is list and bool(messages) and all(type(m) is dict and m.get("role") in
                ("system","developer","user","assistant","tool") for m in messages),"messages")
        tools=body.get("tools")
        require(type(tools) is list and len(tools)==len(TOOLS),"tool inventory")
        names=[]
        for tool in tools:
            require(type(tool) is dict and tool.get("type")=="function" and type(tool.get("function")) is dict,"tool")
            name=tool["function"].get("name")
            require(type(name) is str and name in TOOLS,"tool name")
            names.append(name)
        require(set(names)==TOOLS,"tool inventory")
        require(type(body.get("stream")) is bool and type(body.get("n",1)) is int and body.get("n",1)==1,"request shape")
        requested=body.get("max_tokens",body.get("max_completion_tokens",MAX_OUTPUT))
        integer(requested,1,2**31-1)
        allowed={"model","messages","stream","tools","tool_choice","temperature","top_p","stop","seed",
                 "stream_options","presence_penalty","frequency_penalty"}
        result={k:v for k,v in body.items() if k in allowed}
        result.update(max_tokens=min(requested,MAX_OUTPUT),parallel_tool_calls=False)
        return result

    def arguments(self,name,args):
        require(name in TOOLS and type(args) is dict,"tool arguments")
        keys={
            "read":({"path"},{"offset","limit"}),
            "glob":({"pattern"},{"path","hidden","limit"}),
            "grep":({"pattern"},{"path","include","literal","caseSensitive","limit"}),
            "edit":({"path","oldString","newString"},{"replaceAll"}),
            "write":({"path","content"},set()),
            "shell":({"command","workdir","timeout","background"},set()),
        }
        required,optional=keys[name]
        require(required<=args.keys()<=required|optional,"argument fields")
        if name in ("read","edit","write"):
            path=relative(args["path"])
            allowed=(self.files|self.directories) if name=="read" else self.writable
            require(path in allowed,"file scope")
        if name in ("glob","grep"):
            text(args["pattern"],4096)
            path=relative(args.get("path","."))
            require(path in self.directories or name=="grep" and path in self.files,"search scope")
            if "include" in args:
                text(args["include"],4096)
        for field in ("oldString","newString","content"):
            if field in args:
                text(args[field],MAX_ARGUMENT,empty=field!="oldString")
        if name=="edit":
            require(args["oldString"]!=args["newString"],"no-op edit")
        for field in ("hidden","literal","caseSensitive","replaceAll"):
            if field in args:
                require(type(args[field]) is bool,"boolean argument")
        if "hidden" in args:
            require(not args["hidden"],"hidden search disabled")
        if "offset" in args:
            integer(args["offset"],1,2**31-1)
        if "limit" in args:
            integer(args["limit"],1,2000)
        if name=="shell":
            text(args["command"],4096)
            require(args["command"] in self.commands,"command not approved for offline control")
            require(relative(args["workdir"]) in self.directories,"shell workdir")
            integer(args["timeout"],1,MAX_SHELL_MS)
            require(args["background"] is False,"background shell denied")

    def calls(self,raw,stream):
        """One complete native call per response; strict fragments and arguments."""
        calls={}
        done=False
        if stream:
            frames=[]
            for line in raw.splitlines():
                if not line.startswith(b"data:"):
                    continue
                data=line[5:].strip()
                if not data:
                    continue
                require(not done,"data after terminator")
                if data==b"[DONE]":
                    done=True
                else:
                    frames.append(strict_json(data))
            require(done and bool(frames),"stream terminator")
        else:
            frames=[strict_json(raw)]
        for frame in frames:
            require(type(frame) is dict and type(frame.get("choices")) is list,"response shape")
            choices=frame["choices"]
            require(len(choices)<=1 if stream else len(choices)==1,"choice inventory")
            for choice in choices:
                require(type(choice) is dict and choice.get("index",0)==0,"choice")
                delta=choice.get("delta" if stream else "message")
                require(type(delta) is dict and delta.get("function_call") is None,"response message")
                items=delta.get("tool_calls")
                if items is None:
                    items=[]
                require(type(items) is list and len(items)<=1,"serial native tools only")
                for item in items:
                    require(type(item) is dict and (not stream or type(item.get("index")) is int and item["index"]==0),"call index")
                    require(item.get("type","function")=="function","call type")
                    fn=item.get("function",{})
                    require(type(fn) is dict and set(fn)<={"name","arguments"},"function fields")
                    entry=calls.setdefault(0,{"id":"","name":"","arguments":""})
                    for field,fragment in (("id",item.get("id","")),("name",fn.get("name","")),("arguments",fn.get("arguments",""))):
                        require(type(fragment) is str,"fragment")
                        entry[field]+=fragment
                        require(len(entry[field].encode())<=(MAX_ARGUMENT if field=="arguments" else 256),"fragment bound")
        for call in calls.values():
            require(bool(call["id"]) and call["name"] in TOOLS,"call identity")
            self.arguments(call["name"],strict_json(call["arguments"]))
        return list(calls.values())

    def validate(self,raw,stream):
        return len(self.calls(raw,stream))
