"""Verified execution V1: durable workflow foundation (W1).

No model calls or execution here. State changes occur in the existing project
database under BEGIN IMMEDIATE. Checkpoint bytes are small bounded JSON blobs
in the same transaction, not a second filesystem authority.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import uuid

SCHEMA=2
MAX_BUDGET=128
MAX_ATTEMPT=8
MAX_SNAPSHOT=65536
MAX_FILE=8192
DDL=(
    """CREATE TABLE ve_runs (
       id TEXT PRIMARY KEY, spec_id TEXT NOT NULL REFERENCES sessions(id),
       binding TEXT NOT NULL, binding_hash TEXT NOT NULL,
       head TEXT NOT NULL, initial_head TEXT NOT NULL,
       budget INTEGER NOT NULL CHECK(budget BETWEEN 1 AND 128),
       charged INTEGER NOT NULL DEFAULT 0 CHECK(charged>=0 AND charged<=budget),
       status TEXT NOT NULL CHECK(status IN ('READY','RUNNING','FAILED','BLOCKED','RECOVERY_REQUIRED','STALE','VERIFIED')),
       created TEXT NOT NULL)""",
    """CREATE UNIQUE INDEX ve_one_open_spec ON ve_runs(spec_id)
       WHERE status IN ('READY','RUNNING','RECOVERY_REQUIRED')""",
    """CREATE TABLE ve_checkpoints (
       run_id TEXT NOT NULL REFERENCES ve_runs(id), id TEXT NOT NULL,
       parent TEXT, payload TEXT NOT NULL, evidence TEXT NOT NULL,
       PRIMARY KEY(run_id,id),
       FOREIGN KEY(run_id,parent) REFERENCES ve_checkpoints(run_id,id))""",
    """CREATE TABLE ve_attempts (
       id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ve_runs(id),
       task_id TEXT NOT NULL, head TEXT NOT NULL,
       allowance INTEGER NOT NULL CHECK(allowance BETWEEN 1 AND 8),
       actual INTEGER CHECK(actual>=0 AND actual<=allowance),
       status TEXT NOT NULL CHECK(status IN ('RUNNING','FAILED','UNKNOWN','RECOVERY_REQUIRED','VERIFIED')),
       receipt TEXT, created TEXT NOT NULL,
       FOREIGN KEY(run_id,head) REFERENCES ve_checkpoints(run_id,id))""",
    """CREATE UNIQUE INDEX ve_one_active ON ve_attempts(run_id)
       WHERE status IN ('RUNNING','RECOVERY_REQUIRED')""",
    """CREATE TABLE ve_events (
       seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES ve_runs(id),
       attempt_id TEXT REFERENCES ve_attempts(id), kind TEXT NOT NULL, at TEXT NOT NULL)""",
)


class WorkflowError(ValueError):
    pass


def require(ok,message):
    if not ok:
        raise WorkflowError(message)


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def migrate(db):
    """Atomic, repeatable migration under an exclusive writer reservation.

    Caller must have no open transaction. Existing sessions are unchanged.
    """
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN IMMEDIATE")
    try:
        version=db.execute("PRAGMA user_version").fetchone()[0]
        if version==1:
            for statement in DDL:
                db.execute(statement)
            db.execute("PRAGMA user_version=2")
        elif version!=SCHEMA:
            raise WorkflowError("Unsupported project state schema.")
        db.commit()
    except BaseException:
        db.rollback()
        raise


@contextmanager
def transaction(root):
    # Import lazily: sofie.database also uses our migration.
    from sofie import ensure_private
    path=root/".sofie"/"state.sqlite3"
    ensure_private(root/".sofie",True)
    ensure_private(path)
    db=sqlite3.connect(path,timeout=5)
    db.row_factory=sqlite3.Row
    try:
        migrate(db)
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
    finally:
        db.close()


def snapshot_payload(files):
    from sofie_runtime import approved_files
    require(isinstance(files,dict),"Invalid snapshot.")
    approved_files(list(files))
    require(all(isinstance(v,str) and "\0" not in v and len(v.encode())<=MAX_FILE
                for v in files.values()),"Invalid source bytes.")
    require(sum(len(v.encode()) for v in files.values())<=MAX_SNAPSHOT,"Snapshot exceeds bound.")
    return {"files":files,"hashes":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in files.items()}}


def binding_for(view,manifest,files,policy,identity):
    """Bind approved input revisions and task graph; no secrets in binding."""
    require(view.get("status")=="APPROVED","Specification approval required.")
    require(view.get("model")==policy.get("model"),"Model pin mismatch.")
    require(policy.get("external_fallback") is False,"External fallback prohibited.")
    require(set(files)==set(view["scope"]),"Snapshot must cover exact approved scope.")
    return {"schema":1,"spec_id":view["spec_id"],"spec_sha256":view["sha256"],
            "approval_sha256":digest(view["approvals"]),"manifest_sha256":digest(manifest),
            "manifest":manifest,
            "initial_hashes":snapshot_payload(files)["hashes"],
            "policy":policy,"environment":identity,
            "tasks":view["document"]["tasks"],"order":view["analysis"]["order"]}


def checkpoint(parent,payload,evidence):
    record={"parent":parent,"payload":payload,"evidence":evidence}
    return digest(record),record


def event(db,rid,kind,aid=None):
    db.execute("INSERT INTO ve_events(run_id,attempt_id,kind,at) VALUES(?,?,?,?)",
               (rid,aid,kind,now()))


def run_row(db,rid):
    row=db.execute("SELECT * FROM ve_runs WHERE id=?",(rid,)).fetchone()
    require(row is not None,"Unknown workflow.")
    row=dict(row)
    row["binding"]=json.loads(row["binding"])
    require(digest(row["binding"])==row["binding_hash"],"Workflow binding integrity mismatch.")
    return row


def read_checkpoint(db,rid,cid):
    row=db.execute("SELECT * FROM ve_checkpoints WHERE run_id=? AND id=?",(rid,cid)).fetchone()
    require(row is not None,"Missing checkpoint.")
    record={"parent":row["parent"],"payload":json.loads(row["payload"]),"evidence":json.loads(row["evidence"])}
    require(digest(record)==cid,"Checkpoint integrity mismatch.")
    require(snapshot_payload(record["payload"]["files"])==record["payload"],"Snapshot integrity mismatch.")
    return record


def create(root,view,manifest,files,policy,identity,budget):
    """Internal admission; caller holds the spec session lock and approves the manifest."""
    from sofie_spec import load
    from sofie_repository import snapshot
    from sofie_engine import ExecutionPolicy
    from sofie_verifier import validate_manifest, identity as current_identity
    require(type(budget) is int and 1<=budget<=MAX_BUDGET,"Invalid workflow request budget.")
    current=load(root,view["spec_id"])
    require(current["sha256"]==view["sha256"] and current["approvals"]==view["approvals"]
            and current["status"]=="APPROVED","Specification changed before admission.")
    require(policy==ExecutionPolicy(current["model"],policy.get("context_policy")).receipt(),
            "Invalid execution policy binding.")
    require(snapshot(root,current["scope"])==files,"Source changed before admission.")
    validate_manifest(manifest,current)
    require(identity==current_identity(),"Execution environment identity mismatch.")
    binding=binding_for(current,manifest,files,policy,identity)
    payload=snapshot_payload(files)
    initial,record=checkpoint(None,payload,{"verified_tasks":[],"checks":[]})
    rid=uuid.uuid4().hex
    with transaction(root) as db:
        require(db.execute("SELECT 1 FROM ve_runs WHERE spec_id=? AND status IN ('READY','RUNNING','RECOVERY_REQUIRED')",
                           (view["spec_id"],)).fetchone() is None,
                "An open workflow already owns this specification.")
        db.execute("INSERT INTO ve_runs VALUES(?,?,?,?,?,?,?,0,'READY',?)",
                   (rid,view["spec_id"],canonical(binding),digest(binding),initial,initial,budget,now()))
        db.execute("INSERT INTO ve_checkpoints VALUES(?,?,?,?,?)",
                   (rid,initial,None,canonical(record["payload"]),canonical(record["evidence"])))
        event(db,rid,"CREATED")
    return rid


def inspect(root,rid):
    with transaction(root) as db:
        row=run_row(db,rid)
        cp=read_checkpoint(db,rid,row["head"])
        attempts=[dict(r) for r in db.execute("SELECT * FROM ve_attempts WHERE run_id=? ORDER BY rowid",(rid,))]
        for item in attempts:
            item["receipt"]=json.loads(item["receipt"]) if item["receipt"] else None
        row.update(remaining=row["budget"]-row["charged"],checkpoint=cp,attempts=attempts)
        return row


def assert_current(root,row,identity):
    from sofie_verifier import validate_manifest, identity as current_identity
    from sofie_spec import load
    from sofie_repository import snapshot
    binding=row["binding"]
    view=load(root,row["spec_id"])
    require(view["status"]=="APPROVED" and view["sha256"]==binding["spec_sha256"]
            and digest(view["approvals"])==binding["approval_sha256"],"Stale specification approval.")
    require(snapshot_payload(snapshot(root,view["scope"]))["hashes"]==binding["initial_hashes"],
            "Working tree changed; workflow is stale.")
    require(identity==binding["environment"] and identity==current_identity(),"Execution environment changed.")
    require(digest(binding["manifest"])==binding["manifest_sha256"],"Manifest integrity mismatch.")
    validate_manifest(binding["manifest"],view)
    return view


def reserve(root,rid,task_id,expected_head,identity,limit=MAX_ATTEMPT):
    require(type(limit) is int and 1<=limit<=MAX_ATTEMPT,"Invalid attempt limit.")
    with transaction(root) as db:
        row=run_row(db,rid)
        require(row["status"]=="READY" and row["head"]==expected_head,"Workflow not ready at expected head.")
        assert_current(root,row,identity)
        cp=read_checkpoint(db,rid,row["head"])
        verified=set(cp["evidence"]["verified_tasks"])
        tasks={t["id"]:t for t in row["binding"]["tasks"]}
        ready=[tid for tid in row["binding"]["order"] if tid not in verified
               and set(tasks[tid]["depends_on"])<=verified]
        require(bool(ready) and task_id==ready[0],"Task is not next in approved dependency order.")
        allowance=min(limit,row["budget"]-row["charged"])
        require(allowance>0,"Workflow request budget exhausted.")
        prior=db.execute("SELECT status FROM ve_attempts WHERE run_id=? AND task_id=? AND head=? ORDER BY rowid",
                         (rid,task_id,expected_head)).fetchall()
        require(not prior or (len(prior)==1 and prior[0][0]=="FAILED"),
                "Only one repair after a settled observed failure is allowed.")
        aid=uuid.uuid4().hex
        db.execute("INSERT INTO ve_attempts VALUES(?,?,?,?,?,NULL,'RUNNING',NULL,?)",
                   (aid,rid,task_id,expected_head,allowance,now()))
        db.execute("UPDATE ve_runs SET charged=charged+?,status='RUNNING' WHERE id=?",(allowance,rid))
        event(db,rid,"RESERVED",aid)
        return {"attempt_id":aid,"allowance":allowance,"head":expected_head,"task_id":task_id}


def settle_failed(root,rid,aid,*,observed_fail,receipt):
    """Settle only a non-promoted attempt. No VERIFIED transition in W1.

    Refund unused requests only with complete trusted runtime accounting and
    confirmed cleanup. Ambiguous evidence conservatively retains reservation.
    """
    with transaction(root) as db:
        row=run_row(db,rid)
        a=db.execute("SELECT * FROM ve_attempts WHERE run_id=? AND id=?",(rid,aid)).fetchone()
        require(a is not None and a["status"]=="RUNNING" and row["status"]=="RUNNING"
                and row["head"]==a["head"],"Attempt no longer owns current head.")
        require(isinstance(receipt,dict),"Invalid receipt.")
        actual=receipt.get("actual_upstream_attempts")
        control=receipt.get("execution_control")
        settled=(type(actual) is int and 0<=actual<=a["allowance"]
                 and isinstance(control,dict) and all(type(control.get(k)) is int for k in ("attempts","settled","in_flight"))
                 and control.get("attempts")==actual and control.get("settled")==actual and control.get("in_flight")==0
                 and receipt.get("container_removed") is True)
        status="FAILED" if observed_fail is True and settled else "RECOVERY_REQUIRED"
        # Store bounded numeric/status metadata only, no key, source or raw model output.
        safe={"observed_fail":observed_fail is True,"settled":settled,
              "actual":actual if settled else None}
        refund=a["allowance"]-actual if settled else 0
        db.execute("UPDATE ve_attempts SET actual=?,status=?,receipt=? WHERE id=?",
                   (actual if settled else None,status,canonical(safe),aid))
        prior=db.execute("SELECT COUNT(*) FROM ve_attempts WHERE run_id=? AND task_id=? AND head=?",
                         (rid,a["task_id"],a["head"])).fetchone()[0]
        next_state=("READY" if status=="FAILED" and prior==1 and row["charged"]-refund<row["budget"]
                    else "FAILED" if status=="FAILED" else "RECOVERY_REQUIRED")
        db.execute("UPDATE ve_runs SET charged=charged-?,status=? WHERE id=?",(refund,next_state,rid))
        event(db,rid,status,aid)
        return next_state


def recover_inactive(root,rid):
    """Acquire exclusive spec session lock before reconciling an inactive run.

    No silent replay or refund. The crashed attempt remains charged and blocked.
    """
    from sofie import session_lock
    with transaction(root) as db:
        sid=run_row(db,rid)["spec_id"]
    with session_lock(root,sid):
        with transaction(root) as db:
            row=run_row(db,rid)
            if row["status"]!="RUNNING":
                return row["status"]
            a=db.execute("SELECT id FROM ve_attempts WHERE run_id=? AND status='RUNNING'",(rid,)).fetchone()
            require(a is not None,"Running workflow has no active attempt.")
            db.execute("UPDATE ve_attempts SET status='RECOVERY_REQUIRED' WHERE id=?",(a["id"],))
            db.execute("UPDATE ve_runs SET status='RECOVERY_REQUIRED' WHERE id=?",(rid,))
            event(db,rid,"RECOVERY_REQUIRED",a["id"])
            return "RECOVERY_REQUIRED"
