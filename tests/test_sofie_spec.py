"""Regression tests for shared policy, spec traceability, revision and approval."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sofie_engine as engine
import sofie_spec as spec
import sofie_runtime as runtime
from runtime import product_relay as relay


SCOPE = ["src/app.py"]
SID = "a" * 32
SESSION = {"id":SID,"model":"sofie-code-0","task":"Add an operation"}


def document():
    return {"summary":"A scoped operation","assumptions":["Existing module"],
            "issues":[],
            "requirements":[{"id":"R1","actor":"Developer","statement":"Expose operation",
                             "acceptance":"Operation returns expected value"}],
            "design":[{"id":"D1","requirements":["R1"],"approach":"Add pure function","risks":[]}],
            "tasks":[{"id":"T1","title":"Implement operation","requirements":["R1"],
                      "depends_on":[],"files":SCOPE.copy(),"instructions":"Implement function",
                      "checks":[{"requirement":"R1","method":"Check return value independently"}]}]}


class SpecificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/".sofie").mkdir(mode=0o700)

    def create(self,doc=None):
        return spec.create(self.root,SESSION,SCOPE,doc or document())

    def approve_all(self,view):
        for stage in spec.STAGES:
            view=spec.approve(self.root,SID,stage,view["sha256"])
        return view

    def test_valid_traceability(self):
        result=spec.validate(document(),SCOPE)
        self.assertEqual(result["order"],["T1"])
        self.assertEqual(result["critical_issues"],0)

    def test_missing_and_duplicate_mappings_rejected(self):
        for mutate in (
            lambda d:d["requirements"].append(copy.deepcopy(d["requirements"][0])),
            lambda d:d["design"][0].update(requirements=["R999"]),
            lambda d:d["tasks"][0].update(checks=[]),
            lambda d:d["tasks"][0].update(files=["unapproved.py"]),
        ):
            doc=document()
            mutate(doc)
            with self.assertRaises(ValueError):
                spec.validate(doc,SCOPE)

    def test_dag_cycle_and_dependency_gate(self):
        doc=document()
        second=copy.deepcopy(doc["tasks"][0])
        second.update(id="T2",depends_on=["T1"])
        doc["tasks"].append(second)
        self.assertEqual(spec.validate(doc,SCOPE)["order"],["T1","T2"])
        bad=copy.deepcopy(doc)
        bad["tasks"][0]["depends_on"]=["T2"]
        with self.assertRaises(ValueError):
            spec.validate(bad,SCOPE)
        view=self.approve_all(self.create(doc))
        self.assertEqual(spec.task_ready(view,"T1")["id"],"T1")
        with self.assertRaises(ValueError):
            spec.task_ready(view,"T2")

    def test_ordered_approval_and_revision_invalidation(self):
        view=self.create()
        self.assertEqual(view["status"],"REVIEW_REQUIREMENTS")
        with self.assertRaises(ValueError):
            spec.approve(self.root,SID,"design",view["sha256"])
        with self.assertRaises(ValueError):
            spec.approve(self.root,SID,"requirements","wrong")
        approved=self.approve_all(view)
        self.assertEqual(approved["status"],"APPROVED")
        doc=document()
        doc["summary"]="Revised operation"
        revised=spec.revise(self.root,SID,doc)
        self.assertEqual(revised["revision"],2)
        self.assertNotEqual(revised["sha256"],approved["sha256"])
        self.assertEqual(revised["approvals"],[])
        self.assertTrue(Path(view["revision_path"]).is_file())

    def test_unresolved_critical_issue_blocks_approval(self):
        doc=document()
        doc["issues"]=[{"severity":"critical","category":"security","description":"Missing access policy"}]
        view=self.create(doc)
        self.assertEqual(view["status"],"NEEDS_RESOLUTION")
        with self.assertRaises(ValueError):
            spec.approve(self.root,SID,"requirements",view["sha256"])

    def test_proposal_uses_pinned_sofie_and_strict_json(self):
        def provider(task,model,key,**opts):
            self.assertEqual(model,"sofie-code-0")
            self.assertEqual(opts["max_output"],4096)
            self.assertIn("src/app.py",task)
            self.assertEqual(opts["system_prompt"],spec.SYSTEM)
            return json.dumps(document())
        self.assertEqual(spec.proposal("Intent","sofie-code-0",SCOPE,"fixture",provider),document())
        with self.assertRaises(ValueError):
            spec.strict_json('{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            spec.strict_json('{"a":NaN}')

    def test_review_never_becomes_verified(self):
        view=self.approve_all(self.create())
        sha=view["sha256"]
        spec.record_attempt(self.root,SID,"T1",sha,{"status":"RUNNING","execution_session":"b"*32})
        with self.assertRaises(ValueError):
            spec.task_ready(spec.load(self.root,SID),"T1")
        with self.assertRaises(ValueError):
            spec.record_attempt(self.root,SID,"T1",sha,{"status":"VERIFIED"})
        spec.record_attempt(self.root,SID,"T1",sha,{"status":"REVIEW_READY","correctness":"UNKNOWN"})
        result=spec.load(self.root,SID)
        self.assertEqual(result["attempts"][-1]["correctness"],"UNKNOWN")
        self.assertEqual(result["attempts"][0]["status"],"SETTLED")
        self.assertEqual(result["status"],"APPROVED")

    def test_revision_tampering_blocks_load(self):
        view=self.create()
        path=Path(view["revision_path"])
        row=json.loads(path.read_text())
        row["document"]["summary"]="Tampered"
        path.write_text(json.dumps(row))
        with self.assertRaises(ValueError):
            spec.load(self.root,SID)


class SharedEngineTests(unittest.TestCase):
    def test_explicit_pin_and_unknown_capacity(self):
        policy=engine.ExecutionPolicy("sofie-code-0","compact")
        self.assertEqual(policy.receipt()["routing"],"EXPLICIT_PIN")
        self.assertIsNone(policy.receipt()["provider_quota"])
        self.assertFalse(policy.receipt()["external_fallback"])
        with self.assertRaises(engine.AdmissionError):
            engine.ExecutionPolicy("external")
        with self.assertRaises(engine.AdmissionError):
            engine.ExecutionPolicy("sofie-code-0","unbounded")

    def test_shared_readiness_reuses_evidence(self):
        with patch.object(runtime,"mock_qualified",return_value=True),patch.object(runtime,"build") as build:
            engine.qualify(Path("/unused"),SESSION,SCOPE)
            build.assert_not_called()
        with patch.object(runtime,"mock_qualified",return_value=False), \
             patch.object(runtime,"build",return_value={"status":"FAILED_OR_UNKNOWN"}):
            with self.assertRaises(engine.AdmissionError):
                engine.qualify(Path("/unused"),SESSION,SCOPE)

    def test_context_policy_and_mutation_reset(self):
        def call(i,name="read"):
            return {"role":"assistant","tool_calls":[{"id":i,"function":{"name":name,"arguments":"{}"}}]}
        def response(i):
            return {"role":"tool","tool_call_id":i,"content":"Read file app.py, lines 1-20\n"+"x"*800}
        body={"messages":[{"role":"user","content":"Task"},call("one"),response("one"),
                          call("two"),response("two")]}
        original=copy.deepcopy(body)
        full,stats=relay.project_request(body,"verbatim")
        self.assertEqual(full,original)
        self.assertEqual(stats["saved_bytes"],0)
        projected,stats=relay.project_request(body,"compact")
        self.assertEqual(body,original)
        self.assertEqual(stats["duplicates"],1)
        self.assertGreater(stats["saved_bytes"],0)
        self.assertIn("one",projected["messages"][-1]["content"])
        body["messages"][3:3]=[call("edit","edit"),response("edit")]
        _,stats=relay.project_request(body,"compact")
        self.assertEqual(stats["duplicates"],0)

    def test_runtime_pin_mismatch_is_blocked(self):
        with self.assertRaises(engine.AdmissionError):
            engine.execute_edit(Path("/unused"),SESSION,{},"fixture",
                                engine.ExecutionPolicy("sofie-think-0"))


if __name__=="__main__":
    unittest.main()
