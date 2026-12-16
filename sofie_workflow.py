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

SCHEMA=3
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
       created TEXT NOT NULL, epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0))""",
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
       receipt TEXT, created TEXT NOT NULL, epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0),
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
            db.execute("PRAGMA user_version=3")
        elif version==2:
            # Preserve the intermediate development-branch schema; rewind epochs
            # must not silently change a previously versioned database contract.
            for table in ("ve_runs","ve_attempts"):
                columns={r[1] for r in db.execute("PRAGMA table_info("+table+")")}
                if "epoch" not in columns:
                    db.execute("ALTER TABLE "+table+" ADD COLUMN epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0)")
            db.execute("PRAGMA user_version=3")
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
            "initial_hashes":snapshot_payload(files)["hashes"],"scope":view["scope"],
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
        db.execute("INSERT INTO ve_runs(id,spec_id,binding,binding_hash,head,initial_head,budget,charged,status,created) VALUES(?,?,?,?,?,?,?,0,'READY',?)",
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
        prior=db.execute("SELECT status FROM ve_attempts WHERE run_id=? AND task_id=? AND head=? AND epoch=? ORDER BY rowid",
                         (rid,task_id,expected_head,row["epoch"])).fetchall()
        require(not prior or (len(prior)==1 and prior[0][0]=="FAILED"),
                "Only one repair after a settled observed failure is allowed.")
        aid=uuid.uuid4().hex
        db.execute("INSERT INTO ve_attempts(id,run_id,task_id,head,allowance,actual,status,receipt,created,epoch) VALUES(?,?,?,?,?,NULL,'RUNNING',NULL,?,?)",
                   (aid,rid,task_id,expected_head,allowance,now(),row["epoch"]))
        db.execute("UPDATE ve_runs SET charged=charged+?,status='RUNNING' WHERE id=?",(allowance,rid))
        event(db,rid,"RESERVED",aid)
        return {"attempt_id":aid,"allowance":allowance,"head":expected_head,"task_id":task_id}


def settled_usage(receipt,allowance):
    actual=receipt.get("actual_upstream_attempts")
    control=receipt.get("execution_control")
    if (type(actual) is int and 0<=actual<=allowance and isinstance(control,dict)
            and all(type(control.get(k)) is int for k in ("attempts","settled","in_flight"))
            and control["attempts"]==control["settled"]==actual and control["in_flight"]==0
            and receipt.get("container_removed") is True):
        return actual
    return None


def settle_failed(root,rid,aid,*,observed_fail,receipt,verification=None):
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
        actual=settled_usage(receipt,a["allowance"])
        settled=actual is not None
        status="FAILED" if observed_fail is True and settled else "RECOVERY_REQUIRED"
        # Store bounded numeric/status metadata only, no key, source or raw model output.
        safe={"observed_fail":observed_fail is True,"settled":settled,
              "actual":actual if settled else None,"verification":verification,
              "build_id":receipt.get("build_id"),"execution_control":receipt.get("execution_control"),
              "context_projection":receipt.get("context_projection")}
        refund=a["allowance"]-actual if settled else 0
        db.execute("UPDATE ve_attempts SET actual=?,status=?,receipt=? WHERE id=?",
                   (actual if settled else None,status,canonical(safe),aid))
        prior=db.execute("SELECT COUNT(*) FROM ve_attempts WHERE run_id=? AND task_id=? AND head=? AND epoch=?",
                         (rid,a["task_id"],a["head"],a["epoch"])).fetchone()[0]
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


def active_attempt(db,row,aid):
    a=db.execute("SELECT * FROM ve_attempts WHERE run_id=? AND id=?",(row["id"],aid)).fetchone()
    require(a is not None and a["status"]=="RUNNING" and row["status"]=="RUNNING"
            and a["head"]==row["head"] and a["epoch"]==row["epoch"],"Attempt no longer owns current head.")
    return dict(a)


def validate_candidate(root,row,a,receipt):
    """Accept only the actual native candidate tied to this attempt and scope."""
    from sofie_repository import candidate_source
    from sofie_runtime import assert_preserved
    b=row["binding"]
    task=next(t for t in b["tasks"] if t["id"]==a["task_id"])
    before=row["checkpoint"]["payload"]["files"]
    require(receipt.get("attempt_id")==a["id"] and receipt.get("model")==b["policy"]["model"]
            and receipt.get("max_requests")==a["allowance"]
            and receipt.get("context_policy")==b["policy"]["context_policy"]
            and receipt.get("write_files")==task["files"],"Candidate attempt/policy mismatch.")
    actual=settled_usage(receipt,a["allowance"])
    require(actual is not None and actual>0,"Incomplete live runtime settlement.")
    initial=snapshot_payload(before)["hashes"]
    after=candidate_source(root,receipt,b["scope"],row["spec_id"],initial)
    assert_preserved({k:v.encode() for k,v in after.items()},before,b["scope"],task["files"])
    return after


def complete(root,rid,aid,receipt,*,runner=None):
    """Run independent host oracle, then atomically promote or settle failure.

    Internal scheduler holds the exclusive spec lock throughout this operation.
    Optional observation transport is for deterministic tests, never CLI input.
    """
    from sofie_verifier import verify, identity, cases
    current=identity()
    with transaction(root) as db:
        row=run_row(db,rid)
        a=active_attempt(db,row,aid)
        view=assert_current(root,row,current)
        row["checkpoint"]=read_checkpoint(db,rid,row["head"])
    if receipt.get("status")!="CANDIDATE_READY":
        return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
    try:
        after=validate_candidate(root,row,a,receipt)
    except (ValueError,OSError,KeyError,TypeError):
        return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
    verified=set(row["checkpoint"]["evidence"]["verified_tasks"])|{a["task_id"]}
    ordered=[t for t in row["binding"]["order"] if t in verified]
    kwargs={} if runner is None else {"runner":runner}
    result=verify(after,row["binding"]["manifest"],view,ordered,**kwargs)
    if result["status"]!="PASS":
        return settle_failed(root,rid,aid,observed_fail=result["status"]=="FAIL"
                             and result.get("container_removed") is True,
                             receipt=receipt,verification=result)
    payload=snapshot_payload(after)
    # Defense in depth: ensure exactly the expected cumulative case set passed.
    expected={call["id"] for _,call in cases(row["binding"]["manifest"],view,ordered)}
    observed=[c["id"] for g in result["checks"] for c in g["cases"]]
    require(len(observed)==len(expected) and set(observed)==expected
            and all(g["status"]=="PASS" and all(c["status"]=="PASS" for c in g["cases"])
                    for g in result["checks"]),"Incomplete cumulative verification.")
    require(result["identity"]==current and result["container_removed"] is True
            and result["snapshot_sha256"]==digest(payload)
            and result["manifest_sha256"]==row["binding"]["manifest_sha256"]
            and result["spec_sha256"]==row["binding"]["spec_sha256"],"Verification binding mismatch.")
    evidence={"verified_tasks":ordered,"checks":result["checks"],"verification":result,
              "attempt_id":aid,"build_id":receipt["build_id"],"binding_hash":row["binding_hash"]}
    cid,record=checkpoint(row["head"],payload,evidence)
    with transaction(root) as db:
        latest=run_row(db,rid)
        active_attempt(db,latest,aid)
        assert_current(root,latest,identity())
        require(latest["binding_hash"]==row["binding_hash"] and latest["head"]==row["head"],
                "Workflow changed during verification.")
        actual=settled_usage(receipt,a["allowance"])
        require(actual is not None,"Attempt accounting became uncertain.")
        db.execute("INSERT INTO ve_checkpoints VALUES(?,?,?,?,?)",
                   (rid,cid,record["parent"],canonical(payload),canonical(evidence)))
        safe={"actual":actual,"build_id":receipt["build_id"],"checkpoint":cid,
              "execution_control":receipt.get("execution_control"),
              "context_projection":receipt.get("context_projection")}
        db.execute("UPDATE ve_attempts SET status='VERIFIED',actual=?,receipt=? WHERE id=?",
                   (actual,canonical(safe),aid))
        charged=latest["charged"]-a["allowance"]+actual
        status=("VERIFIED" if len(ordered)==len(latest["binding"]["order"]) else
                "READY" if charged<latest["budget"] else "BLOCKED")
        db.execute("UPDATE ve_runs SET head=?,charged=?,status=? WHERE id=?",(cid,charged,status,rid))
        event(db,rid,"PROMOTED",aid)
    return status


def checkpoints(root,rid):
    with transaction(root) as db:
        row=run_row(db,rid)
        items=[]
        for item in db.execute("SELECT id FROM ve_checkpoints WHERE run_id=? ORDER BY rowid",(rid,)):
            cid=item["id"]
            cp=read_checkpoint(db,rid,cid)
            items.append({"id":cid,"parent":cp["parent"],"head":cid==row["head"],
                          "verified_tasks":cp["evidence"]["verified_tasks"],"hashes":cp["payload"]["hashes"]})
        return items


def review(root,rid):
    from sofie_repository import review_diff
    from sofie_verifier import identity
    with transaction(root) as db:
        row=run_row(db,rid)
        assert_current(root,row,identity())
        initial=read_checkpoint(db,rid,row["initial_head"])
        head=read_checkpoint(db,rid,row["head"])
        diff=review_diff(initial["payload"]["files"],head["payload"]["files"])
        return {"run_id":rid,"head":row["head"],"status":row["status"],
                "verified_tasks":head["evidence"]["verified_tasks"],
                "diff":diff,"diff_sha256":hashlib.sha256(diff.encode()).hexdigest(),
                "project_modified":False}


def rewind(root,rid,target):
    """Private ancestor rewind, no host source writes, no budget refund.

    Caller holds spec session lock and obtains explicit operator approval.
    New epoch permits fresh work after explicit rewind, not automatic replay.
    """
    from sofie_verifier import identity
    with transaction(root) as db:
        row=run_row(db,rid)
        require(row["status"] not in ("RUNNING","RECOVERY_REQUIRED","STALE"),"Resolve active/uncertain or closed workflow first.")
        assert_current(root,row,identity())
        require(target!=row["head"],"Select an earlier checkpoint.")
        cursor=row["head"]
        seen=set()
        while cursor is not None and cursor!=target:
            require(cursor not in seen,"Checkpoint ancestry cycle.")
            seen.add(cursor)
            cursor=read_checkpoint(db,rid,cursor)["parent"]
        require(cursor==target and cursor is not None,"Checkpoint is not an ancestor of current head.")
        cp=read_checkpoint(db,rid,target)
        status="READY" if row["charged"]<row["budget"] else "BLOCKED"
        db.execute("UPDATE ve_runs SET head=?,status=?,epoch=epoch+1 WHERE id=?",(target,status,rid))
        event(db,rid,"REWIND")
        return {"run_id":rid,"head":target,"status":status,
                "verified_tasks":cp["evidence"]["verified_tasks"],
                "remaining":row["budget"]-row["charged"],"project_modified":False}


def mark_uncertain(root,rid,aid):
    """Persist unresolved intent when a scheduler operation is interrupted.

    Caller holds the spec lock. A committed promotion is never reversed here.
    """
    with transaction(root) as db:
        row=run_row(db,rid)
        a=db.execute("SELECT status FROM ve_attempts WHERE run_id=? AND id=?",(rid,aid)).fetchone()
        require(a is not None,"Unknown attempt.")
        if a["status"]=="RUNNING" and row["status"]=="RUNNING":
            db.execute("UPDATE ve_attempts SET status='RECOVERY_REQUIRED' WHERE id=?",(aid,))
            db.execute("UPDATE ve_runs SET status='RECOVERY_REQUIRED' WHERE id=?",(rid,))
            event(db,rid,"RECOVERY_REQUIRED",aid)


def abandon(root,rid):
    """Close an inactive workflow without refunds or deletion of evidence."""
    with transaction(root) as db:
        row=run_row(db,rid)
        require(row["status"] not in ("RUNNING","RECOVERY_REQUIRED"),
                "An unresolved operation cannot be abandoned.")
        db.execute("UPDATE ve_runs SET status='STALE' WHERE id=?",(rid,))
        event(db,rid,"ABANDONED")
        return {"run_id":rid,"status":"STALE","charged":row["charged"],
                "project_modified":False}
