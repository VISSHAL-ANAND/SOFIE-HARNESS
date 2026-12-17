import unittest
from runtime.benchmark_cli_fixture import catalog, REQUIRED, EXTRA, payload
import sofie_benchmark_preflight as m

def tools(names):
    return [{"type":"function","function":{"name":n,"parameters":{"type":"object"}}} for n in names]

class BenchmarkPreflightTests(unittest.TestCase):
    def test_catalog_order_invariant_and_schema_sensitive(self):
        names=sorted(REQUIRED)
        self.assertEqual(catalog(tools(names)),catalog(tools(names[::-1])))
        self.assertNotEqual(catalog(tools(names))["sha256"],catalog(tools(names+[EXTRA]))["sha256"])
        changed=tools(names);changed[0]["function"]["parameters"]["description"]="different"
        self.assertNotEqual(catalog(tools(names))["sha256"],catalog(changed)["sha256"])

    def test_unknown_duplicate_and_missing_tools_rejected(self):
        names=sorted(REQUIRED)
        for n in (names+["webfetch"],names+[names[0]],names[:-1]):
            with self.assertRaises(ValueError): catalog(tools(n))

    def test_fixture_requires_model_prompt_and_exact_feedback(self):
        body={"model":m.MODEL,"stream":False,"tools":tools(sorted(REQUIRED)),
              "messages":[{"role":"user","content":m.TASK}]}
        steps=[("read",{"path":m.TARGET},"add_one")]
        raw,_,_=payload(body,1,steps,m.MODEL,m.TASK)
        self.assertIn(b'"name": "read"',raw)
        with self.assertRaises(ValueError): payload(body,2,steps,m.MODEL,m.TASK)
        with self.assertRaises(ValueError): payload({**body,"model":"other"},1,steps,m.MODEL,m.TASK)

    def test_evaluator_pinned_and_task_distinct(self):
        import sofie_verifier as v
        self.assertEqual(len(v.validate_repository_evaluator(m.evaluator())),1)
        self.assertIn("clamp(value, lower, upper)",m.TASK)
        self.assertNotIn("add_two(",m.TASK)
