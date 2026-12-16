"""Offline tests for approved snapshots and change-set evidence."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sofie_repository as repository
import sofie_runtime as runtime


class RepositoryTests(unittest.TestCase):
    def test_nested_source_scope(self):
        self.assertEqual(runtime.approved_files(["src/core.py","web/App.tsx","README.md"]),
                         ["src/core.py","web/App.tsx","README.md"])
        for names in (["src/../app.py"],[".git/config.py"],["node_modules/a.js"],
                      ["src/api_key.py"],["secrets/a.py"],["x.py","x.py/a.py"],
                      ["src/.hidden.py"],["src//app.py"],["/src/a.py"]):
            with self.assertRaises(ValueError):
                runtime.approved_files(names)

    def test_snapshot_preserves_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"src").mkdir()
            raw=b"x = 1\r\n# no final newline"
            (root/"src/app.py").write_bytes(raw)
            before=repository.snapshot(root,["src/app.py"])
            self.assertEqual(before["src/app.py"].encode(),raw)
            self.assertEqual(repository.hashes(before)["src/app.py"],repository.digest(raw))

    def test_snapshot_blocks_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"real").mkdir()
            (root/"real/a.py").write_text("x=1")
            (root/"alias").symlink_to(root/"real",target_is_directory=True)
            (root/"link.py").symlink_to(root/"real/a.py")
            os.link(root/"real/a.py",root/"hard.py")
            for name in ("alias/a.py","link.py","hard.py"):
                with self.assertRaises((OSError,ValueError)):
                    repository.snapshot(root,[name])

    def test_snapshot_byte_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"large.py").write_bytes(b"x"*(runtime.MAX_FILE+1))
            with self.assertRaises(ValueError):
                repository.snapshot(root,["large.py"])
            for i in range(9):
                (root/("a"+str(i)+".py")).write_bytes(b"x"*runtime.MAX_FILE)
            with self.assertRaises(ValueError):
                repository.snapshot(root,["a"+str(i)+".py" for i in range(9)])

    def test_review_diff_and_no_change(self):
        before={"src/app.py":"x=1\n","README.md":"unchanged"}
        after={"src/app.py":"x=2\n","README.md":"unchanged"}
        diff=repository.review_diff(before,after)
        self.assertIn("--- a/src/app.py",diff)
        self.assertIn("+x=2\n",diff)
        self.assertNotIn("README.md",diff)
        self.assertEqual(repository.review_diff(before,before),"")
        with self.assertRaises(ValueError):
            repository.review_diff(before,{"extra.py":"x"})

    def test_review_workflow_never_mutates_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/".sofie").mkdir(mode=0o700)
            (root/"app.py").write_text("x=1\n")
            before=repository.snapshot(root,["app.py"])
            session={"id":"a"*32,"model":"sofie-code-0","task":"Change x"}
            after={"app.py":"x=2\n"}
            def builder(root, work, names, key, *, initial):
                self.assertEqual(initial,before)
                self.assertIn("Change x",work["task"])
                return {"build_id":"b"*32,"status":"CANDIDATE_READY","actual_upstream_attempts":2}
            with patch.object(repository,"candidate_source",return_value=after):
                result=repository.run(root,session,before,"fixture-key",builder=builder)
            self.assertEqual(result["status"],"REVIEW_READY")
            self.assertEqual(result["correctness"],"UNKNOWN")
            self.assertEqual((root/"app.py").read_text(),"x=1\n")
            self.assertFalse(result["working_tree_changed_since_snapshot"])
            self.assertIn("+x=2",Path(result["review_diff"]).read_text())

    def test_candidate_evidence_requires_original_hashes(self):
        with self.assertRaises(ValueError):
            repository.candidate_source(Path("/unused"),{"build_id":"b"*32,"status":"MOCK_PASS"},
                                        ["app.py"],"a"*32,{"app.py":"hash"})

    def test_nested_envelope(self):
        import base64
        data=b"x=1\n"
        row={"kind":"sofie_candidate_export_v1","files":[{"name":"src/app.py","size":len(data),
             "sha256":repository.digest(data),"base64":base64.b64encode(data).decode()}]}
        self.assertEqual(runtime.decode_candidates([row],["src/app.py"]),{"src/app.py":data})
        compile(runtime.BOOT,"<worker-bootstrap>","exec")


if __name__=="__main__":
    unittest.main()
