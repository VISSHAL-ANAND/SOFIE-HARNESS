"""M01.3: fail-closed, local source review and operation-scoped disclosure.

A disclosure grant is issued by trusted application code after an explicit
operator confirmation, never by a model. This is the admission contract for
the future repository runtime (M02), not a new inference path or a general
secret detector. No source contents, matches, commit messages or credentials
are printed in the review. Private local export alone authorizes no inference.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import time

import sofie
import sofie_git_snapshot as snap

POLICY_VERSION="repo-disclosure/v1"
MAX_EXCLUSIONS=256
MAX_FINDINGS=128
GRANT_SECONDS=300
OPERATION=re.compile(r"[a-f0-9]{32}")
RULES=(
    ("PRIVATE_KEY",rb"-----BEGIN [A-Z0-9 ]{0,48}PRIVATE KEY-----"),
    ("AWS_ACCESS_ID",rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("GITHUB_TOKEN",rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,255}|github_pat_[A-Za-z0-9_]{40,255})\b"),
    ("SLACK_TOKEN",rb"\bxox[baprs]-[A-Za-z0-9-]{16,255}\b"),
    ("API_TOKEN",rb"\b(?:sk-[A-Za-z0-9_-]{20,255}|AIza[A-Za-z0-9_-]{35})\b"),
    ("CREDENTIAL_ASSIGNMENT",rb"""(?i)(?:api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret|password|passwd|auth[_-]?token|authorization|database[_-]?url)["']?[ \t]{0,16}[:=][ \t]{0,16}["'][A-Za-z0-9_./+=:@%-]{12,256}["']"""),
    ("EMBEDDED_URI_AUTH",rb"(?i)\b[a-z][a-z0-9+.-]{1,20}://[^/\s:@]{1,128}:[^/\s@]{1,256}@"),
    ("BEARER_TOKEN",rb"(?i)\bbearer[ \t]{1,8}[A-Za-z0-9_.~+/-]{20,512}={0,2}"),
)
COMPILED=tuple((name,re.compile(pattern)) for name,pattern in RULES)
CONTROL=re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def policy(exclusions=()):
    """Managed baseline is fixed; additional excludes can only tighten it.

    V1 additional paths are exact relative names or directory prefixes, not
    globs or a model-editable ignore file. .sofieignore support belongs to M06.
    """
    snap.require(type(exclusions) in (tuple,list) and len(exclusions)<=MAX_EXCLUSIONS,
                 "Invalid managed exclusions.")
    clean=sorted(set(snap.valid_path(path) for path in exclusions))
    return {"version":POLICY_VERSION,
            "scanner_sha256":snap.sha(Path(__file__).read_bytes()),
            "capture_policy_sha256":snap.sha(Path(snap.__file__).read_bytes()),
            "managed_path_rules":{"reserved_components":sorted(snap.RESERVED),
                                  "secret_name_regex":snap.SECRET.pattern,
                                  "env_and_private_key_paths":"denied by capture and restore"},
            "additional_exclusions":clean,
            "content_rules":[{"id":name,"pattern":pattern.decode("ascii")} for name,pattern in RULES],
            "opaque_content":"DENY",
            "git_lfs_pointer":"DENY_UNRESOLVED",
            "grant_lifetime_seconds":GRANT_SECONDS,
            "limitations":"Conservative pattern screening; not proof that all secrets are absent. Operator source review required."}


def screen(snapshot,exclusions=()):
    snap.validate_snapshot(snapshot)
    rules=policy(exclusions)
    findings=[]
    count=0
    def report(path,rule):
        nonlocal count
        count+=1
        if len(findings)<MAX_FINDINGS:
            findings.append({"path":path,"rule":rule})
    for entry in snapshot.entries:
        path,data=entry.path,entry.data
        # All committed paths also passed the non-overridable snapshot rules.
        if any(path==p or path.startswith(p+"/") for p in rules["additional_exclusions"]):
            report(path,"MANAGED_PATH_EXCLUSION")
            continue
        try:
            data.decode("utf-8",errors="strict")
        except UnicodeError:
            report(path,"OPAQUE_CONTENT")
            continue
        if CONTROL.search(data):
            report(path,"OPAQUE_CONTENT")
            continue
        if data.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
            report(path,"UNRESOLVED_LFS_POINTER")
            continue
        for name,pattern in COMPILED:
            if pattern.search(data):
                report(path,name)
    return {"status":"BLOCKED" if count else "SCREEN_CLEAR",
            "manifest_sha256":snapshot.digest(),"policy":rules,
            "policy_sha256":snap.sha(snap.canonical(rules)),
            "finding_count":count,"findings":findings,
            "findings_truncated":count>len(findings),
            "files_screened":len(snapshot.entries),
            "disclosure_authorized":False,"model_inference":False}


def review(snapshot,model,operation,exclusions=()):
    snap.require(type(model) is str and model in sofie.MODELS,"Unapproved SOFIE alias.")
    snap.require(type(operation) is str and bool(OPERATION.fullmatch(operation)),"Invalid operation identity.")
    result=screen(snapshot,exclusions)
    result.update(manifest=snapshot.manifest(),model=model,endpoint=sofie.ENDPOINT,
                  operation=operation,operator_uid=os.getuid(),
                  scope="exact committed source only; no commit metadata or private state; review source for secrets")
    return result


def challenge(report):
    binding={key:report[key] for key in ("manifest_sha256","policy_sha256","model","endpoint","operation","operator_uid")}
    return "DISCLOSE "+snap.sha(snap.canonical(binding))


@dataclass(frozen=True)
class Grant:
    manifest_sha256: str
    policy_sha256: str
    model: str
    endpoint: str
    operation: str
    operator_uid: int
    expires_monotonic: float


def authorize(snapshot,model,operation,*,present,confirm,exclusions=()):
    """Trusted application must display the complete review before asking.

    No grant is produced on a denied, unreadable or unreviewed source. The
    caller must implement a genuine operator confirmation, not auto-approve.
    Grants stay in memory, bound to one operation and current policy, and must
    be checked immediately before admitting repository inference.
    """
    report=review(snapshot,model,operation,exclusions)
    present(report)
    snap.require(report["status"]=="SCREEN_CLEAR","Source disclosure blocked by policy findings.")
    expected=challenge(report)
    snap.require(confirm(expected)==expected,"Explicit source disclosure approval required.")
    return Grant(report["manifest_sha256"],report["policy_sha256"],model,sofie.ENDPOINT,
                 operation,os.getuid(),time.monotonic()+GRANT_SECONDS)


def assert_authorized(snapshot,grant,model,operation,exclusions=()):
    snap.require(isinstance(grant,Grant) and type(grant.expires_monotonic) in (float,int)
                 and time.monotonic()<grant.expires_monotonic<=time.monotonic()+GRANT_SECONDS,
                 "Source disclosure authorization missing or expired.")
    report=review(snapshot,model,operation,exclusions)
    snap.require(report["status"]=="SCREEN_CLEAR" and
                 (grant.manifest_sha256,grant.policy_sha256,grant.model,grant.endpoint,
                  grant.operation,grant.operator_uid)==
                 (report["manifest_sha256"],report["policy_sha256"],model,sofie.ENDPOINT,
                  operation,os.getuid()),"Source disclosure authorization is stale or mismatched.")
    return {"status":"AUTHORIZED_SCOPE","manifest_sha256":grant.manifest_sha256,
            "policy_sha256":grant.policy_sha256,"model":model,"endpoint":grant.endpoint,
            "operation":operation,"operator_uid":grant.operator_uid}
