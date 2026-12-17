import json
import tempfile
from pathlib import Path
import unittest
from urllib.request import Request

import sofie_context_controls as c
from runtime.product_relay import ProductController
from runtime.context_retrieval import RevisionContext
from runtime.context_selection import HintBudget
from runtime.repository_policy import RepositoryPolicy

class NativeContextControlTests(unittest.TestCase):
    def test_fixture_plan_retains_deferred_read_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=c.fixture_snapshot(Path(tmp)/"repo")
            policy=RepositoryPolicy([c.TARGET,c.PROTECTED,c.DEFERRED],[c.TARGET],[c.COMMAND])
            ctx=RevisionContext(base,base.digest(),policy,c.TASK,[c.TARGET],[c.PROTECTED],HintBudget(512,2))
            self.assertIn(c.DEFERRED,ctx.hint()["deferred_files"])
            prompt,r=ctx.native_prompt()
            self.assertTrue(r["hint_applied"])
            self.assertIn(c.TARGET,prompt)
            self.assertNotIn(c.DEFERRED,prompt)
            self.assertIn(json.dumps(prompt),c.bind_adapter(prompt))
            policy.arguments("read",{"path":c.DEFERRED})
            with self.assertRaises(ValueError): policy.arguments("write",{"path":c.DEFERRED,"content":"bad"})
    def test_fixture_requires_hint_and_native_feedback(self):
        fixture=c.ContextFixture(ProductController(5),"fixture hint")
        def req(messages):
            return Request("https://example.invalid",json.dumps({"messages":messages,"model":c.MODEL,"stream":True}).encode())
        with self.assertRaises(ValueError): fixture.open(req([{"role":"user","content":"missing"}]))
        user={"role":"user","content":"fixture hint"}
        fixture.open(req([user]))
        self.assertTrue(fixture.prompt_observed)
        fixture.open(req([user,{"role":"tool","content":"VALUE = 1"}]))
        fixture.open(req([user,{"role":"tool","content":"VALUE = 1"},{"role":"tool","content":"STEP = 2"}]))
        self.assertTrue(fixture.deferred_feedback)
