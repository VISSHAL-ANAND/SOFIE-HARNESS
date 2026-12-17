"""M04.1: sanitized measurements derived from existing durable attempts.

This module has no transport, scheduler, quota authority or private state.
Report provider observations separately from estimates, and tool proposals
separately from actual native execution. Legacy receipts stay readable.
"""
import hashlib
import json
import math
import re

COUNTERS=("prompt_tokens","completion_tokens","total_tokens")
TOOLS=("read","edit","write","glob","grep","shell")
OUTCOMES=("accepted","response_rejected","transport_error")
REASONS={
    "REQUEST_BUDGET_EXHAUSTED":"BUDGET",
    "MODEL_STEP_BUDGET_EXHAUSTED":"BUDGET",
    "TOOL_SLOT_BUDGET_EXHAUSTED":"BUDGET",
    "RESOURCE_DEADLINE":"TIMEOUT",
    "RESOURCE_RESPONSE_INVALID":"POLICY",
    "AUXILIARY_BUDGET_EXHAUSTED":"BUDGET",
    "CLOCK_IDENTITY_CHANGED":"POLICY",
    "CLOCK_INVALID":"POLICY",
    "CONCURRENT_REQUEST_DENIED":"POLICY",
    "MATCHED_REQUEST_REJECTED":"POLICY",
    "MATCHED_TOOL_REJECTED":"POLICY",
    "REQUEST_INVALID":"POLICY",
    "ROUTE_BLOCKED":"POLICY",
    "SHELL_UNRESOLVED":"POLICY",
    "SHELL_INVALID_COMPLETION":"POLICY",
    "SHELL_DEADLINE":"TIMEOUT",
    "WORKER_TIMEOUT":"TIMEOUT",
    "DEADLINE":"TIMEOUT",
    "UPSTREAM_HTTP":"TRANSPORT",
    "UPSTREAM_TRANSPORT":"TRANSPORT",
    "REPEATED_UPSTREAM_FAILURE":"TRANSPORT",
    "MATCHED_RELAY_REJECTED":"RELAY_REJECTION",
    "RESPONSE_SIZE":"PROTOCOL",
    "SSE_MISSING_DONE":"PROTOCOL",
    "SSE_FRAME_JSON":"PROTOCOL",
    "RESPONSE_JSON":"PROTOCOL",
    "RESPONSE_SHAPE":"PROTOCOL",
    "MODEL_IDENTITY":"PROTOCOL",
    "TOOL_ARGUMENT_JSON":"PROTOCOL",
    "TOOL_PROTOCOL_OR_POLICY":"POLICY_OR_PROTOCOL",
    "RESPONSE_PROTOCOL":"PROTOCOL",
    "OUTPUT_LIMIT":"BUDGET",
    "CONTENT_FILTER":"POLICY",
    "CONTROLLER_STOPPED":"STOPPED",
    "CLEANUP_UNCONFIRMED":"CLEANUP",
    "SHRINK_CLEANUP_UNCONFIRMED":"CLEANUP",
    "INCOMPLETE_OR_INVALID_OBSERVATIONS":"VERIFICATION",
    "ISOLATION_OR_OBSERVATION_ERROR":"VERIFICATION",
}

def obj(x):
    return x if isinstance(x,dict) else {}

def count(x,limit=2**63-1):
    return x if type(x) is int and 0<=x<=limit else None

def duration(x):
    return round(x,2) if type(x) in (int,float) and 0<=x<=10**12 and math.isfinite(x) else None

def digest_value(x):
    return x if isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) else None

def enum(x,allowed,default="UNKNOWN"):
    return x if isinstance(x,str) and x in allowed else default

def reason(x):
    if x is None: return None
    return x if isinstance(x,str) and x in REASONS else "OTHER"

def category(code):
    return None if code is None else REASONS.get(code,"UNKNOWN")

def measurements(values,expected):
    known=sum(x for x in values if x is not None)
    observed=sum(x is not None for x in values)
    return {"known":known,"complete":known if expected is not None and expected==observed else None,
            "missing":expected-observed if expected is not None and expected>=observed else None,
            "observed":observed}

