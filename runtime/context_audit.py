"""M04.2 offline audited projection over the frozen duplicate-read projector.

Only a same-request, earlier, complete native read can be an anchor.
Prove exact reconstruction before releasing a transformed request. No content
or tool-call identifiers in evidence; no tokenizer, relevance or model claims.
"""
import copy
import hashlib
import json

MAX_REPLACEMENTS=32

def sha(value):
    return hashlib.sha256(value).hexdigest()

def wire(value):
    # Matches the product relay's actual outgoing json.dumps serialization.
    return json.dumps(value).encode()

def read_inventory(messages,legacy):
    """Map completed sequential native reads to their conservative read epochs.

    Refuse ambiguous histories rather than guess. Parallel batches and every
    non-read operation reset the epoch; their results remain unchanged.
    """
    epoch=0;pending={};seen=set();reads={}
    for i,m in enumerate(messages):
        if not isinstance(m,dict): raise ValueError("message shape")
        role=m.get("role")
        if role in ("system","developer","user"):
            if pending: raise ValueError("unsettled call")
            epoch+=1
        elif role=="assistant":
            if pending: raise ValueError("unsettled call")
            calls=m.get("tool_calls",[])
            if calls is None: calls=[]
            if not isinstance(calls,list): raise ValueError("call shape")
            if not calls: continue
            for c in calls:
                if not isinstance(c,dict): raise ValueError("call shape")
                ident=c.get("id");fn=c.get("function")
                if not isinstance(ident,str) or not legacy.ID.fullmatch(ident) or ident in seen or not isinstance(fn,dict):
                    raise ValueError("call identity")
                seen.add(ident)
                args=fn.get("arguments")
                eligible=(len(calls)==1 and fn.get("name")=="read" and isinstance(args,str))
                if not eligible: epoch+=1
                pending[ident]=(eligible,args)
        elif role=="tool":
            ident=m.get("tool_call_id")
            if not isinstance(ident,str) or ident not in pending: raise ValueError("unmatched result")
            eligible,args=pending.pop(ident);value=legacy.text_content(m)
            if not eligible or value is None or not legacy.READ_HEADER.match(value) or len(value.encode())<legacy.MIN_BYTES:
                epoch+=1
            else:
                reads[i]=(ident,args,value,epoch)
        else:
            raise ValueError("unsupported role")
    if pending: raise ValueError("unsettled call")
    return reads

def verify_projection(original,projected,legacy):
    if not isinstance(original.get("messages"),list) or not isinstance(projected,dict):
        raise ValueError("message shape")
    a=original["messages"];b=projected.get("messages")
    if not isinstance(b,list) or len(a)!=len(b): raise ValueError("message count")
    if {k:v for k,v in original.items() if k!="messages"}!={k:v for k,v in projected.items() if k!="messages"}:
        raise ValueError("request settings changed")
    reads=read_inventory(a,legacy)
    reconstructed=copy.deepcopy(projected)
    refs=[]
    for i,(before,after) in enumerate(zip(a,b)):
        if before==after: continue
        if i not in reads or not isinstance(after,dict): raise ValueError("protected content changed")
        ident,args,value,epoch=reads[i]
        anchors=[j for j,(aid,aa,av,ae) in reads.items()
                 if j<i and aa==args and av==value and ae==epoch and a[j]==b[j]
                 and legacy.text_content(after)==legacy.reference(aid,value)]
        if len(anchors)!=1: raise ValueError("missing or ambiguous full anchor")
        j=anchors[0]
        restored=copy.deepcopy(after)
        legacy.replace_text(restored,value)
        if restored!=before: raise ValueError("non-content change")
        reconstructed["messages"][i]=restored
        refs.append({"message_index":i,"anchor_index":j,"read_sha256":sha(value.encode()),
                     "read_bytes":len(value.encode())})
        if len(refs)>MAX_REPLACEMENTS: raise ValueError("provenance bound")
    if reconstructed!=original: raise ValueError("reconstruction mismatch")
    return refs

def project(body,legacy):
    original=copy.deepcopy(body)
    before=len(legacy.encoded(original));wire_before=len(wire(original))
    result=copy.deepcopy(original);refs=[];status="VERBATIM_FALLBACK"
    try:
        # Pass a copy: even a defective projector cannot mutate the baseline.
        candidate,_=legacy.project(copy.deepcopy(original))
        proposed=verify_projection(original,candidate,legacy)
        if len(wire(candidate))>wire_before or len(legacy.encoded(candidate))>before:
            raise ValueError("projection expanded")
        result=candidate;refs=proposed
        status="AUDITED_DUPLICATES" if refs else "UNCHANGED"
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError):
        pass
    after=len(legacy.encoded(result));wire_after=len(wire(result))
    messages=original.get("messages")
    protected=sum(isinstance(m,dict) and m.get("role") in ("system","developer","user") for m in messages) if isinstance(messages,list) else None
    return result,{"schema":"context-audit/v1","status":status,"before_bytes":before,"after_bytes":after,
        "duplicates":len(refs),"saved_bytes":before-after,"wire_before_bytes":wire_before,
        "wire_after_bytes":wire_after,"wire_saved_bytes":wire_before-wire_after,
        "protected_instruction_messages":protected,"references":refs,
        "exact_reconstruction":True,"provider_token_savings":None,
        "measurement":"serialized request bytes, not provider tokens"}
