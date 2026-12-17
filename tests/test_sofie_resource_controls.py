import unittest
import sofie_resource_controls as controls

class NativeResourceReceiptTests(unittest.TestCase):
    def test_deadline_requires_actual_worker_stop_and_held_response(self):
        limits={"model_steps":8,"tool_slots":8,"elapsed_ms":30000,"hard_provider_tokens":None}
        row={"control":"deadline","mode":"MOCK","actual_upstream_attempts":0,"container_removed":True,
             "container_absent":True,"worker_exit":137,"limits":limits,"runtime_status":"FAILED_OR_UNKNOWN",
             "candidate_exported":False,"worker_stop_reason":"RESOURCE_DEADLINE",
             "held_at_worker_cleanup":True,"fixture_finished":True,
             "execution_control":{"stop_reason":"RESOURCE_DEADLINE","attempts":1,"in_flight":1,"accepted":0,
                 "resource_profile":{"limits":limits,"tool_slots_admitted":0}},
             "after_fixture_release":{"attempts":1,"settled":1,"in_flight":0,"accepted":0}}
        self.assertTrue(controls.check_row(row))
        for key,value in (("held_at_worker_cleanup",False),("worker_exit",None),("container_absent",False),
                          ("candidate_exported",True),("actual_upstream_attempts",1)):
            self.assertFalse(controls.check_row({**row,key:value}))
    def test_all_profiles_fixed_no_live_switch(self):
        self.assertEqual([p[0] for p in controls.PROFILES],["normal","step","tool","deadline"])
        self.assertEqual(controls.PROFILES[-1][-2],30000)