def request_rows(aid,control,allowance,actual):
    n=count(control.get("attempts"),allowance)
    settled=count(control.get("settled"),allowance)
    inflight=count(control.get("in_flight"),allowance)
    # Missing row inventory is a legacy/incomplete observation, not zero use.
    data=control.get("requests")
    if not isinstance(data,list):
        return [],"UNAVAILABLE"
    if (n is None or settled is None or inflight is None or settled+inflight!=n
            or len(data)!=settled or (actual is not None and n!=actual)):
        return [],"INVALID"
    rows=[];seen=set()
    for raw in data:
        if not isinstance(raw,dict): return [],"INVALID"
        i=count(raw.get("request"),n)
        if not i or i in seen: return [],"INVALID"
        seen.add(i)
        result=enum(raw.get("outcome"),OUTCOMES)
        if result=="UNKNOWN": return [],"INVALID"
        identity=raw.get("identity_matches") is True
        values=obj(raw.get("usage")) if identity else {}
        tools=raw.get("tool_names")
        names=[x for x in tools if isinstance(x,str) and x in TOOLS] if isinstance(tools,list) else []
        code=reason(raw.get("reason"))
        rows.append({"operation_id":aid+":request:"+str(i),"request":i,"outcome":result,
            "identity_matches":identity,"provider_usage":{k:count(values.get(k)) for k in COUNTERS},
            "elapsed_ms":duration(raw.get("elapsed_ms")),"http_status":count(raw.get("http_status"),599)
                if type(raw.get("http_status")) is int and raw["http_status"]>=100 else None,
            "error_code":code,"error_category":category(code),"proposed_tools":names,
            "unknown_tool_names":count(raw.get("unknown_tool_names"))})
    return sorted(rows,key=lambda x:x["request"]),"OBSERVED"

def verification_report(aid,result):
    result=obj(result)
    groups=result.get("checks")
    groups=groups if isinstance(groups,list) else []
    observed=[]
    shrink=0;shrink_observed=0;shrink_known=True
    for group in groups:
        if not isinstance(group,dict): continue
        rows=group.get("cases")
        if not isinstance(rows,list): rows=[group]
        observed.extend(enum(x.get("status"),("PASS","FAIL","UNKNOWN")) for x in rows if isinstance(x,dict))
        counter=obj(group.get("counterexample"))
        if counter:
            attempted=count(counter.get("attempted"))
            n=count(counter.get("observed"))
            if attempted is None or (attempted and n is None) or (n is not None and n>attempted):
                shrink_known=False
            shrink+=attempted or 0
            shrink_observed+=n or 0
    planned=count(result.get("case_count"))
    # Repository oracle uses command checks directly, without a case_count.
    if planned is None and result.get("status") in ("PASS","FAIL") and groups:
        planned=len(observed)
    code=reason(result.get("reason"))
    return {"operation_id":aid+":verification","status":enum(result.get("status"),("PASS","FAIL","UNKNOWN")),
        "receipt_present":bool(result),"elapsed_ms":duration(result.get("operation_elapsed_ms")),
        "scheduled_cases":planned,"observed_cases":len(observed) if result else None,
        "passed":observed.count("PASS") if result else None,"failed":observed.count("FAIL") if result else None,
        "unknown":observed.count("UNKNOWN") if result else None,
        "shrink_attempts":shrink if result and shrink_known else None,
        "shrink_observed":shrink_observed if result and shrink_known else None,
        "cleanup_confirmed":result.get("container_removed") if type(result.get("container_removed")) is bool else None,
        "manifest_sha256":digest_value(result.get("manifest_sha256")),
        "candidate_sha256":digest_value(result.get("candidate_sha256")),
        "snapshot_sha256":digest_value(result.get("snapshot_sha256")),
        "error_code":code,"error_category":category(code)}

