"""M04.2 deterministic retention and provenance controls; no model calls."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sofie_runtime
from runtime import product_relay as relay
from runtime import context_audit as audit

MODEL="sofie-code-0"
legacy=relay.projection
TEXT="Read file src/app.py, lines 1-80\n"+("line of code 你好\n"*80)

def pair(ident,content=TEXT,name="read",args='{"path":"src/app.py"}'):
    return [{"role":"assistant","content":None,"tool_calls":[{"id":ident,"type":"function",
             "function":{"name":name,"arguments":args}}]},
            {"role":"tool","tool_call_id":ident,"content":content}]

def body(*extra):
    return {"model":MODEL,"stream":True,"max_tokens":4096,"temperature":0,
        "messages":[{"role":"system","content":"SECURITY_CANARY"},
                    {"role":"developer","content":"REQUIREMENT_CANARY"},
                    {"role":"user","content":"TASK_CANARY"},*extra]}

class ContextAuditTests(unittest.TestCase):
    def test_exact_reconstruction_preserves_instructions_and_wire_measurement(self):
        original=body(*pair("one"),*pair("two"),*pair("three"))
        frozen=copy.deepcopy(original)
        out,r=audit.project(original,legacy)
        self.assertEqual(original,frozen)
        self.assertEqual(r["status"],"AUDITED_DUPLICATES")
        self.assertEqual(r["duplicates"],2)
        self.assertEqual(r["protected_instruction_messages"],3)
        self.assertEqual(out["messages"][:5],original["messages"][:5])
        self.assertEqual(audit.verify_projection(original,out,legacy),r["references"])
        self.assertEqual(r["wire_saved_bytes"],len(audit.wire(original))-len(audit.wire(out)))
        self.assertGreater(r["wire_saved_bytes"],0)
        self.assertIsNone(r["provider_token_savings"])
        self.assertNotIn("CANARY",json.dumps(r))
        self.assertNotIn("src/app.py",json.dumps(r))

    def test_mutation_new_instruction_changed_arguments_and_error_reset(self):
        for intervening in (pair("write","changed",name="write"),[{"role":"user","content":"new requirement"}],
                            pair("error","read failed")):
            with self.subTest(intervening=intervening):
                original=body(*pair("one"),*intervening,*pair("two"))
                out,r=audit.project(original,legacy)
                self.assertEqual(out,original);self.assertEqual(r["duplicates"],0)
        original=body(*pair("one"),*pair("two",args='{"path":"other.py"}'))
        self.assertEqual(audit.project(original,legacy)[0],original)
        original=body(*pair("one"),*pair("two",content=TEXT+"changed"))
        self.assertEqual(audit.project(original,legacy)[0],original)

    def test_no_references_to_missing_or_parallel_anchors(self):
        a=pair("one");b=pair("two")
        a[0]["tool_calls"]+=b[0]["tool_calls"]
        original=body(a[0],a[1],b[1],*pair("three"))
        self.assertEqual(audit.project(original,legacy)[0],original)
        original=body(*pair("one"),pair("two")[0])
        out,r=audit.project(original,legacy)
        self.assertEqual(out,original);self.assertEqual(r["status"],"VERBATIM_FALLBACK")

    def test_rejects_changed_instruction_settings_and_anchor(self):
        original=body(*pair("one"),*pair("two"))
        projected,_=legacy.project(original)
        for change in ("instruction","setting","anchor"):
            altered=copy.deepcopy(projected)
            if change=="instruction": altered["messages"][0]["content"]="changed"
            elif change=="setting": altered["max_tokens"]=1
            else: altered["messages"][4]["content"]="missing anchor"
            with patch.object(legacy,"project",return_value=(altered,{})):
                out,r=audit.project(original,legacy)
            self.assertEqual(out,original);self.assertEqual(r["status"],"VERBATIM_FALLBACK")

    def test_content_wrapper_is_preserved(self):
        original=body(*pair("one"),*pair("two"))
        original["messages"][-1]["content"]=[{"type":"text","text":TEXT}]
        out,r=audit.project(original,legacy)
        self.assertEqual(r["duplicates"],1)
        self.assertIsInstance(out["messages"][-1]["content"],list)
        self.assertEqual(audit.verify_projection(original,out,legacy),r["references"])

    def test_provenance_bound_fallback(self):
        original=body(*(m for i in range(35) for m in pair("call"+str(i))))
        out,r=audit.project(original,legacy)
        self.assertEqual(out,original);self.assertEqual(r["status"],"VERBATIM_FALLBACK")
        self.assertEqual(r["references"],[])

    def test_new_mode_is_not_live_or_repository_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                relay.Relay(str(Path(tmp)/"sock"),MODEL,"fixture",relay.ProductController(4),lambda a,b:0,
                            context_mode="audited")
            self.assertFalse((Path(tmp)/"sock").exists())
        original=body(*pair("one"),*pair("two"))
        out,r=relay.project_request(original,"audited")
        self.assertEqual(r["duplicates"],1)
        self.assertNotEqual(out,original)
