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
import time
import uuid

import sofie_telemetry as telemetry
import sofie_resource_budget as resources

SCHEMA=4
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
        elif version not in (3,SCHEMA):
            raise WorkflowError("Unsupported project state schema.")
        if version in (1,2,3):
            db.execute("ALTER TABLE ve_runs ADD COLUMN artifact_schema TEXT NOT NULL DEFAULT 'bounded/v1' CHECK(artifact_schema IN ('bounded/v1','repository/v1'))")
            db.execute("PRAGMA user_version=4")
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


def binding_for(view,manifest,files,policy,identity,*,repository=False):
    """Bind approved input revisions and task graph; no secrets in binding."""
    require(view.get("status")=="APPROVED","Specification approval required.")
    require(view.get("model")==policy.get("model"),"Model pin mismatch.")
    require(policy.get("external_fallback") is False,"External fallback prohibited.")
    require(set(files)==set(view["scope"]),"Snapshot must cover exact approved scope.")
    return {"schema":1,"spec_id":view["spec_id"],"spec_sha256":view["sha256"],
            "approval_sha256":digest(view["approvals"]),"manifest_sha256":digest(manifest),
            "manifest":manifest,
            "initial_hashes":({k:hashlib.sha256(v.encode()).hexdigest() for k,v in files.items()}
                              if repository else snapshot_payload(files)["hashes"]),"scope":view["scope"],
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
    if record["payload"].get("schema")=="repository-checkpoint/v1":
        from pathlib import Path
        path=db.execute("PRAGMA database_list").fetchone()[2]
        repository_files(Path(path).parent.parent,record["payload"])
    else:
        require(snapshot_payload(record["payload"]["files"])==record["payload"],"Snapshot integrity mismatch.")
    return record


def create(root,view,manifest,files,policy,identity,budget,*,repository_base=None,resource_limits=None):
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
    require(snapshot(root,current["scope"],repository=repository_base is not None)==files,"Source changed before admission.")
    if repository_base is None:
        validate_manifest(manifest,current)
    else:
        validate_repository_mapping(manifest,current)
    require(identity==current_identity(),"Execution environment identity mismatch.")
    binding=binding_for(current,manifest,files,policy,identity,repository=repository_base is not None)
    if resource_limits is not None:
        require(repository_base is None,"Repository resource profile not yet qualified.")
        binding["resource_profile"]=resources.bind(resource_limits)
    payload=snapshot_payload(files) if repository_base is None else None
    if repository_base is not None:
        import sofie_artifacts as artifacts
        import sofie_git_snapshot as snap
        snap.validate_snapshot(repository_base)
        require(snap.resolve_head(root)==repository_base.commit,"Repository HEAD changed before admission.")
        entries={e.path:e.data for e in repository_base.entries}
        require(all(entries.get(k)==v.encode() for k,v in files.items()),"Approved files differ from committed source.")
        parent=root/".sofie"/"artifacts"
        parent.mkdir(mode=0o700,exist_ok=True)
        artifacts.publish(repository_base,parent,repository_base.digest())
        binding["repository"]={"base_manifest_sha256":repository_base.digest(),"commit":repository_base.commit}
        payload={"schema":"repository-checkpoint/v1","base_manifest_sha256":repository_base.digest(),
                 "candidate_sha256":None}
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
        if repository_base is not None:
            db.execute("UPDATE ve_runs SET artifact_schema='repository/v1' WHERE id=?",(rid,))
        event(db,rid,"CREATED")
    return rid


def inspect(root,rid):
    with transaction(root) as db:
        row=run_row(db,rid)
        cp=read_checkpoint(db,rid,row["head"])
        attempts=[dict(r) for r in db.execute("SELECT * FROM ve_attempts WHERE run_id=? ORDER BY rowid",(rid,))]
        for item in attempts:
            item["receipt"]=json.loads(item["receipt"]) if item["receipt"] else None
        row.update(remaining=row["budget"]-row["charged"],checkpoint=cp,attempts=attempts,
                   resources=resources.state(row,attempts))
        return row


def assert_current(root,row,identity):
    from sofie_verifier import validate_manifest, identity as current_identity
    from sofie_spec import load
    from sofie_repository import snapshot
    binding=row["binding"]
    view=load(root,row["spec_id"])
    require(view["status"]=="APPROVED" and view["sha256"]==binding["spec_sha256"]
            and digest(view["approvals"])==binding["approval_sha256"],"Stale specification approval.")
    current_files=snapshot(root,view["scope"],repository="repository" in binding)
    require({k:hashlib.sha256(v.encode()).hexdigest() for k,v in current_files.items()}==binding["initial_hashes"],
            "Working tree changed; workflow is stale.")
    require(identity==binding["environment"] and identity==current_identity(),"Execution environment changed.")
    require(digest(binding["manifest"])==binding["manifest_sha256"],"Manifest integrity mismatch.")
    if "repository" in binding:
        import sofie_git_snapshot as snap
        require(snap.resolve_head(root)==binding["repository"]["commit"],"Repository HEAD changed.")
        validate_repository_mapping(binding["manifest"],view)
    else:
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
        allowance,resource=resources.admit(row,resource_attempts(db,rid),aid,allowance)
        initial_receipt=canonical({"resource_reservation":resource}) if resource is not None else None
        db.execute("INSERT INTO ve_attempts(id,run_id,task_id,head,allowance,actual,status,receipt,created,epoch) VALUES(?,?,?,?,?,NULL,'RUNNING',?,?,?)",
                   (aid,rid,task_id,expected_head,allowance,initial_receipt,now(),row["epoch"]))
        db.execute("UPDATE ve_runs SET charged=charged+?,status='RUNNING' WHERE id=?",(allowance,rid))
        event(db,rid,"RESERVED",aid)
        return {"attempt_id":aid,"allowance":allowance,"head":expected_head,"task_id":task_id,
                **({"resource_limits":resource["limits"]} if resource is not None else {})}


def resource_attempts(db,rid):
    return [dict(a) for a in db.execute("SELECT * FROM ve_attempts WHERE run_id=? ORDER BY rowid",(rid,))]


def block_exhausted_resources(root,rid):
    with transaction(root) as db:
        row=run_row(db,rid)
        if row["status"]!="READY" or resources.profile(row) is None: return False
        state=resources.state(row,resource_attempts(db,rid))
        if state["stop_reason"] is None: return False
        db.execute("UPDATE ve_runs SET status='BLOCKED' WHERE id=?",(rid,))
        event(db,rid,state["stop_reason"])
        return True


def begin_resource_verification(root,rid,aid,receipt):
    with transaction(root) as db:
        row=run_row(db,rid);a=active_attempt(db,row,aid)
        r=resources.reservation(row,a)
        require(resources.validate_runtime(row,a,receipt),"Unsettled resource-controlled runtime.")
        require(resources.remaining_time(resources.profile(row))[0]>0,"Resource deadline.")
        require(not r["verification_started"],"Verification already started; no replay.")
        r["verification_started"]=True
        db.execute("UPDATE ve_attempts SET receipt=? WHERE id=?",(canonical({"resource_reservation":r}),aid))
        event(db,rid,"RESOURCE_VERIFICATION_STARTED",aid)


def resource_observer(root,rid,aid,runner):
    def observe(files,calls):
        # Charge every actual batch, including bounded shrinking, before dispatch.
        with transaction(root) as db:
            row=run_row(db,rid);a=active_attempt(db,row,aid)
            r=resources.reservation(row,a)
            state=resources.state(row,resource_attempts(db,rid))
            require(r["verification_started"] and state["remaining"]["elapsed_ms"]>0
                    and state["remaining"]["auxiliary_batches"]>0,"Auxiliary resource exhausted.")
            r["auxiliary"].append({"id":aid+":verify:"+str(len(r["auxiliary"])+1),"kind":"VERIFIER_BATCH"})
            db.execute("UPDATE ve_attempts SET receipt=? WHERE id=?",(canonical({"resource_reservation":r}),aid))
            event(db,rid,"AUXILIARY_RESERVED",aid)
        return runner(files,calls)
    return observe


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
        if resources.profile(row) is not None and not resources.validate_runtime(row,a,receipt):
            actual=None
        settled=actual is not None
        status="FAILED" if observed_fail is True and settled else "RECOVERY_REQUIRED"
        # Store bounded numeric/status metadata only, no key, source or raw model output.
        safe={"observed_fail":observed_fail is True,"settled":settled,
              "actual":actual if settled else None,"verification":verification,
              "build_id":receipt.get("build_id"),"execution_control":receipt.get("execution_control"),
              "context_projection":receipt.get("context_projection"),
              **telemetry.persist(row,a,receipt,verification,actual),
              **resources.keep(row,a)}
        refund=a["allowance"]-actual if settled else 0
        db.execute("UPDATE ve_attempts SET actual=?,status=?,receipt=? WHERE id=?",
                   (actual if settled else None,status,canonical(safe),aid))
        prior=db.execute("SELECT COUNT(*) FROM ve_attempts WHERE run_id=? AND task_id=? AND head=? AND epoch=?",
                         (rid,a["task_id"],a["head"],a["epoch"])).fetchone()[0]
        next_state=("READY" if status=="FAILED" and prior==1 and row["charged"]-refund<row["budget"]
                    else "FAILED" if status=="FAILED" else "RECOVERY_REQUIRED")
        if next_state=="READY" and resources.profile(row) is not None and resources.state(row,resource_attempts(db,rid))["stop_reason"]:
            next_state="BLOCKED"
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
    if "repository" in row["binding"]:
        return complete_repository(root,row,a,receipt,view)
    if receipt.get("status")!="CANDIDATE_READY":
        return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
    try:
        after=validate_candidate(root,row,a,receipt)
    except (ValueError,OSError,KeyError,TypeError):
        return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
    verified=set(row["checkpoint"]["evidence"]["verified_tasks"])|{a["task_id"]}
    ordered=[t for t in row["binding"]["order"] if t in verified]
    if resources.profile(row) is not None:
        # Resource-controlled workflows cannot invoke the production verifier yet.
        require(runner is not None,"Resource workflow is offline-fixture only.")
        try:
            begin_resource_verification(root,rid,aid,receipt)
        except (ValueError,OSError,KeyError,TypeError):
            return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
        runner=resource_observer(root,rid,aid,runner)
    kwargs={} if runner is None else {"runner":runner}
    started=time.monotonic()
    result=verify(after,row["binding"]["manifest"],view,ordered,**kwargs)
    result["operation_elapsed_ms"]=round((time.monotonic()-started)*1000,2)
    if resources.profile(row) is not None and resources.remaining_time(resources.profile(row))[0]<=0:
        result.update(status="UNKNOWN",reason="RESOURCE_DEADLINE")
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
        latest_attempt=active_attempt(db,latest,aid)
        assert_current(root,latest,identity())
        require(latest["binding_hash"]==row["binding_hash"] and latest["head"]==row["head"],
                "Workflow changed during verification.")
        actual=settled_usage(receipt,a["allowance"])
        require(actual is not None,"Attempt accounting became uncertain.")
        if resources.profile(latest) is not None:
            require(resources.remaining_time(resources.profile(latest))[0]>0 and
                    resources.validate_runtime(latest,latest_attempt,receipt),"Resource evidence became uncertain.")
        db.execute("INSERT INTO ve_checkpoints VALUES(?,?,?,?,?)",
                   (rid,cid,record["parent"],canonical(payload),canonical(evidence)))
        safe={"actual":actual,"build_id":receipt["build_id"],"checkpoint":cid,
              "execution_control":receipt.get("execution_control"),
              "context_projection":receipt.get("context_projection"),
              **telemetry.persist(row,a,receipt,result,actual),
              **resources.keep(latest,latest_attempt)}
        db.execute("UPDATE ve_attempts SET status='VERIFIED',actual=?,receipt=? WHERE id=?",
                   (actual,canonical(safe),aid))
        charged=latest["charged"]-a["allowance"]+actual
        status=("VERIFIED" if len(ordered)==len(latest["binding"]["order"]) else
                "READY" if charged<latest["budget"] else "BLOCKED")
        if status=="READY" and resources.profile(latest) is not None and resources.state(latest,resource_attempts(db,rid))["stop_reason"]:
            status="BLOCKED"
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
                          "verified_tasks":cp["evidence"]["verified_tasks"],"hashes":checkpoint_hashes(root,cp["payload"])})
        return items


