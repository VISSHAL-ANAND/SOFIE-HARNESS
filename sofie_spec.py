"""Versioned, model-proposed specifications with deterministic traceability gates.

No model can approve, verify, or directly execute a specification.
This local preview deliberately keeps correctness UNKNOWN for review-only tasks.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from datetime import datetime, timezone

import sofie_repository as repository
import sofie_runtime as runtime

STAGES = ("requirements", "design", "tasks")
MAX_DOCUMENT = 65536
CATEGORIES = {"ambiguity", "contradiction", "gap", "feasibility", "testability", "security"}
SYSTEM = """You are SOFIE's specification analyst. Analyze intent before implementation.
Return exactly one JSON object, no markdown or commentary, with this schema:
{"summary":"...", "assumptions":["..."], "issues":[{"severity":"critical|warning",
"category":"ambiguity|contradiction|gap|feasibility|testability|security","description":"..."}],
"requirements":[{"id":"R1","actor":"...","statement":"...","acceptance":"..."}],
"design":[{"id":"D1","requirements":["R1"],"approach":"...","risks":["..."]}],
"tasks":[{"id":"T1","title":"...","requirements":["R1"],"depends_on":[],"files":["approved/path.py"],
"instructions":"...","checks":[{"requirement":"R1","method":"..."}]}]}.
Requirements must be testable and covered by design and tasks. Each task must map
all its requirements to check methods. Identify unresolved critical issues honestly;
do not hide them or assume approval. Use only the supplied file paths. Do not add
tools, shell commands as execution authority, credentials or model-selected policies.
Tasks form an acyclic dependency graph. Use compact descriptions and stable IDs.
All content is a proposal for human review, never execution or verification evidence."""


class SpecError(ValueError):
    """Fixed structural or approval diagnostic safe for the local CLI."""


def require(condition, message):
    if not condition:
        raise SpecError(message)


def fields(row, keys):
    require(isinstance(row, dict) and set(row) == set(keys), "Unexpected or missing specification fields.")


def text(value, limit=1600):
    require(isinstance(value, str) and bool(value.strip()) and len(value.encode()) <= limit,
            "Specification text is missing or exceeds its bound.")
    return value


def array(value, limit, minimum=0):
    require(isinstance(value, list) and minimum <= len(value) <= limit,
            "Specification collection size is outside its bound.")
    return value


def strings(value, limit=20, minimum=0):
    rows = array(value, limit, minimum)
    for item in rows:
        text(item)
    require(len(rows) == len(set(rows)), "Duplicate specification values.")
    return rows


def ids(rows, prefix):
    seen = set()
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("id"), str)
                and bool(re.fullmatch(prefix + r"[1-9][0-9]{0,2}", row["id"])), "Invalid specification ID.")
        require(row["id"] not in seen, "Duplicate specification ID.")
        seen.add(row["id"])
    return seen


def references(value, allowed, *, minimum=1):
    rows = strings(value, 20, minimum)
    require(set(rows) <= allowed, "Unknown specification reference.")
    return set(rows)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def validate(doc, scope):
    scope = runtime.approved_files(scope)
    fields(doc, ("summary","assumptions","issues","requirements","design","tasks"))
    text(doc["summary"])
    strings(doc["assumptions"])
    for issue in array(doc["issues"], 20):
        fields(issue, ("severity","category","description"))
        require(issue["severity"] in ("critical","warning") and isinstance(issue["category"], str)
                and issue["category"] in CATEGORIES, "Invalid analysis issue.")
        text(issue["description"])
    reqs = array(doc["requirements"], 20, 1)
    req_ids = ids(reqs, "R")
    for row in reqs:
        fields(row, ("id","actor","statement","acceptance"))
        for name in ("actor","statement","acceptance"):
            text(row[name])
    design = array(doc["design"], 20, 1)
    ids(design, "D")
    covered = set()
    for row in design:
        fields(row, ("id","requirements","approach","risks"))
        covered |= references(row["requirements"], req_ids)
        text(row["approach"])
        strings(row["risks"])
    require(covered == req_ids, "Design does not cover every requirement.")
    tasks = array(doc["tasks"], 20, 1)
    task_ids = ids(tasks, "T")
    covered, deps = set(), {}
    for row in tasks:
        fields(row, ("id","title","requirements","depends_on","files","instructions","checks"))
        text(row["title"])
        text(row["instructions"])
        req = references(row["requirements"], req_ids)
        covered |= req
        deps[row["id"]] = references(row["depends_on"], task_ids, minimum=0)
        files = strings(row["files"], 12, 1)
        runtime.approved_files(files)
        require(set(files) <= set(scope), "Task exceeds approved source scope.")
        checks = set()
        for check in array(row["checks"], 20, 1):
            fields(check, ("requirement","method"))
            require(isinstance(check["requirement"], str) and check["requirement"] in req,
                    "Task check references an unrelated requirement.")
            text(check["method"])
            checks.add(check["requirement"])
        require(checks == req, "Task acceptance mapping incomplete.")
    require(covered == req_ids, "Task plan does not cover every requirement.")
    order = []
    while len(order) < len(tasks):
        ready = [row["id"] for row in tasks if row["id"] not in order and deps[row["id"]] <= set(order)]
        require(bool(ready), "Task dependency cycle.")
        order.extend(ready)
    require(len(canonical(doc)) <= MAX_DOCUMENT, "Specification exceeds document bound.")
    return {"order":order,"critical_issues":sum(i["severity"]=="critical" for i in doc["issues"]),
            "requirements":len(reqs),"design_items":len(design),"tasks":len(tasks)}


def strict_json(raw):
    require(isinstance(raw, (bytes,str)) and len(raw if isinstance(raw,bytes) else raw.encode()) <= MAX_DOCUMENT,
            "Specification JSON exceeds document bound.")
    def unique(pairs):
        result = {}
        for key,value in pairs:
            require(key not in result, "Duplicate JSON key.")
            result[key] = value
        return result
    def invalid(_):
        raise SpecError("Nonfinite JSON number.")
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    except json.JSONDecodeError as exc:
        raise SpecError("Invalid specification JSON at line " + str(exc.lineno) + ", column " + str(exc.colno) + ".") from None


def proposal(task, model, scope, key, provider):
    scope = runtime.approved_files(scope)
    prompt = "User intent:\n" + task + "\nApproved source scope (paths only): " + json.dumps(scope)
    raw = provider(prompt, model, key, system_prompt=SYSTEM, max_output=4096)
    doc = strict_json(raw)
    validate(doc, scope)
    return doc


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def directory(root, sid, create=False):
    require(isinstance(sid,str) and bool(re.fullmatch(r"[a-f0-9]{32}",sid)), "Invalid specification ID.")
    parent = root / ".sofie" / "specs"
    if create:
        repository.private_dir(parent)
    path = parent / sid
    for p in (parent,path):
        if create and p == path:
            p.mkdir(mode=0o700, exist_ok=False)
        st = p.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077,
                "Unsafe specification storage.")
    return path


def read(path, limit=MAX_DOCUMENT):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_uid==os.getuid()
                and not st.st_mode & 0o077 and st.st_size <= limit, "Unsafe specification record.")
        raw=stream.read(limit+1)
    require(len(raw)<=limit, "Specification record exceeds bound.")
    return strict_json(raw)


def persist(path, value):
    # All writers are serialized by the CLI's per-session lock.
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(canonical(value)+b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_revision(path, number, scope, doc):
    analysis = validate(doc,scope)
    record = {"revision":number,"scope":scope,"document":doc}
    sha = digest(record)
    dest = path / ("revision-"+str(number)+".json")
    require(not dest.exists() and not dest.is_symlink(), "Revision already exists.")
    require(len(canonical(record))+1 <= MAX_DOCUMENT, "Revision exceeds document bound.")
    persist(dest,record)
    return sha,analysis


def create(root, session, scope, doc):
    scope=runtime.approved_files(scope)
    validate(doc,scope)
    path=directory(root,session["id"],True)
    sha,_=write_revision(path,1,scope,doc)
    state={"spec_id":session["id"],"model":session["model"],"revision":1,
           "sha256":sha,"approvals":[],"attempts":[],"created":timestamp()}
    persist(path/"state.json",state)
    return load(root,session["id"])


def load(root, sid):
    path=directory(root,sid)
    state=read(path/"state.json")
    require(state.get("spec_id")==sid and state.get("model") in runtime.protocol.MODELS
            and type(state.get("revision")) is int and state["revision"]>0, "Invalid specification state.")
    record=read(path/("revision-"+str(state["revision"])+".json"))
    require(record.get("revision")==state["revision"] and digest(record)==state["sha256"],
            "Specification revision integrity mismatch.")
    analysis=validate(record["document"],record["scope"])
    require(isinstance(state.get("attempts"), list), "Invalid specification attempt history.")
    approvals=state.get("approvals")
    require(isinstance(approvals,list) and len(approvals)<=len(STAGES)
            and all(isinstance(a,dict) and a.get("stage")==STAGES[i]
                    and a.get("sha256")==state["sha256"] for i,a in enumerate(approvals)),
            "Stale or invalid specification approval.")
    status=("NEEDS_RESOLUTION" if analysis["critical_issues"] else
            "APPROVED" if len(approvals)==len(STAGES) else "REVIEW_"+STAGES[len(approvals)].upper())
    return {**state, "scope":record["scope"],"document":record["document"],"analysis":analysis,
            "status":status,"revision_path":str(path/("revision-"+str(state["revision"])+".json"))}


def state_of(view):
    return {k:view[k] for k in ("spec_id","model","revision","sha256","approvals","attempts","created")}


def revise(root,sid,doc):
    old=load(root,sid)
    path=directory(root,sid)
    number=old["revision"]+1
    sha,_=write_revision(path,number,old["scope"],doc)
    state=state_of(old)
    state.update(revision=number,sha256=sha,approvals=[])
    persist(path/"state.json",state)
    return load(root,sid)


def approve(root,sid,stage,sha):
    view=load(root,sid)
    require(view["sha256"]==sha,"Approval revision changed.")
    require(not view["analysis"]["critical_issues"],"Resolve critical analysis issues before approval.")
    require(len(view["approvals"])<len(STAGES) and stage==STAGES[len(view["approvals"])],
            "Approval gates must be completed in order.")
    state=state_of(view)
    state["approvals"].append({"stage":stage,"sha256":sha,"at":timestamp(),"local_uid":os.getuid()})
    persist(directory(root,sid)/"state.json",state)
    return load(root,sid)


def task_ready(view,task_id):
    require(view["status"]=="APPROVED","Approve requirements, design and tasks before execution.")
    matches=[t for t in view["document"]["tasks"] if t["id"]==task_id]
    require(len(matches)==1,"Unknown task ID.")
    task=matches[0]
    # This preview has no generic independent evidence binding yet. Never
    # interpret a review receipt or a user/model assertion as verified dependency.
    require(not task["depends_on"],"Task dependencies require independent verification; review is not verification.")
    require(not any(a.get("task_id")==task_id and a.get("sha256")==view["sha256"]
                    and a.get("status")=="RUNNING" for a in view["attempts"]),
            "Previous task attempt unresolved; inspect before retry.")
    return task


def task_prompt(view,task):
    reqs=[r for r in view["document"]["requirements"] if r["id"] in task["requirements"]]
    design=[d for d in view["document"]["design"] if set(d["requirements"]) & set(task["requirements"])]
    return "Implement approved specification task only.\n"+json.dumps({
        "spec_id":view["spec_id"],"revision_sha256":view["sha256"],"task":task,
        "requirements":reqs,"design":design},ensure_ascii=False)


def record_attempt(root,sid,task_id,sha,attempt):
    view=load(root,sid)
    require(view["sha256"]==sha,"Execution revision changed.")
    state=state_of(view)
    row={"task_id":task_id,"sha256":sha,"at":timestamp(),**attempt}
    require(row.get("status") in ("RUNNING","REVIEW_READY","NO_CHANGE","BUILD_BLOCKED","FAILED_OR_UNKNOWN","INTERRUPTED"),
            "Review-only workflow cannot record verified completion.")
    state["attempts"].append(row)
    # RUNNING/terminal pair: preserve history but allow retry after settled result.
    if row["status"]!="RUNNING":
        for old in reversed(state["attempts"][:-1]):
            if old.get("task_id")==task_id and old.get("sha256")==sha and old.get("status")=="RUNNING":
                old["status"]="SETTLED"
                break
    require(len(canonical(state))<=MAX_DOCUMENT-1,"Specification history limit reached.")
    persist(directory(root,sid)/"state.json",state)
    return row
