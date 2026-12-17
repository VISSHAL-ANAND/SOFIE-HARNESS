"""W3/W4 deterministic lifecycle integration: real ledger + host oracle.

Builder and observation transport are local fixtures, not native SDK, Docker
or live inference. No candidate code is executed by these offline tests.
"""
import ast
import contextlib
import io
import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sofie
import sofie_engine as engine
import sofie_repository as repository
import sofie_runtime as runtime
import sofie_spec as spec
import sofie_verifier as verifier
import sofie_workflow as wf


def source(a,b):
    return "def first():\n    return "+str(a)+"\ndef second():\n    return "+str(b)+"\n"


def document():
    return {"summary":"Two operations","assumptions":[],"issues":[],
        "requirements":[{"id":"R1","actor":"User","statement":"First operation","acceptance":"Return first value"},
                        {"id":"R2","actor":"User","statement":"Second operation","acceptance":"Return second value"}],
        "design":[{"id":"D1","requirements":["R1","R2"],"approach":"Two functions","risks":[]}],
        "tasks":[{"id":"T1","title":"First","requirements":["R1"],"depends_on":[],"files":["app.py"],
                  "instructions":"Implement first","checks":[{"requirement":"R1","method":"Independent first check"}]},
                 {"id":"T2","title":"Second","requirements":["R2"],"depends_on":["T1"],"files":["app.py"],
                  "instructions":"Implement second","checks":[{"requirement":"R2","method":"Independent second check"}]}]}


