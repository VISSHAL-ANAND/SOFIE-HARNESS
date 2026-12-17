"""Content-free per-case unittest evidence; no stdout, exception text or inputs."""
import hashlib
import json
import platform
import re
import subprocess
import time
import unittest
from datetime import datetime,timezone

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def case_id(test):
    raw=test.id()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]{0,250}",raw):
        return raw
    return "fixture-"+hashlib.sha256(raw.encode()).hexdigest()

def inventory(suite):
    if isinstance(suite,unittest.TestSuite):
        return [x for test in suite for x in inventory(test)]
    return [case_id(suite)]

class RecordingResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.cases=[]
        self.active={}
    def startTest(self,test):
        super().startTest(test)
        row={"id":case_id(test),"status":"NOT_RUN","elapsed_ms":None}
        self.cases.append(row)
        self.active[id(test)]=(row,time.monotonic())
    def record(self,test,status):
        active=self.active.get(id(test))
        if active is None:
            # Class/module setup failures and skips have no startTest event.
            self.cases.append({"id":case_id(test),"status":status,"elapsed_ms":None,"fixture":True})
        else:
            row=active[0]
            # A failed subtest must not be overwritten by a later skip.
            priority={"NOT_RUN":0,"PASS":1,"SKIP":2,"EXPECTED_FAILURE":3,
                      "UNEXPECTED_SUCCESS":4,"FAIL":5,"ERROR":6}
            if priority[status]>=priority[row["status"]]: row["status"]=status
    def stopTest(self,test):
        active=self.active.pop(id(test),None)
        if active is not None:
            row,started=active
            row["elapsed_ms"]=round((time.monotonic()-started)*1000,3)
        super().stopTest(test)
    def addSuccess(self,test):
        super().addSuccess(test);self.record(test,"PASS")
    def addFailure(self,test,err):
        super().addFailure(test,err);self.record(test,"FAIL")
    def addError(self,test,err):
        super().addError(test,err);self.record(test,"ERROR")
    def addSkip(self,test,reason):
        super().addSkip(test,reason)
        self.record(getattr(test,"test_case",test),"SKIP")
    def addExpectedFailure(self,test,err):
        super().addExpectedFailure(test,err);self.record(test,"EXPECTED_FAILURE")
    def addUnexpectedSuccess(self,test):
        super().addUnexpectedSuccess(test);self.record(test,"UNEXPECTED_SUCCESS")
    def addSubTest(self,test,subtest,err):
        super().addSubTest(test,subtest,err)
        if err is not None:
            self.record(test,"FAIL" if issubclass(err[0],test.failureException) else "ERROR")

def repository_identity(root):
    def git(*args):
        return subprocess.check_output(["git","-C",str(root),*args],text=True,timeout=15).strip()
    return {"commit":git("rev-parse","HEAD"),"tree":git("rev-parse","HEAD^{tree}"),
            "tracked_tree_clean":not bool(git("status","--porcelain","--untracked-files=no"))}

def report(result,planned,identity,started):
    from collections import Counter
    executed=Counter(r["id"] for r in result.cases if not r.get("fixture"))
    absent=Counter(planned)-executed
    cases=[*result.cases,*({"id":name,"status":"NOT_RUN","elapsed_ms":None}
                           for name,n in sorted(absent.items()) for _ in range(n))]
    counts=dict(Counter(r["status"] for r in cases))
    summary={"tests":result.testsRun,"failures":len(result.failures),
             "errors":len(result.errors),"skipped":len(result.skipped),
             "expected_failures":len(result.expectedFailures),
             "unexpected_successes":len(result.unexpectedSuccesses),
             "planned":len(planned),"case_status_counts":counts}
    ok=(result.wasSuccessful() and counts=={"PASS":len(planned)}
        and result.testsRun==len(planned) and bool(planned))
    return {"schema":"sofie-offline-test-evidence/v1","status":"PASS" if ok else "FAIL",
            "repository":identity,"started_utc":started,"finished_utc":datetime.now(timezone.utc).isoformat(),
            "python":platform.python_version(),"platform":platform.system(),
            "command":["python3","sofie_acceptance.py","--offline","--test-report","<report-path>"],
            "scope":"unittest discovery tests/test_sofie*.py; offline only, no Docker or inference",
            "summary":summary,"cases":cases}

def save_and_emit(value,path):
    # No overwrites: a second run gets a separate receipt.
    with path.open("x",encoding="utf-8") as f:
        f.write(canonical(value)+"\n")
    # Separate bounded log records avoid CI line truncation. Reconstruct in
    # ordinal order and verify digest before committing a sanitized report.
    meta={k:v for k,v in value.items() if k!="cases"}
    print("SOFIE_TEST_META "+canonical(meta),flush=True)
    for i,row in enumerate(value["cases"]):
        print("SOFIE_TEST_CASE "+canonical({"ordinal":i,**row}),flush=True)
    print("SOFIE_TEST_SHA256 "+digest(value),flush=True)
