"""Bounded, content-free transport observations for the M03 diagnostic.

Do not log error message text, arbitrary headers, request content, credentials,
or response text. Classifications are fixed labels, not provider diagnoses.
"""
import json
import re
import threading
from urllib.error import HTTPError

ROLES=("system","developer","user","assistant","tool")
KNOWN_FIELDS=("model","messages","tools","stream","max_tokens","max_completion_tokens",
              "temperature","top_p","parallel_tool_calls","tool_choice","stream_options",
              "stop","seed","presence_penalty","frequency_penalty")
HEADER_NAMES=("x-request-id","request-id","x-correlation-id","traceparent")
ID=re.compile(r"(?:[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}|[a-fA-F0-9]{32}|(?:req|request|chatcmpl)[_-][a-fA-F0-9]{16,64})\Z")
TRACE=re.compile(r"00-[a-f0-9]{32}-[a-f0-9]{16}-[a-f0-9]{2}\Z")
ERROR_TYPES={"invalid_request_error","server_error","internal_server_error",
             "rate_limit_error","authentication_error","api_error","overloaded_error"}
ERROR_CODES={"invalid_request","invalid_parameter","invalid_api_key","rate_limit_exceeded",
             "context_length_exceeded","model_not_found","server_error","internal_server_error",
             "tool_call_error","invalid_tool_calls","overloaded"}
RULES=(
    ("TOOL_MESSAGE_OR_CALL_ID",r"tool.call.id|tool message|tool response|tool result|tool_calls|tool call"),
    ("CHAT_TEMPLATE",r"chat.template|jinja|apply_chat_template|template rendering"),
    ("CONTEXT_LIMIT",r"context.length|context.window|maximum context|too many tokens"),
    ("SAMPLING_OR_PARAMETER",r"temperature|top_p|max_tokens|max_completion_tokens|unsupported parameter"),
    ("MODEL_OR_BACKEND",r"model.not.found|engine.dead|backend unavailable|worker.*(failed|dead)"),
    ("CAPACITY",r"out.of.memory|overload|capacity|cuda.*memory|rate.limit"),
    ("TIMEOUT",r"timed.out|timeout|deadline exceeded"),
    ("INTERNAL_ERROR",r"internal.server.error|internal error|unexpected error"),
)

def request_shape(body):
    messages=body.get("messages",[])
    roles=[];pending=[];results=0;matched=0;assistant_calls=0
    entries=[]
    for m in messages:
        role=m.get("role")
        roles.append(role if role in ROLES else "other")
        content=m.get("content")
        kind=("null" if content is None else "string" if isinstance(content,str)
              else "array" if isinstance(content,list) else "other")
        calls=m.get("tool_calls")
        count=len(calls) if isinstance(calls,list) else 0
        entry={"role":roles[-1],"content_kind":kind,"tool_calls":count,
               "content_bytes":len(json.dumps(content,ensure_ascii=False).encode())}
        if role=="assistant" and isinstance(calls,list):
            for call in calls:
                if isinstance(call,dict):
                    ident=call.get("id")
                    if isinstance(ident,str): pending.append(ident)
                    assistant_calls+=1
        if role=="tool":
            results+=1
            ident=m.get("tool_call_id")
            ok=isinstance(ident,str) and ident in pending
            if ok: pending.remove(ident);matched+=1
            entry["matches_prior_call"]=ok
        entries.append(entry)
    return {"fields":[k for k in KNOWN_FIELDS if k in body],
            "other_field_count":len(set(body)-set(KNOWN_FIELDS)),
            "roles":roles,"messages":entries,"assistant_calls":assistant_calls,
            "tool_results":results,"matched_tool_results":matched,
            "unresolved_call_ids":len(pending),"advertised_tools":len(body.get("tools",[])),
            "stream":body.get("stream") is True,"max_tokens":body.get("max_tokens"),
            "temperature":body.get("temperature"),"top_p":body.get("top_p"),
            "parallel_tool_calls":body.get("parallel_tool_calls")}

def correlation(headers):
    out={}
    if headers is None: return out
    for name in HEADER_NAMES:
        v=headers.get(name)
        if isinstance(v,str) and (TRACE.fullmatch(v) if name=="traceparent" else ID.fullmatch(v)):
            out[name]=v
    return out

def http_error(exc):
    info={"http_status":exc.code,"correlation":correlation(exc.headers)}
    try:
        raw=exc.read(16385)
        info["error_body_bytes_observed"]=len(raw)
        info["error_body_truncated"]=len(raw)>16384
        text=raw[:16384].decode("utf-8","replace")
        try:
            d=json.loads(text)
            err=d.get("error",d) if isinstance(d,dict) else {}
            if isinstance(err,dict):
                typ=err.get("type");code=err.get("code")
                if isinstance(typ,str) and typ in ERROR_TYPES: info["error_type"]=typ
                if isinstance(code,str) and code in ERROR_CODES: info["error_code"]=code
        except (ValueError,TypeError): pass
        info["classifications"]=[label for label,pattern in RULES if re.search(pattern,text,re.I)] or ["UNCLASSIFIED"]
    except (OSError,ValueError,TypeError):
        info["classifications"]=["ERROR_BODY_UNAVAILABLE"]
    return info

class ObservedOpener:
    def __init__(self,delegate,endpoint,max_attempts=2):
        if max_attempts!=2: raise ValueError("diagnostic budget")
        self.delegate=delegate
        self.endpoint=endpoint
        self.rows=[]
        self.lock=threading.Lock()

    def open(self,request,timeout=None):
        if request.full_url!=self.endpoint or request.get_method()!="POST":
            raise ValueError("diagnostic route")
        body=json.loads(request.data)
        with self.lock:
            if len(self.rows)>=2: raise ValueError("diagnostic budget exhausted")
            row={"request":len(self.rows)+1,"request_bytes":len(request.data),
                 "shape":request_shape(body)}
            self.rows.append(row)
        try:
            response=self.delegate.open(request,timeout=timeout)
            row.update(http_status=getattr(response,"status",200),
                       correlation=correlation(response.headers))
            return response
        except HTTPError as exc:
            row.update(http_error(exc))
            raise
        except OSError:
            row.update(http_status=None,classifications=["TRANSPORT_ERROR"])
            raise
