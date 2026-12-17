"""M04.2 real committed fixtures and deterministic context hints, no inference."""
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unittest

import sofie_git_snapshot as snap
from runtime.repository_policy import RepositoryPolicy
from runtime.context_selection import HintBudget,plan,retrieve

class ContextSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.git("init","-q","--object-format=sha1")
        self.git("config","user.name","Fixture")
        self.git("config","user.email","fixture@example.invalid")
        self.files={"AGENTS.md":b"Preserve mandatory constraints.\n",
                    "src/pkg/__init__.py":b"",
                    "src/pkg/main.py":b"from . import helper\n",
                    "src/pkg/helper.py":b"from .util import clamp\n",
                    "src/pkg/util.py":b"def clamp(x): return x\n",
                    "src/pkg/related.py":b"def clamp_again(x): return x\n",
                    "src/pkg/matching.py":b"def clamp(x): return x\n",
                    "docs/other.md":b"unrelated\n"*100,
                    "tests/test_main.py":b"def test(): pass\n"}
        self.source=self.commit(self.files)
        self.scope=RepositoryPolicy(list(self.files),["src/pkg/main.py"])
    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.root),*args],env=snap.git_environment(),
                                       stderr=subprocess.DEVNULL,timeout=10)
    def commit(self,files):
        for p,data in files.items():
            dest=self.root/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        self.git("add","-A");self.git("commit","-qm","fixture")
        return snap.capture(self.root,self.git("rev-parse","HEAD").decode().strip())
    def hint(self,source=None,scope=None,budget=None,task="Implement clamp",mandatory=None):
        source=self.source if source is None else source
        scope=self.scope if scope is None else scope
        return plan(source,source.digest(),scope,task,["src/pkg/main.py"],
                    ["tests/test_main.py"] if mandatory is None else mandatory,
                    budget or HintBudget(512,16))
    def test_required_transitive_relative_imports_and_symbol_ranking(self):
        r=self.hint()
        self.assertEqual(r["status"],"SELECTED_HINT")
        required={"AGENTS.md","src/pkg/__init__.py","src/pkg/main.py","src/pkg/helper.py","src/pkg/util.py","tests/test_main.py"}
        self.assertEqual(set(r["required_files"]),required)
        selected={x["path"]:x for x in r["selected"]}
        self.assertTrue(required<=selected.keys())
        self.assertIn("SYMBOL_MATCH",selected["src/pkg/matching.py"]["reasons"])
        self.assertIn("docs/other.md",r["deferred_files"])
        self.assertIsNone(r["provider_token_savings"])
        self.assertFalse(r["permission_change"])
        self.assertEqual(r,self.hint())
    def test_required_content_never_truncated(self):
        r=self.hint(budget=HintBudget(1,16))
        self.assertEqual(r["status"],"BLOCKED_REQUIRED_BUDGET")
        self.assertEqual(r["selected"],[])
    def test_outside_scope_dependency_blocks_without_expansion(self):
        scope=RepositoryPolicy([p for p in self.files if p!="src/pkg/helper.py"],["src/pkg/main.py"])
        r=self.hint(scope=scope)
        self.assertEqual(r["status"],"BLOCKED_SCOPE")
        self.assertEqual(r["selected"],[])
        self.assertNotIn("src/pkg/helper.py",r["deferred_files"])
        with self.assertRaises(ValueError): retrieve(self.source,self.source.digest(),scope,"src/pkg/helper.py",snap.sha(self.files["src/pkg/helper.py"]))
    def test_dynamic_import_uses_full_scope_or_explicit_expansion(self):
        s=self.commit({"src/pkg/main.py":b"__import__('something')\n"})
        self.assertEqual(self.hint(source=s)["status"],"NEEDS_EXPANSION")
        r=self.hint(source=s,budget=HintBudget(4096,16))
        self.assertEqual(r["status"],"VERBATIM_SCOPE_FALLBACK")
        self.assertEqual(len(r["selected"]),len(self.files))
        self.assertIn("DYNAMIC_IMPORT_OR_EXEC",r["issues"])
    def test_unresolved_external_import_falls_back(self):
        s=self.commit({"src/pkg/main.py":b"import unknown_dependency\n"})
        self.assertIn("IMPORT_UNRESOLVED",self.hint(source=s)["issues"])
        self.assertEqual(self.hint(source=s)["status"],"NEEDS_EXPANSION")
    def test_stale_snapshot_and_dirty_tree(self):
        path="src/pkg/helper.py";old=snap.sha(self.files[path])
        (self.root/path).write_bytes(b"dirty content")
        self.assertEqual(retrieve(self.source,self.source.digest(),self.scope,path,old),self.files[path])
        s=self.commit({path:b"from .util import clamp\n# changed\n"})
        with self.assertRaises(ValueError): retrieve(s,self.source.digest(),self.scope,path,old)
        with self.assertRaises(ValueError): retrieve(s,s.digest(),self.scope,path,old)
        self.assertNotEqual(self.hint()["manifest_sha256"],self.hint(source=s)["manifest_sha256"])
    def test_deferred_file_retrievable_and_unapproved_mandatory_denied(self):
        r=self.hint();p="docs/other.md"
        self.assertIn(p,r["deferred_files"])
        self.assertEqual(retrieve(self.source,self.source.digest(),self.scope,p,snap.sha(self.files[p])),self.files[p])
        with self.assertRaises(ValueError): self.hint(mandatory=["../outside"])
    def test_tampered_snapshot_refused(self):
        entry=self.source.entries[0]
        s=replace(self.source,entries=(replace(entry,data=b"tampered"),)+self.source.entries[1:])
        with self.assertRaises(ValueError): self.hint(source=s)
    def test_unparsed_required_source_and_ambiguous_module(self):
        s=self.commit({"src/pkg/main.py":b"def broken(\n"})
        self.assertIn("SOURCE_UNPARSED",self.hint(source=s)["issues"])
        s=self.commit({"src/pkg/main.py":b"from pkg import helper\n","pkg/helper.py":b"pass\n"})
        scope=RepositoryPolicy([*self.files,"pkg/helper.py"],["src/pkg/main.py"])
        r=self.hint(source=s,scope=scope)
        self.assertIn("IMPORT_AMBIGUOUS",r["issues"])
        self.assertEqual(r["status"],"NEEDS_EXPANSION")