def attempt_report(row,a,receipt,verification=None,actual=None):
    receipt=obj(receipt);control=obj(receipt.get("execution_control"))
    aid=a["id"];allowance=a["allowance"]
    actual=count(actual,allowance)
    rows,inventory=request_rows(aid,control,allowance,actual)
    usage={k:measurements([r["provider_usage"][k] for r in rows],actual) for k in COUNTERS}
    native=obj(receipt.get("native_summary"))
    code=reason(control.get("stop_reason") or receipt.get("worker_stop_reason"))
    binding=obj(row.get("binding"))
    # A workflow is a provider-accounted operation. Local verifier costs have
    # no model calls; other future auxiliary/child work is not invented.
    report={"schema":"operation-telemetry/v1","run_id":row["id"],"attempt_id":aid,
        "task_id":a["task_id"],"execution_scope":"OFFLINE_FIXTURE_ONLY" if "resource_profile" in binding else "STANDARD",
        "binding_sha256":digest_value(row.get("binding_hash")),
        "model":enum(obj(binding.get("policy")).get("model"),("sofie-code-0","sofie-think-0")),
        "request_budget":{"reserved":allowance,"settled_actual":actual},
        "request_inventory":inventory,"requests":rows,
        "provider_usage":{f"{field}_usage":{k:usage[k][field] for k in COUNTERS}
                          for field in ("known","complete","missing")},
        "request_elapsed_ms":measurements([r["elapsed_ms"] for r in rows],actual),
        "relay_elapsed_ms":duration(control.get("elapsed_ms")),
        "denied_requests":count(control.get("denied")),
        "error_code":code,"error_category":category(code),
        "tools":{"proposed":sum(len(r["proposed_tools"]) for r in rows) if inventory=="OBSERVED" else None,
                 "native_started":count(native.get("toolCalls")),
                 "native_failed":count(native.get("toolFailures")),
                 "blocked_fetches":count(native.get("blockedFetches"))},
        "verification":verification_report(aid,verification),
        "candidate_sha256":digest_value(receipt.get("candidate_sha256")),
        "token_estimates":None,"child_operations":"NOT_ENABLED"}
    return report

def report_hash(report):
    return hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def persist(row,a,receipt,verification,actual):
    report=attempt_report(row,a,receipt,verification,actual)
    return {"telemetry":report,"telemetry_sha256":report_hash(report)}

def read_attempt(row,a):
    receipt=obj(a.get("receipt"));stored=receipt.get("telemetry")
    try:
        if (isinstance(stored,dict) and stored.get("schema")=="operation-telemetry/v1"
                and stored.get("run_id")==row["id"] and stored.get("attempt_id")==a["id"]
                and stored.get("task_id")==a["task_id"]
                and stored.get("binding_sha256")==digest_value(row.get("binding_hash"))
                and stored.get("request_budget")=={"reserved":a["allowance"],"settled_actual":a["actual"]}
                and receipt.get("telemetry_sha256")==report_hash(stored)):
            return stored
    except (ValueError,TypeError,KeyError): pass
    # Older receipts may have relay rows but no native or verifier measurement.
    # Missing/invalid persisted report is never upgraded to a complete claim.
    return attempt_report(row,a,receipt,receipt.get("verification"),a["actual"])

def summarize(row):
    reports=[read_attempt(row,a) for a in row["attempts"]]
    actuals=[r["request_budget"]["settled_actual"] for r in reports]
    provider={}
    for field in COUNTERS:
        known=sum(r["provider_usage"]["known_usage"][field] for r in reports)
        complete=[r["provider_usage"]["complete_usage"][field] for r in reports]
        missing=[r["provider_usage"]["missing_usage"][field] for r in reports]
        provider[field]={"known":known,
            "complete":sum(complete) if all(x is not None for x in complete) else None,
            "missing":sum(missing) if all(x is not None for x in missing) else None}
    return {"schema":"workflow-telemetry/v1","run_id":row["id"],
        "budget":{"authorized_requests":row["budget"],"charged_requests":row["charged"],
                  "remaining_requests":row["remaining"],"known_settled_requests":sum(x for x in actuals if x is not None),
                  "complete_settled_requests":sum(actuals) if all(x is not None for x in actuals) else None},
        "provider_usage":provider,"attempts":reports,
        "token_estimates":None,"child_operations":"NOT_ENABLED",
        "resource_budget":row.get("resources"),
        "limits":{"workflow_request_count":"ENFORCED_BY_LEDGER",
                  "hard_provider_token_budget":"UNQUALIFIED",
                  "workflow_time_step_tool_budget":"NOT_YET_QUALIFIED"}}