def observe(files,calls):
    # Only parse static return literals from the synthetic source fixture.
    tree=ast.parse(files["app.py"])
    values={n.name:ast.literal_eval(n.body[0].value) for n in tree.body if isinstance(n,ast.FunctionDef)}
    return {"status":"OK","container_removed":True,
            "rows":[{"id":c["id"],"kind":"values","values":[values[c["function"]]]} for c in calls]}


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        sofie.init(self.root)
        self.sid=sofie.create_session(self.root,"Implement two functions","sofie-code-0")
        self.before={"app.py":source(0,0),"helper.py":"# unchanged dependency\n"}
        for name,text in self.before.items():
            (self.root/name).write_text(text)
        self.view=spec.create(self.root,sofie.get_session(self.root,self.sid),list(self.before),document())
        for stage in spec.STAGES:
            self.view=spec.approve(self.root,self.sid,stage,self.view["sha256"])
        self.manifest={"schema_version":1,"adapter":verifier.ADAPTER,"spec_sha256":self.view["sha256"],
            "checks":[{"id":"C"+str(i),"task_id":"T"+str(i),"requirement_id":"R"+str(i),
                       "module":"app","function":name,"kind":"example","args":[],"kwargs":{},"expected":i}
                      for i,name in ((1,"first"),(2,"second"))]}
        self.policy=engine.ExecutionPolicy("sofie-code-0").receipt()
        self.calls=[]
        self.count=0

    def make(self,budget=16):
        return wf.create(self.root,self.view,self.manifest,self.before,self.policy,verifier.identity(),budget)

    def builder(self,versions,actual=2):
        queue=list(versions)
        def build(root,session,names,key,*,initial,context_mode,writable,request_limit,attempt_id):
            self.assertEqual(names,list(self.before))
            self.assertEqual(writable,["app.py"])
            self.assertNotIn('"expected":',session["task"])
            self.calls.append({"initial":dict(initial),"limit":request_limit,"prompt":session["task"]})
            self.count+=1
            bid=f"{self.count:032x}"
            parent=root/".sofie"/"builds"
            parent.mkdir(mode=0o700,exist_ok=True)
            folder=parent/bid
            folder.mkdir(mode=0o700)
            dest=folder/"candidate"
            dest.mkdir(mode=0o700)
            version=queue.pop(0)
            after={**initial,"app.py":version} if isinstance(version,str) else version
            for name,text in after.items():
                (dest/name).write_text(text)
            n=min(actual,request_limit)
            return {"build_id":bid,"attempt_id":attempt_id,"status":"CANDIDATE_READY","mode":"LIVE",
                    "session_id":session["id"],"model":session["model"],"image":runtime.IMAGE,
                    "source_hashes":runtime.source_identity(),"initial_hashes":repository.hashes(initial),
                    "files":names,"write_files":writable,"artifacts":repository.hashes(after),
                    "context_policy":context_mode,"max_requests":request_limit,
                    "container_removed":True,"actual_upstream_attempts":n,
                    "execution_control":{"attempts":n,"settled":n,"in_flight":0}}
        return build

    def run_chain(self,rid,builder,runner=observe):
        with sofie.session_lock(self.root,self.sid):
            return engine.execute_workflow(self.root,rid,"local-fixture",builder=builder,runner=runner,readiness=False)

    def assert_host_unchanged(self):
        self.assertEqual(repository.snapshot(self.root,list(self.before)),self.before)

    def test_cumulative_regression_blocks_then_bounded_repair(self):
        rid=self.make(8)
        out=self.run_chain(rid,self.builder([source(1,0),source(0,2),source(1,2)]))
        self.assertEqual(out["status"],"VERIFIED")
        self.assertEqual(out["verified_tasks"],["T1","T2"])
        self.assertEqual(out["charged"],6)
        metrics=out["telemetry"]
        self.assertEqual(metrics["budget"]["complete_settled_requests"],6)
        self.assertIsNone(metrics["provider_usage"]["total_tokens"]["complete"])
        self.assertEqual(metrics["provider_usage"]["total_tokens"]["missing"],6)
        self.assertEqual([a["verification"]["status"] for a in metrics["attempts"]],["PASS","FAIL","PASS"])
        self.assertEqual([a["verification"]["observed_cases"] for a in metrics["attempts"]],[1,2,2])
        self.assertTrue(all(a["verification"]["elapsed_ms"] is not None for a in metrics["attempts"]))
        self.assertEqual([x["limit"] for x in self.calls],[8,6,4])
        self.assertEqual([x["status"] for x in out["attempts"]],["VERIFIED","FAILED","VERIFIED"])
        self.assertEqual(self.calls[2]["initial"]["app.py"],source(1,0))
        self.assertIn("C1",self.calls[2]["prompt"])
        row=wf.inspect(self.root,rid)
        self.assertEqual([g["id"] for g in row["checkpoint"]["evidence"]["checks"]],["C1","C2"])
        self.assertEqual(len(wf.checkpoints(self.root,rid)),3)
        self.assertIn("+    return 2",wf.review(self.root,rid)["diff"])
        self.assert_host_unchanged()

    def test_budget_exhaustion_does_not_admit_next_task(self):
        rid=self.make(1)
        result=self.run_chain(rid,self.builder([source(1,0)]))
        self.assertEqual(result["status"],"BLOCKED")
        self.assertEqual(result["verified_tasks"],["T1"])
        self.assertEqual(result["remaining"],0)
        self.assertEqual(len(self.calls),1)
        self.assert_host_unchanged()

    def test_unknown_cannot_promote_or_repair(self):
        rid=self.make()
        initial=wf.inspect(self.root,rid)["head"]
        result=self.run_chain(rid,self.builder([source(1,0)]),
                              lambda f,c:{"status":"UNKNOWN","container_removed":False})
        self.assertEqual(result["status"],"RECOVERY_REQUIRED")
        self.assertEqual(result["head"],initial)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(result["verified_tasks"],[])
        self.assert_host_unchanged()

    def test_read_only_candidate_tampering_blocks_promotion(self):
        rid=self.make()
        result=self.run_chain(rid,self.builder([{"app.py":source(1,0),"helper.py":"changed\n"}]))
        self.assertEqual(result["status"],"RECOVERY_REQUIRED")
        self.assertEqual(len(wf.checkpoints(self.root,rid)),1)
        self.assert_host_unchanged()

    def test_rewind_to_ancestor_keeps_budget_and_history(self):
        rid=self.make(12)
        initial=wf.inspect(self.root,rid)["head"]
        out=self.run_chain(rid,self.builder([source(1,0),source(1,2)]))
        self.assertEqual(out["status"],"VERIFIED")
        with sofie.session_lock(self.root,self.sid):
            rewound=wf.rewind(self.root,rid,initial)
        self.assertEqual(rewound["verified_tasks"],[])
        self.assertEqual(rewound["remaining"],8)
        self.assertEqual(wf.review(self.root,rid)["diff"],"")
        out=self.run_chain(rid,self.builder([source(1,0),source(1,2)]))
        self.assertEqual(out["status"],"VERIFIED")
        self.assertEqual(out["charged"],8)
        self.assertEqual(out["telemetry"]["budget"]["complete_settled_requests"],8)
        self.assertEqual(len(out["telemetry"]["attempts"]),4)
        self.assertEqual(len(wf.checkpoints(self.root,rid)),5)
        self.assert_host_unchanged()

    def test_promotion_transaction_rollback_on_fault(self):
        rid=self.make()
        before=wf.inspect(self.root,rid)["head"]
        original=wf.event
        def fail(db,rid,kind,aid=None):
            if kind=="PROMOTED":
                raise RuntimeError("injected promotion fault")
            return original(db,rid,kind,aid)
        with patch.object(wf,"event",side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.run_chain(rid,self.builder([source(1,0)]))
        row=wf.inspect(self.root,rid)
        self.assertEqual(row["status"],"RECOVERY_REQUIRED")
        self.assertEqual(row["head"],before)
        self.assertEqual(row["charged"],8)
        self.assertEqual(len(wf.checkpoints(self.root,rid)),1)
        self.assert_host_unchanged()

    def test_cli_status_invalidates_verified_evidence_after_source_drift(self):
        rid=self.make()
        self.run_chain(rid,self.builder([source(1,0),source(1,2)]))
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["--project",str(self.root),"spec","workflow",rid]),0)
        status=json.loads(out.getvalue())
        self.assertEqual(status["correctness"],"PASS")
        self.assertEqual(status["verified_tasks"],["T1","T2"])
        (self.root/"app.py").write_text("# changed\n")
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["--project",str(self.root),"spec","workflow",rid]),0)
        status=json.loads(out.getvalue())
        self.assertEqual(status["status"],"STALE")
        self.assertEqual(status["correctness"],"UNKNOWN")
        self.assertEqual(status["verified_tasks"],[])
        self.assertEqual(status["historical_verified_tasks"],["T1","T2"])

    def test_cli_invalid_manifest_blocks_before_credential_or_runtime(self):
        self.manifest["checks"].pop()
        path=self.root/"manifest.json"
        path.write_text(json.dumps(self.manifest))
        with patch.object(engine,"credential") as key,patch.object(engine,"preflight_workflow") as preflight:
            with contextlib.redirect_stderr(io.StringIO()):
                code=sofie.main(["--project",str(self.root),"spec","execute",self.sid,"--manifest",str(path)])
            self.assertEqual(code,2)
            key.assert_not_called()
            preflight.assert_not_called()

    def test_abandon_cannot_bypass_uncertain_reservation(self):
        rid=self.make()
        row=wf.inspect(self.root,rid)
        wf.reserve(self.root,rid,"T1",row["head"],verifier.identity())
        with self.assertRaises(wf.WorkflowError):
            wf.abandon(self.root,rid)
        wf.recover_inactive(self.root,rid)
        with self.assertRaises(wf.WorkflowError):
            wf.abandon(self.root,rid)
        self.assertEqual(wf.inspect(self.root,rid)["charged"],8)

    def test_source_drift_during_verification_blocks_promotion(self):
        rid=self.make()
        def drift(files,calls):
            (self.root/"app.py").write_text("# user changed file\n")
            return observe(files,calls)
        with self.assertRaises(wf.WorkflowError):
            self.run_chain(rid,self.builder([source(1,0)]),drift)
        row=wf.inspect(self.root,rid)
        self.assertEqual(row["status"],"RECOVERY_REQUIRED")
        self.assertEqual(row["checkpoint"]["payload"]["files"],self.before)
        self.assertEqual((self.root/"app.py").read_text(),"# user changed file\n")


if __name__=="__main__":
    unittest.main()
