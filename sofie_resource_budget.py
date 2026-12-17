"""Durable offline workflow resource reservations, in the existing attempt ledger.

Conservative no-refund reservations for model steps and response tool slots.
Auxiliary observation batches are charged before dispatch. A Linux boot-scoped
monotonic clock prevents a pause, process restart or rewind resetting time.
No live profile, child dispatch, new state store or provider token guarantee.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import time
from runtime.resource_limits import ResourceLimits

SCOPE="OFFLINE_FIXTURE_ONLY"

@dataclass(frozen=True)
class WorkflowLimits:
    model_steps:int
    tool_slots:int
    elapsed_ms:int
    auxiliary_batches:int
    max_tool_slots_per_attempt:int=8
    hard_provider_tokens:int|None=None

    def __post_init__(self):
        ResourceLimits(self.model_steps,self.tool_slots,self.elapsed_ms,self.hard_provider_tokens)
        if (type(self.auxiliary_batches) is not int or not 1<=self.auxiliary_batches<=256
                or type(self.max_tool_slots_per_attempt) is not int
                or not 1<=self.max_tool_slots_per_attempt<=64):
            raise ValueError("invalid workflow resource limit")

    def receipt(self):
        return {"model_steps":self.model_steps,"tool_slots":self.tool_slots,
                "elapsed_ms":self.elapsed_ms,"auxiliary_batches":self.auxiliary_batches,
                "max_tool_slots_per_attempt":self.max_tool_slots_per_attempt,
                "hard_provider_tokens":None}

def boot_identity():
    value=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",value):
        raise ValueError("unqualified monotonic clock identity")
    return value

def bind(limits):
    if not isinstance(limits,WorkflowLimits):
        raise ValueError("explicit workflow limits required")
    return {"schema":"workflow-resources/v1","scope":SCOPE,"limits":limits.receipt(),
            "boot_id":boot_identity(),"anchor_ns":time.monotonic_ns()}

def profile(row):
    return row["binding"].get("resource_profile")

def remaining_time(binding):
    try:
        if binding["boot_id"]!=boot_identity():
            return 0,"CLOCK_IDENTITY_CHANGED"
        now=time.monotonic_ns()
        anchor=binding["anchor_ns"]
        if type(anchor) is not int or anchor<0 or now<anchor:
            return 0,"CLOCK_INVALID"
        remaining=binding["limits"]["elapsed_ms"]-(now-anchor+999999)//1000000
        return max(0,remaining),None if remaining>0 else "RESOURCE_DEADLINE"
    except (OSError,ValueError,TypeError,KeyError):
        return 0,"CLOCK_INVALID"

def reservation(row,a):
    raw=a["receipt"]
    safe=json.loads(raw) if isinstance(raw,str) else raw
    rec=safe.get("resource_reservation") if isinstance(safe,dict) else None
    if (not isinstance(rec,dict) or set(rec)!={"attempt_id","binding_sha256","limits","verification_started","auxiliary"}
            or rec["attempt_id"]!=a["id"] or rec["binding_sha256"]!=row["binding_hash"]
            or type(rec["verification_started"]) is not bool or not isinstance(rec["auxiliary"],list)):
        raise ValueError("missing or invalid resource reservation")
    limits=ResourceLimits(**rec["limits"])
    if limits.receipt()!=rec["limits"] or limits.model_steps!=a["allowance"]:
        raise ValueError("resource reservation mismatch")
    for i,op in enumerate(rec["auxiliary"],1):
        if op!={"id":a["id"]+":verify:"+str(i),"kind":"VERIFIER_BATCH"}:
            raise ValueError("invalid auxiliary attribution")
    if rec["auxiliary"] and not rec["verification_started"]:
        raise ValueError("unstarted verification")
    return rec

def state(row,attempts):
    p=profile(row)
    if p is None: return None
    if p["schema"]!="workflow-resources/v1" or p["scope"]!=SCOPE:
        raise ValueError("unqualified resource profile")
    limits=WorkflowLimits(**p["limits"])
    if limits.receipt()!=p["limits"]:
        raise ValueError("profile mismatch")
    steps=tools=aux=0
    for a in attempts:
        r=reservation(row,a)
        steps+=r["limits"]["model_steps"]
        tools+=r["limits"]["tool_slots"]
        aux+=len(r["auxiliary"])
    if steps>limits.model_steps or tools>limits.tool_slots or aux>limits.auxiliary_batches:
        raise ValueError("resource ledger overcommitted")
    ms,clock_reason=remaining_time(p)
    remaining={"model_steps":limits.model_steps-steps,"tool_slots":limits.tool_slots-tools,
               "auxiliary_batches":limits.auxiliary_batches-aux,"elapsed_ms":ms}
    exhausted=clock_reason or next((code for key,code in (
        ("model_steps","MODEL_STEP_BUDGET_EXHAUSTED"),("tool_slots","TOOL_SLOT_BUDGET_EXHAUSTED"),
        ("auxiliary_batches","AUXILIARY_BUDGET_EXHAUSTED")) if remaining[key]==0),None)
    return {"scope":SCOPE,"limits":limits.receipt(),"reserved_model_steps":steps,
            "reserved_tool_slots":tools,"charged_auxiliary_batches":aux,
            "remaining":remaining,"stop_reason":exhausted,
            "reservation_policy":"CONSERVATIVE_NO_REFUND","child_dispatch":"DISABLED",
            "hard_provider_tokens":"UNQUALIFIED"}

def admit(row,attempts,aid,allowance):
    current=state(row,attempts)
    if current is None: return allowance,None
    if current["stop_reason"] is not None: raise ValueError(current["stop_reason"])
    left=current["remaining"]
    allowance=min(allowance,left["model_steps"])
    tools=min(left["tool_slots"],current["limits"]["max_tool_slots_per_attempt"],allowance*8)
    limits=ResourceLimits(allowance,tools,left["elapsed_ms"])
    return allowance,{"attempt_id":aid,"binding_sha256":row["binding_hash"],"limits":limits.receipt(),
                      "verification_started":False,"auxiliary":[]}

def validate_runtime(row,a,receipt):
    """Fixture-only, validate the actual controller's settled resource envelope.

    The existing request field models simulated provider admission in this
    fixture. It is not real inference usage. No refund of reserved steps/tools.
    """
    if profile(row) is None: return True
    r=reservation(row,a)
    c=receipt.get("execution_control")
    if not isinstance(c,dict): return False
    m=c.get("resource_profile")
    if not isinstance(m,dict) or m.get("limits")!=r["limits"]: return False
    steps=m.get("model_steps_admitted");slots=m.get("tool_slots_admitted");responses=m.get("response_admissions")
    return (receipt.get("resource_scope")==SCOPE and receipt.get("real_upstream_attempts")==0
            and type(receipt.get("real_upstream_attempts")) is int
            and type(steps) is int and 0<=steps<=r["limits"]["model_steps"]
            and type(slots) is int and 0<=slots<=min(r["limits"]["tool_slots"],steps*8)
            and type(responses) is int and 0<=responses<=steps
            and steps==c.get("attempts")==c.get("settled")==receipt.get("actual_upstream_attempts")
            and c.get("in_flight")==0 and c.get("stop_reason") is None
            and responses==c.get("accepted") and c.get("accepted")==steps
            and m.get("provider_hard_token_limit")=="UNQUALIFIED"
            and receipt.get("container_removed") is True)

def keep(row,a):
    return {"resource_reservation":reservation(row,a)} if profile(row) is not None else {}