def review(root,rid):
    from sofie_repository import review_diff
    from sofie_verifier import identity
    with transaction(root) as db:
        row=run_row(db,rid)
        assert_current(root,row,identity())
        initial=read_checkpoint(db,rid,row["initial_head"])
        head=read_checkpoint(db,rid,row["head"])
        if "repository" in row["binding"]:
            import sofie_candidate as candidate
            import sofie_artifacts as artifacts
            payload=head["payload"]
            base=artifacts.load(root/".sofie"/"artifacts",payload["base_manifest_sha256"])
            diff=(candidate.load(root/".sofie"/"artifacts",base,payload["candidate_sha256"])[2].decode()
                  if payload["candidate_sha256"] else "")
        else:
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
        if status=="READY" and resources.profile(row) is not None and resources.state(row,resource_attempts(db,rid))["stop_reason"]:
            status="BLOCKED"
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



def validate_repository_mapping(manifest,view):
    from sofie_verifier import validate_repository_evaluator
    require(type(manifest) is dict and set(manifest)=={"schema","tasks"}
            and manifest["schema"]=="repository-workflow-evaluator/v1", "Invalid repository evaluator mapping.")
    tasks={t["id"]:t for t in view["document"]["tasks"]}
    require(type(manifest["tasks"]) is dict and set(manifest["tasks"])==set(tasks),
            "Missing cumulative repository task acceptance.")
    seen=set()
    deadline=0
    for tid,m in manifest["tasks"].items():
        require(type(m) is dict and set(m)=={"requirements","evaluator"}
                and m["requirements"]==tasks[tid]["requirements"],"Missing repository requirement mapping.")
        for c in validate_repository_evaluator(m["evaluator"]):
            require(c["id"] not in seen,"Duplicate cumulative repository check.")
            seen.add(c["id"])
            deadline+=c["timeout"]
    require(len(seen)<=16 and deadline<=20,"Cumulative repository evaluator exceeds bound.")


