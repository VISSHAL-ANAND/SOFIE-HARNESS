"""M04.1 durable resource accounting on actual SQLite, synthetic generation only."""
import unittest
from unittest.mock import patch

import sofie_engine as engine
import sofie_resource_budget as resources
import sofie_runtime as runtime
import sofie_verifier as verifier
import sofie_workflow as wf
from runtime.resource_limits import ResourceLimits
from runtime.product_relay import ProductController
import test_sofie_scheduler as fixture

class DurableBudgetTests(unittest.TestCase):
    def setUp(self):
        fixture.SchedulerTests.setUp(self)

    def make(self,steps=4,tools=4,aux=2,ms=60000,per=2):
        return wf.create(self.root,self.view,self.manifest,self.before,self.policy,verifier.identity(),8,
                         resource_limits=resources.WorkflowLimits(steps,tools,ms,aux,per))

    def builder(self,versions):
        inner=fixture.SchedulerTests.builder(self,versions)
        def build(*args,resource_limits,**kwargs):
            limits=ResourceLimits(**resource_limits)
            result=inner(*args,**kwargs)
            c=ProductController(kwargs["request_limit"],serial=True,limits=limits)
            for i in range(result["actual_upstream_attempts"]):
                self.assertEqual(c.reserve(),i+1)
                self.assertIsNone(c.authorize_response(i+1,1 if i==0 else 0))
                c.settle(i+1,"accepted")
            result.update(execution_control=c.snapshot(),resource_scope=resources.SCOPE,real_upstream_attempts=0)
            return result
        return build

    def chain(self,rid,builder,runner=fixture.observe):
        return fixture.SchedulerTests.run_chain(self,rid,builder,runner)

    def reserve(self,rid,task="T1",limit=2):
        return wf.reserve(self.root,rid,task,wf.inspect(self.root,rid)["head"],verifier.identity(),limit)

    def test_profiled_success_and_rewind_keeps_reservations(self):
        rid=self.make()
        initial=wf.inspect(self.root,rid)["head"]
        # Limit is globally reserved; cap first attempt to two steps to permit T2.
        original=wf.reserve
        def bounded(*args,**kwargs): return original(*args,**kwargs,limit=2)
        with patch.object(wf,"reserve",side_effect=bounded):
            result=self.chain(rid,self.builder([fixture.source(1,0),fixture.source(1,2)]))
        self.assertEqual(result["status"],"VERIFIED")
        self.assertEqual(result["execution_scope"],resources.SCOPE)
        budget=result["resource_budget"]
        self.assertEqual((budget["reserved_model_steps"],budget["reserved_tool_slots"],budget["charged_auxiliary_batches"]),(4,4,2))
        self.assertEqual(budget["remaining"]["model_steps"],0)
        self.assertEqual(wf.rewind(self.root,rid,initial)["status"],"BLOCKED")
        self.assertEqual(wf.inspect(self.root,rid)["resources"]["reserved_model_steps"],4)

    def test_restart_keeps_unknown_reservation(self):
        rid=self.make();r=self.reserve(rid)
        self.assertEqual(r["resource_limits"]["model_steps"],2)
        self.assertEqual(wf.recover_inactive(self.root,rid),"RECOVERY_REQUIRED")
        out=wf.inspect(self.root,rid)
        self.assertEqual(out["resources"]["reserved_model_steps"],2)
        self.assertEqual(out["resources"]["reserved_tool_slots"],2)
        self.assertEqual(out["charged"],2)
        with self.assertRaises(wf.WorkflowError): self.reserve(rid)

    def test_clock_change_blocks_new_admission(self):
        rid=self.make()
        with patch.object(resources,"boot_identity",return_value="different"):
            self.assertTrue(wf.block_exhausted_resources(self.root,rid))
            self.assertEqual(wf.inspect(self.root,rid)["resources"]["stop_reason"],"CLOCK_IDENTITY_CHANGED")
        self.assertEqual(wf.inspect(self.root,rid)["status"],"BLOCKED")

    def test_expired_monotonic_deadline_no_dispatch(self):
        rid=self.make(ms=60000)
        anchor=wf.inspect(self.root,rid)["binding"]["resource_profile"]["anchor_ns"]
        with patch.object(resources.time,"monotonic_ns",return_value=anchor+60000000000):
            self.assertTrue(wf.block_exhausted_resources(self.root,rid))
            self.assertEqual(wf.inspect(self.root,rid)["resources"]["stop_reason"],"RESOURCE_DEADLINE")
        self.assertEqual(len(wf.inspect(self.root,rid)["attempts"]),0)

    def test_auxiliary_budget_exhaustion_blocks_next_task(self):
        rid=self.make(steps=8,tools=8,aux=1)
        original=wf.reserve
        with patch.object(wf,"reserve",side_effect=lambda *a,**k: original(*a,**k,limit=2)):
            result=self.chain(rid,self.builder([fixture.source(1,0)]))
        self.assertEqual(result["status"],"BLOCKED")
        self.assertEqual(result["verified_tasks"],["T1"])
        self.assertEqual(result["resource_budget"]["stop_reason"],"AUXILIARY_BUDGET_EXHAUSTED")
        self.assertEqual(result["resource_budget"]["charged_auxiliary_batches"],1)

    def test_missing_controller_evidence_cannot_verify(self):
        rid=self.make()
        inner=fixture.SchedulerTests.builder(self,[fixture.source(1,0)])
        def invalid(*a,resource_limits,**k): return inner(*a,**k)
        result=self.chain(rid,invalid)
        self.assertEqual(result["status"],"RECOVERY_REQUIRED")
        self.assertEqual(result["verified_tasks"],[])
        self.assertEqual(result["resource_budget"]["reserved_model_steps"],4)
        self.assertEqual(result["resource_budget"]["charged_auxiliary_batches"],0)

    def test_production_engine_cannot_enable_profile(self):
        rid=self.make()
        with self.assertRaises(engine.AdmissionError):
            engine.execute_workflow(self.root,rid,"not-a-real-key")
        self.assertEqual(len(wf.inspect(self.root,rid)["attempts"]),0)

    def test_observer_charges_before_dispatch_and_denies_second(self):
        rid=self.make(aux=1);r=self.reserve(rid)
        a=r["attempt_id"]
        c=ProductController(2,serial=True,limits=ResourceLimits(**r["resource_limits"]))
        c.reserve();c.authorize_response(1,1);c.settle(1,"accepted")
        receipt={"resource_scope":resources.SCOPE,"real_upstream_attempts":0,"actual_upstream_attempts":1,
                 "container_removed":True,"execution_control":c.snapshot()}
        wf.begin_resource_verification(self.root,rid,a,receipt)
        calls=[]
        def observe(*args):
            self.assertEqual(wf.inspect(self.root,rid)["resources"]["charged_auxiliary_batches"],1)
            calls.append(1)
            return {}
        observe=wf.resource_observer(self.root,rid,a,observe)
        observe({},[])
        with self.assertRaises(wf.WorkflowError): observe({},[])
        self.assertEqual(calls,[1])
        with self.assertRaises(wf.WorkflowError):wf.begin_resource_verification(self.root,rid,a,receipt)

    def test_native_live_profile_rejected_before_docker(self):
        with self.assertRaises(ValueError):
            runtime.build(self.root,{},["app.py"],"fixture",resource_limits=ResourceLimits(1,1,10))

    def test_controller_supervisor_poll_stops_without_request(self):
        now=[0.0]
        c=ProductController(2,serial=True,limits=ResourceLimits(2,2,100),clock=lambda:now[0])
        self.assertFalse(c.poll_resource_deadline())
        now[0]=0.1
        self.assertTrue(c.poll_resource_deadline())
        self.assertTrue(c.stop_requested.is_set())
        self.assertIsNone(c.reserve())
