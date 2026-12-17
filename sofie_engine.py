"""Shared application service: one admission path for native engineering work.

The CLI owns presentation; OpenCode owns tools; this module owns policy and
the boundary between candidate generation and trusted evaluation.
"""
from dataclasses import dataclass
import getpass
import sys
import warnings

import sofie_runtime as runtime
import sofie_repository as repository


class AdmissionError(ValueError):
    pass


@dataclass(frozen=True)
class ExecutionPolicy:
    model: str
    context: str = "verbatim"

    def __post_init__(self):
        if self.model not in runtime.protocol.MODELS:
            raise AdmissionError("Unapproved model alias.")
        if self.context not in ("verbatim", "compact"):
            raise AdmissionError("Unsupported context policy.")

    def receipt(self):
        # No invented model capacity or quota: explicit pin, no live ranking.
        return {"model": self.model, "routing": "EXPLICIT_PIN",
                "deployment_revision": None, "context_limit": None,
                "provider_quota": None, "context_policy": self.context,
                "max_requests_per_build": runtime.CAP,
                "requested_output_cap": runtime.OUTPUT_CAP,
                "external_fallback": False}


def credential(prompt="SOFIE API key (memory only): "):
    if not sys.stdin.isatty():
        raise AdmissionError("Interactive terminal required for credential entry.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass(prompt).strip()
    if not key or any(c in key for c in "\r\n"):
        raise AdmissionError("Invalid SOFIE credential.")
    return key


def qualify(root, session, files, writable=None):
    """One native readiness gate for all product workflows, zero inference."""
    names = runtime.approved_files(files)
    writes = runtime.write_scope(names,writable)
    if runtime.mock_qualified(root, session["id"], names, writes):
        return
    print("SOFIE: qualifying changed native runtime (zero API requests)", file=sys.stderr)
    evidence = runtime.build(root, session, names, writable=writes)
    if evidence.get("status") != "MOCK_PASS":
        raise AdmissionError("Native runtime readiness blocked. Receipt: " +
                             str(evidence.get("receipt_path", "unavailable")))
    print("SOFIE: native runtime ready", file=sys.stderr)


def approve_source(before, policy, *, confirm=input):
    """Human explicitly approves byte snapshot disclosure and local limits."""
    if not sys.stdin.isatty():
        raise AdmissionError("Interactive terminal required for source approval.")
    print("Source snapshot to disclose to the institute SOFIE gateway:", file=sys.stderr)
    for name, text in before.items():
        print("  " + name + " | " + str(len(text.encode())) + " bytes | " +
              repository.digest(text.encode()), file=sys.stderr)
    print("Model: " + policy.model + "; context: " + policy.context +
          "; up to " + str(runtime.CAP) + " requests, " + str(runtime.OUTPUT_CAP) +
          " requested output tokens/request. Check selected source for secrets. "
          "No host code changes or execution.", file=sys.stderr)
    if confirm("Confirm source disclosure and authorized quota [type YES]: ") != "YES":
        raise AdmissionError("Source approval declined.")


def execute_edit(root, session, before, key, policy):
    if session["model"] != policy.model:
        raise AdmissionError("Execution model must match the approved session pin.")
    qualify(root, session, list(before))

    def build(project, work, names, secret, *, initial):
        return runtime.build(project, work, names, secret, initial=initial,
                             context_mode=policy.context)

    result = repository.run(root, session, before, key, builder=build)
    # repository receipt persists runtime execution-control and candidate evidence;
    # caller receives the selected policy separately for workflow linkage.
    return {**result, "execution_policy": policy.receipt()}


def execute_workflow(root,rid,key,*,builder=None,runner=None,readiness=True):
    """One sequential verified task loop. Caller holds spec session lock.

    Injectable builder/observation transports are internal offline test seams;
    production CLI supplies neither. No arbitrary shell or model fallback.
    """
    import sofie_workflow as wf
    import sofie_verifier as verifier
    import sofie_spec as spec
    from sofie import get_session, validate_task
    if not key:
        raise AdmissionError("Authorized SOFIE credential required.")
    while True:
        row=wf.inspect(root,rid)
        if row["status"]!="READY":
            return current_workflow_summary(root,rid)
        view=spec.load(root,row["spec_id"])
        binding=row["binding"]
        if row.get("resources") is not None:
            if builder is None or runner is None or readiness or key!="local-fixture":
                raise AdmissionError("Resource workflow is offline-fixture only; live profile not qualified.")
            if wf.block_exhausted_resources(root,rid):
                return current_workflow_summary(root,rid)
        if "repository" in binding:
            raise AdmissionError("Live repository execution blocked: general native shell supervision is not qualified.")
        done=set(row["checkpoint"]["evidence"]["verified_tasks"])
        task=next((t for tid in binding["order"] for t in binding["tasks"]
                   if t["id"]==tid and tid not in done and set(t["depends_on"])<=done),None)
        if task is None:
            raise AdmissionError("No dependency-ready task; inspect workflow evidence.")
        if row["remaining"]<=0:
            return current_workflow_summary(root,rid)
        names=binding["scope"]
        session=get_session(root,row["spec_id"])
        if readiness:
            qualify(root,session,names,task["files"])
        # Bound repair uses only failure identifiers, never hidden expected values.
        failures=[]
        for old in row["attempts"]:
            if (old["head"]==row["head"] and old["task_id"]==task["id"]
                    and old["epoch"]==row["epoch"] and old["status"]=="FAILED"):
                previous=(old["receipt"] or {}).get("verification") or {}
                failures.extend(g["id"] for g in previous.get("checks",[]) if g["status"]=="FAIL")
        prompt=spec.task_prompt(view,task)
        if failures:
            prompt+="\nPrevious candidate failed independent checks: "+", ".join(failures)+". Review the approved task and repair from the last verified checkpoint."
        session={**session,"task":validate_task(prompt)}
        attempt=wf.reserve(root,rid,task["id"],row["head"],verifier.identity())
        print("SOFIE: "+task["id"]+" admitted ("+str(attempt["allowance"])+" requests)",file=sys.stderr)
        try:
            receipt=(builder or runtime.build)(root,session,names,key,
                initial=row["checkpoint"]["payload"]["files"],
                context_mode=binding["policy"]["context_policy"],writable=task["files"],
                request_limit=attempt["allowance"],attempt_id=attempt["attempt_id"],
                **({"resource_limits":attempt["resource_limits"]} if "resource_limits" in attempt else {}))
            outcome=wf.complete(root,rid,attempt["attempt_id"],receipt,runner=runner)
        except BaseException:
            # An unresolved RUNNING intent survives restart; no blind replay.
            wf.mark_uncertain(root,rid,attempt["attempt_id"])
            raise
        print("SOFIE: "+task["id"]+" -> "+outcome,file=sys.stderr)


def workflow_summary(row):
    import sofie_telemetry as telemetry
    attempts=row["attempts"]
    measurement=telemetry.summarize(row)
    known=sum(a["actual"] for a in attempts if type(a["actual"]) is int)
    return {"run_id":row["id"],"spec_id":row["spec_id"],"status":row["status"],
            "head":row["head"],"verified_tasks":row["checkpoint"]["evidence"]["verified_tasks"],
            "task_count":len(row["binding"]["order"]),"budget":row["budget"],
            "charged":row["charged"],"remaining":row["remaining"],
            "known_upstream_attempts":known,"complete_upstream_attempts":known if all(type(a["actual"]) is int for a in attempts) else None,
            "attempts":[{"task_id":a["task_id"],"attempt_id":a["id"],"status":a["status"],
                         "actual":a["actual"],"allowance":a["allowance"],
                         "usage":report["provider_usage"]} for a,report in zip(attempts,measurement["attempts"])],
            "telemetry":measurement,"resource_budget":row.get("resources"),
            "execution_scope":"OFFLINE_FIXTURE_ONLY" if row.get("resources") is not None else "STANDARD",
            "project_modified":False,"external_fallback":False}


def preflight_workflow(root,view):
    """Real generic verifier control and exact native scope qualification.

    Runs before credentials or model inference. The only code executed in the
    verifier is the built-in synthetic readiness fixture.
    """
    import sofie_verifier as verifier
    from sofie import get_session
    result=verifier.readiness()
    if result["status"]!="PASS":
        raise AdmissionError("Independent verifier readiness blocked; run sofie_acceptance.py for details.")
    session=get_session(root,view["spec_id"])
    seen=set()
    for task in view["document"]["tasks"]:
        writes=tuple(task["files"])
        if writes not in seen:
            qualify(root,session,view["scope"],list(writes))
            seen.add(writes)


def approve_workflow(files,policy,manifest,budget,*,confirm=input):
    """Explicit one-time authorization for a bounded private workflow."""
    import sofie_workflow as wf
    if not sys.stdin.isatty():
        raise AdmissionError("Interactive terminal required for workflow approval.")
    print("SOFIE verified execution: private checkpoint source may be sent to institute gateway.",file=sys.stderr)
    for name,source in files.items():
        print("  "+name+" | "+repository.digest(source.encode()),file=sys.stderr)
    print("Model: "+policy.model+"; context: "+policy.context+"; remaining request allowance: "+str(budget)
          +"; max requested output per request: "+str(runtime.OUTPUT_CAP)+".",file=sys.stderr)
    print("Acceptance manifest SHA-256: "+wf.digest(manifest)+"; independent checks: "+str(len(manifest["checks"]))
          +". Candidate Python will run in isolated containers. Expected outputs stay outside inference. "
          "Review source for secrets; no host source changes.",file=sys.stderr)
    if confirm("Approve source, acceptance manifest, quota and isolated execution [type YES]: ")!="YES":
        raise AdmissionError("Workflow approval declined.")


def current_workflow_summary(root,rid):
    import sofie_workflow as wf
    import sofie_verifier as verifier
    row=wf.inspect(root,rid)
    result=workflow_summary(row)
    try:
        with wf.transaction(root) as db:
            wf.assert_current(root,wf.run_row(db,rid),verifier.identity())
    except (OSError,ValueError,KeyError,TypeError):
        result.update(stored_status=result["status"],freshness="STALE",
                      historical_verified_tasks=result["verified_tasks"],verified_tasks=[])
        if result["status"] not in ("RUNNING","RECOVERY_REQUIRED"):
            result["status"]="STALE"
    else:
        result["freshness"]="CURRENT" if result["status"]!="STALE" else "STALE"
        if result["status"]=="STALE":
            result.update(historical_verified_tasks=result["verified_tasks"],verified_tasks=[])
    result["correctness"]="PASS" if result["status"]=="VERIFIED" and result["freshness"]=="CURRENT" else "UNKNOWN"
    result["verification_scope"]="approved finite acceptance manifest only"
    return result
