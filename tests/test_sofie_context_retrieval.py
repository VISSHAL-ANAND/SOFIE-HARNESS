"""Revision transitions use real Git fixtures, no Docker or inference."""
import unittest
from runtime.context_retrieval import RevisionContext
from runtime.context_selection import HintBudget
from runtime.repository_policy import RepositoryPolicy
import sofie_git_snapshot as snap
import test_sofie_context_selection as fixtures

class ContextRetrievalTests(unittest.TestCase):
    def setUp(self):
        fixtures.ContextSelectionTests.setUp(self)
    git=fixtures.ContextSelectionTests.git
    commit=fixtures.ContextSelectionTests.commit
    def session(self,source=None,scope=None,budget=None):
        s=source or self.source
        return RevisionContext(s,s.digest(),scope or self.scope,"Implement clamp",
             ["src/pkg/main.py"],["tests/test_main.py"],budget or HintBudget(512,16))
    def test_native_hint_keeps_task_and_all_permissions(self):
        c=self.session()
        prompt,r=c.native_prompt()
        self.assertTrue(prompt.startswith("Implement clamp\n\n"))
        self.assertTrue(r["hint_applied"])
        self.assertIn("src/pkg/helper.py",prompt)
        self.assertNotIn("docs/other.md",prompt)
        self.assertIn("Other approved files remain retrievable",prompt)
        self.assertFalse(r["permission_change"])
        self.assertEqual(c.read("docs/other.md",snap.sha(self.files["docs/other.md"])),self.files["docs/other.md"])
        self.assertIsNone(r["provider_token_savings"])
    def test_incremental_rebind_invalidates_changed_read_and_replans(self):
        c=self.session()
        a="src/pkg/helper.py";b="src/pkg/util.py"
        for p in (a,b): c.read(p,snap.sha(self.files[p]))
        changed=b"def clamp(x): return x+1\n"
        new=self.commit({b:changed})
        nxt,r=c.advance(new,new.digest(),self.scope)
        self.assertEqual((r["changed_files"],r["reused_local_observations"],r["invalidated_local_observations"]),(1,1,1))
        self.assertEqual(nxt.observation()["locally_read"],1)
        self.assertEqual(c.observation()["locally_read"],2)
        with self.assertRaises(ValueError): nxt.read(b,snap.sha(self.files[b]))
        self.assertEqual(nxt.read(b,snap.sha(changed)),changed)
        self.assertEqual(c.read(b,snap.sha(self.files[b])),self.files[b])
        self.assertEqual(nxt.hint()["manifest_sha256"],new.digest())
    def test_scope_and_digest_change_fail_closed(self):
        c=self.session()
        new=self.commit({"src/pkg/util.py":b"pass\n"})
        with self.assertRaises(ValueError): c.advance(new,self.source.digest(),self.scope)
        policy=RepositoryPolicy(list(self.files),["src/pkg/main.py","src/pkg/util.py"])
        with self.assertRaises(ValueError): c.advance(new,new.digest(),policy)
        with self.assertRaises(ValueError): c.read("../outside","0"*64)
    def test_hint_copy_and_policy_mutation_cannot_expand_access(self):
        scope=RepositoryPolicy([p for p in self.files if p!="docs/other.md"],["src/pkg/main.py"])
        c=self.session(scope=scope)
        r=c.hint();r["selected"].clear()
        scope.files=frozenset(self.files)
        self.assertTrue(c.hint()["selected"])
        with self.assertRaises(ValueError): c.read("docs/other.md",snap.sha(self.files["docs/other.md"]))
    def test_uncertainty_returns_original_task_and_blocked_plan_refuses(self):
        s=self.commit({"src/pkg/main.py":b"__import__('dynamic')\n"})
        c=self.session(source=s)
        prompt,r=c.native_prompt()
        self.assertEqual(prompt,"Implement clamp")
        self.assertEqual(r["status"],"NEEDS_EXPANSION")
        self.assertFalse(r["hint_applied"])
        c=self.session(budget=HintBudget(1,16))
        with self.assertRaises(ValueError): c.native_prompt()
    def test_new_dependency_recomputes_initial_selection(self):
        c=self.session()
        s=self.commit({"src/pkg/main.py":b"from . import related\n"})
        nxt,r=c.advance(s,s.digest(),self.scope)
        self.assertIn("src/pkg/related.py",nxt.hint()["required_files"])
        self.assertNotIn("src/pkg/helper.py",nxt.hint()["required_files"])
        self.assertTrue(r["selection_recomputed"])