def repository_files(root,payload):
    import sofie_artifacts as artifacts
    import sofie_candidate as candidate
    require(type(payload) is dict and set(payload)=={"schema","base_manifest_sha256","candidate_sha256"}
            and payload["schema"]=="repository-checkpoint/v1","Invalid repository checkpoint.")
    parent=root/".sofie"/"artifacts"
    base=artifacts.load(parent,payload["base_manifest_sha256"])
    if payload["candidate_sha256"] is None:
        return {e.path:e.data for e in base.entries}
    return candidate.load(parent,base,payload["candidate_sha256"])[1]


def checkpoint_hashes(root,payload):
    if payload.get("schema")=="repository-checkpoint/v1":
        return {k:hashlib.sha256(v).hexdigest() for k,v in repository_files(root,payload).items()}
    return payload["hashes"]


def complete_repository(root,row,a,receipt,view):
    """Same ledger, reservations and atomic head switch; artifacts precede SQL.

    Internal offline admission only until the general native shell supervisor is
    qualified. Expected evaluator inputs never enter the builder transport.
    """
    import sofie_artifacts as artifacts
    import sofie_candidate as candidate
    import sofie_verifier as verifier
    rid,aid=row["id"],a["id"]
    task=next(t for t in row["binding"]["tasks"] if t["id"]==a["task_id"])
    parent=root/".sofie"/"artifacts"
    try:
        require(receipt.get("status")=="REPOSITORY_CANDIDATE_READY"
                and receipt.get("attempt_id")==aid and receipt.get("max_requests")==a["allowance"]
                and settled_usage(receipt,a["allowance"]) is not None,"Unsettled repository attempt.")
        base=artifacts.load(parent,row["binding"]["repository"]["base_manifest_sha256"])
        doc,after,_=candidate.load(parent,base,receipt["candidate_sha256"])
        from sofie_repository_controls import IMAGE
        require(doc["attempt_id"]==aid and doc["image_id"]==IMAGE
                and receipt.get("image_id")==IMAGE and doc["worker_id"]==receipt.get("worker_id"),
                "Repository candidate attempt mismatch.")
        before=repository_files(root,row["checkpoint"]["payload"])
        require(set(before)==set(after) and all(after[k]==v or k in task["files"] for k,v in before.items()),
                "Repository candidate changed files outside current task.")
        verified=set(row["checkpoint"]["evidence"]["verified_tasks"])|{a["task_id"]}
        ordered=[tid for tid in row["binding"]["order"] if tid in verified]
        mappings=row["binding"]["manifest"]["tasks"]
        evaluator={"schema":"repository-evaluator/v1","image_id":verifier.PROJECT_IMAGE,
            "commands":[c for tid in ordered for c in mappings[tid]["evaluator"]["commands"]]}
        started=time.monotonic()
        result=verifier.repository_verify(parent,base,receipt["candidate_sha256"],evaluator)
        result["operation_elapsed_ms"]=round((time.monotonic()-started)*1000,2)
    except (ValueError,OSError,KeyError,TypeError):
        return settle_failed(root,rid,aid,observed_fail=False,receipt=receipt)
    if result["status"]!="PASS":
        return settle_failed(root,rid,aid,observed_fail=result["status"]=="FAIL"
                             and result["container_removed"] is True,receipt=receipt,verification=result)
    require(result["container_removed"] is True and result["candidate_sha256"]==receipt["candidate_sha256"]
            and result["manifest_sha256"]==digest(evaluator)
            and [c["id"] for c in result["checks"]]==[c["id"] for c in evaluator["commands"]]
            and all(c["status"]=="PASS" for c in result["checks"]),"Incomplete repository verification.")
    payload={"schema":"repository-checkpoint/v1","base_manifest_sha256":base.digest(),
             "candidate_sha256":receipt["candidate_sha256"]}
    evidence={"verified_tasks":ordered,"checks":result["checks"],"verification":result,"attempt_id":aid,
              "binding_hash":row["binding_hash"]}
    cid,record=checkpoint(row["head"],payload,evidence)
    with transaction(root) as db:
        latest=run_row(db,rid)
        active_attempt(db,latest,aid)
        assert_current(root,latest,verifier.identity())
        require(latest["binding_hash"]==row["binding_hash"] and latest["head"]==row["head"],"Stale repository promotion.")
        # Rehash after evaluation immediately before committing the pointer.
        require(repository_files(root,payload)==after,"Repository artifact changed during evaluation.")
        actual=settled_usage(receipt,a["allowance"])
        require(actual is not None,"Repository settlement became uncertain.")
        db.execute("INSERT INTO ve_checkpoints VALUES(?,?,?,?,?)",(rid,cid,record["parent"],canonical(payload),canonical(evidence)))
        db.execute("UPDATE ve_attempts SET status='VERIFIED',actual=?,receipt=? WHERE id=?",
                   (actual,canonical({"actual":actual,"checkpoint":cid,"candidate_sha256":receipt["candidate_sha256"],
                                      "execution_control":receipt.get("execution_control"),
                                      "context_projection":receipt.get("context_projection"),
                                      **telemetry.persist(row,a,receipt,result,actual)}),aid))
        charged=latest["charged"]-a["allowance"]+actual
        status="VERIFIED" if len(ordered)==len(latest["binding"]["order"]) else "READY" if charged<latest["budget"] else "BLOCKED"
        db.execute("UPDATE ve_runs SET head=?,charged=?,status=? WHERE id=?",(cid,charged,status,rid))
        event(db,rid,"PROMOTED",aid)
    return status
