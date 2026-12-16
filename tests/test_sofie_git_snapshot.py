"""RE-01 real local Git object tests; no Docker, network or inference."""
from dataclasses import replace
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zlib

import sofie
import sofie_git_snapshot as snap


class GitSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"repo"
        self.root.mkdir()
        self.git("init","-q","--object-format=sha1")
        self.git("config","user.name","Fixture")
        self.git("config","user.email","fixture@example.invalid")

    def git(self,*args,input=None):
        return subprocess.check_output(["git","-C",str(self.root),*args],input=input,
                                       stderr=subprocess.DEVNULL,env=snap.git_environment(),timeout=10)

    def commit(self):
        self.git("add","-f","-A")
        self.git("commit","-qm","fixture")
        return self.git("rev-parse","HEAD").decode().strip()

    def source(self,name,data,mode=0o644):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)

    def baseline(self):
        self.source("src/app.py",b"print('original')\n")
        self.source("run.sh",b"#!/bin/sh\nexit 0\n",0o755)
        self.source("data.bin",b"\x00\xff\x01")
        return self.commit()

    def test_exact_commit_ignores_dirty_untracked_and_export_attributes(self):
        self.source(".gitattributes",b"src/app.py export-ignore\n")
        commit=self.baseline()
        index=(self.root/".git/index").read_bytes()
        self.source("src/app.py",b"dirty\n")
        self.source(".env",b"untracked private data")
        s=snap.capture(self.root,commit)
        self.assertEqual(s.tree,self.git("rev-parse",commit+"^{tree}").decode().strip())
        self.assertEqual({e.path:e.data for e in s.entries},
                         {".gitattributes":b"src/app.py export-ignore\n","src/app.py":b"print('original')\n",
                          "run.sh":b"#!/bin/sh\nexit 0\n","data.bin":b"\x00\xff\x01"})
        self.assertEqual((self.root/".git/index").read_bytes(),index)
        self.assertEqual((self.root/"src/app.py").read_bytes(),b"dirty\n")
        self.assertEqual(s.digest(),snap.capture(self.root,commit).digest())

    def test_export_requires_exact_approval_and_preserves_bytes_and_exec_bit(self):
        commit=self.baseline()
        s=snap.capture(self.root,commit)
        parent=Path(self.tmp.name)/"private"
        parent.mkdir(mode=0o700)
        with self.assertRaises(snap.SnapshotError):
            snap.export(s,parent,"0"*64)
        self.assertEqual(list(parent.iterdir()),[])
        receipt=snap.export(s,parent,s.digest())
        out=Path(receipt["source"])
        self.assertFalse((out/".git").exists())
        self.assertEqual((out/"data.bin").read_bytes(),b"\x00\xff\x01")
        self.assertEqual((out/"run.sh").stat().st_mode&0o777,0o700)
        self.assertEqual((out/"src/app.py").stat().st_mode&0o777,0o600)
        self.assertEqual(receipt["manifest_sha256"],s.digest())
        self.assertEqual(snap.sha((out.parent/"manifest.json").read_bytes().rstrip(b"\n")),s.digest())
        self.assertFalse(receipt["project_modified"])

    def test_export_rejects_changed_blob_and_cleans_private_output(self):
        s=snap.capture(self.root,self.baseline())
        e=s.entries[0]
        tampered=replace(s,entries=(replace(e,data=b"changed"),)+s.entries[1:])
        parent=Path(self.tmp.name)/"private"
        parent.mkdir(mode=0o700)
        with self.assertRaises(snap.SnapshotError):
            snap.export(tampered,parent,tampered.digest())
        self.assertEqual(list(parent.iterdir()),[])

    def test_ref_abbreviation_subdirectory_and_tree_oid_refused(self):
        commit=self.baseline()
        tree=self.git("rev-parse",commit+"^{tree}").decode().strip()
        for revision in ("HEAD",commit[:12],tree,"0"*40):
            with self.subTest(revision=revision),self.assertRaises(snap.SnapshotError):
                snap.capture(self.root,revision)
        with self.assertRaises(snap.SnapshotError):
            snap.capture(self.root/"src",commit)

    def test_sensitive_tracked_paths_refused_not_silently_excluded(self):
        self.source(".env.production",b"synthetic")
        commit=self.commit()
        with self.assertRaises(snap.SnapshotError):
            snap.capture(self.root,commit)

    def test_symlink_and_gitlink_refused(self):
        self.source("app.py",b"x=1")
        commit=self.commit()
        (self.root/"link.py").symlink_to("app.py")
        linked=self.commit()
        with self.assertRaises(snap.SnapshotError):
            snap.capture(self.root,linked)
        (self.root/"link.py").unlink()
        self.git("add","-A")
        self.git("update-index","--add","--cacheinfo","160000,"+commit+",submodule")
        self.git("commit","-qm","gitlink")
        sub=self.git("rev-parse","HEAD").decode().strip()
        with self.assertRaises(snap.SnapshotError):
            snap.capture(self.root,sub)

    def test_limits_reject_rather_than_truncate(self):
        commit=self.baseline()
        for name,value in (("MAX_FILE",2),("MAX_BYTES",5),("MAX_FILES",2),("MAX_DIRS",1),("MAX_TREE_BYTES",10)):
            with self.subTest(bound=name),patch.object(snap,name,value),self.assertRaises(snap.SnapshotError):
                snap.capture(self.root,commit)

    def test_git_replace_and_inherited_repository_environment_ignored(self):
        commit=self.baseline()
        self.source("src/app.py",b"changed\n")
        other=self.commit()
        self.git("replace",commit,other)
        with patch.dict(os.environ,{"GIT_DIR":"/missing","GIT_WORK_TREE":"/missing",
                                    "GIT_CONFIG_COUNT":"1","GIT_CONFIG_KEY_0":"core.fsmonitor",
                                    "GIT_CONFIG_VALUE_0":"/missing-hook"}):
            s=snap.capture(self.root,commit)
        self.assertEqual(next(e.data for e in s.entries if e.path=="src/app.py"),b"print('original')\n")
        self.assertEqual(s.commit,commit)

    def test_object_bytes_must_match_git_identity(self):
        commit=self.baseline()
        oid=self.git("rev-parse","HEAD:src/app.py").decode().strip()
        loose=self.root/".git/objects"/oid[:2]/oid[2:]
        loose.chmod(0o600)
        loose.write_bytes(zlib.compress(b"blob 4\0oops"))
        with self.assertRaises(snap.SnapshotError):
            snap.capture(self.root,commit)

    def test_path_policy_and_tree_framing(self):
        for name in ("../x","a/../x","/x","x/.git/config","x/.sofie/db","x/.env.local",
                     "api_key.txt","x/id_ed25519","x\\y","a/\x01b","a/é","a/ ","a/."):
            with self.subTest(name=name),self.assertRaises(snap.SnapshotError):
                snap.valid_path(name)
        for raw in (b"100644 x",b"100644 x\0"+b"a"*19,
                    b"120000 x\0"+b"a"*20,
                    (b"100644 x\0"+b"a"*20)*2):
            with self.assertRaises(snap.SnapshotError):
                list(snap.tree_records(raw,"sha1"))

    def test_mode_or_inventory_change_cannot_reuse_tree_identity(self):
        s=snap.capture(self.root,self.baseline())
        e=s.entries[0]
        tampered=replace(s,entries=(replace(e,mode="100755" if e.mode=="100644" else "100644"),)+s.entries[1:])
        for candidate in (tampered,replace(s,entries=s.entries[1:])):
            with self.assertRaises(snap.SnapshotError):
                snap.validate_snapshot(candidate)

    def test_repository_scale_exceeds_old_snapshot_limit(self):
        for i in range(30):
            self.source("src/pkg/f"+str(i)+".py",b"# "+b"x"*4096+b"\n")
        s=snap.capture(self.root,self.commit())
        self.assertEqual(len(s.entries),30)
        self.assertGreater(s.manifest()["bytes"],65536)

    def test_sha256_repository(self):
        # Git on the supported Linux environment supports SHA-256 object format.
        self.root=Path(self.tmp.name)/"sha256"
        self.root.mkdir()
        self.git("init","-q","--object-format=sha256")
        self.git("config","user.name","Fixture")
        self.git("config","user.email","fixture@example.invalid")
        self.source("app.py",b"x=1\n")
        s=snap.capture(self.root,self.commit())
        self.assertEqual(s.algorithm,"sha256")
        self.assertEqual(len(s.tree),64)
        snap.validate_snapshot(s)

    def test_cli_inspect_and_approved_export_without_project_init(self):
        commit=self.baseline()
        args=["--project",str(self.root),"repo"]
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(args+["inspect","--commit",commit]),0)
        inspected=json.loads(out.getvalue())
        self.assertFalse(inspected["disclosure_authorized"])
        self.assertFalse(inspected["model_inference"])
        self.assertNotIn("print('original')",out.getvalue())
        parent=Path(self.tmp.name)/"private"
        parent.mkdir(mode=0o700)
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(args+["export","--commit",commit,"--approve",
                inspected["manifest_sha256"],"--output-parent",str(parent)]),0)
        result=json.loads(out.getvalue())
        self.assertEqual(result["status"],"EXPORTED")
        self.assertFalse((self.root/".sofie").exists())
        self.assertEqual((Path(result["source"])/"src/app.py").read_bytes(),b"print('original')\n")

    def test_linked_worktree_uses_exact_committed_bytes(self):
        commit=self.baseline()
        dest=Path(self.tmp.name)/"linked"
        self.git("worktree","add","--detach",str(dest),commit)
        self.assertTrue((dest/".git").is_file())
        self.assertEqual(snap.capture(dest,commit).digest(),snap.capture(self.root,commit).digest())

    def test_commit_proof_roundtrip_without_git_repository(self):
        commit=self.baseline()
        captured=snap.capture(self.root,commit)
        parent=Path(self.tmp.name)/"private"
        parent.mkdir(mode=0o700)
        receipt=snap.export(captured,parent,captured.digest())
        directory=Path(receipt["directory"])
        self.assertFalse((directory/"source"/"commit.object").exists())
        self.assertEqual((directory/"commit.object").stat().st_mode&0o777,0o600)
        restored=snap.restore((directory/"manifest.json").read_bytes(),
            (directory/"commit.object").read_bytes(),
            {e.path:(directory/"source"/e.path).read_bytes() for e in captured.entries},
            receipt["manifest_sha256"])
        self.assertEqual(restored,captured)

    def test_wrong_commit_or_commit_object_cannot_reuse_tree(self):
        s=snap.capture(self.root,self.baseline())
        # A distinct commit with exactly the same tree must not be substituted.
        self.git("commit","--allow-empty","-qm","second commit same tree")
        second=self.git("rev-parse","HEAD").decode().strip()
        other=snap.capture(self.root,second)
        self.assertEqual(s.tree,other.tree)
        for candidate in (replace(s,commit=second),replace(s,commit_object=other.commit_object),
                          replace(s,commit_object=s.commit_object+b"x"),
                          replace(s,tree="0"*40)):
            with self.assertRaises(snap.SnapshotError):
                snap.validate_snapshot(candidate)

    def test_restore_rejects_altered_manifest_even_with_new_digest(self):
        s=snap.capture(self.root,self.baseline())
        files={e.path:e.data for e in s.entries}
        for field,value in (("commit","0"*40),("tree","0"*40),("schema","git-committed-snapshot/v1"),
                            ("files",True),("bytes",0),("commit_proof",{"bytes":0,"sha256":"0"*64})):
            with self.subTest(field=field):
                doc=s.manifest()
                doc[field]=value
                raw=snap.canonical(doc)
                with self.assertRaises(snap.SnapshotError):
                    snap.restore(raw,s.commit_object,files,snap.sha(raw))
        for key,value in (("mode",[]),("mode","100755"),("path","../escape"),
                          ("bytes",False),("oid","0"*40),("sha256","0"*64)):
            with self.subTest(entry_field=key):
                doc=s.manifest()
                # baseline's first sorted entry is data.bin (nonexecutable).
                doc["entries"][0][key]=value
                raw=snap.canonical(doc)
                with self.assertRaises(snap.SnapshotError):
                    snap.restore(raw,s.commit_object,files,snap.sha(raw))

    def test_restore_rejects_duplicate_fields_and_noncanonical_json(self):
        s=snap.capture(self.root,self.baseline())
        files={e.path:e.data for e in s.entries}
        raw=snap.canonical(s.manifest())
        for bad in (b'{"schema":"x",'+raw[1:],b" "+raw,raw+b"\n\n",b"[]",b'{"x":NaN}'):
            with self.subTest(prefix=bad[:30]),self.assertRaises(snap.SnapshotError):
                snap.restore(bad,s.commit_object,files,snap.sha(bad))
        with self.assertRaises(snap.SnapshotError):
            snap.restore(raw,s.commit_object,files,"0"*64)

    def test_restore_rejects_changed_or_missing_file_and_duplicate_path(self):
        s=snap.capture(self.root,self.baseline())
        files={e.path:e.data for e in s.entries}
        raw=snap.canonical(s.manifest())
        path=s.entries[0].path
        for candidate in ({**files,path:b"wrong"},{p:b for p,b in files.items() if p!=path},
                          {**files,"unexpected.py":b"x"}):
            with self.assertRaises(snap.SnapshotError):
                snap.restore(raw,s.commit_object,candidate,s.digest())
        doc=s.manifest()
        doc["entries"][1]=doc["entries"][0]
        malformed=snap.canonical(doc)
        with self.assertRaises(snap.SnapshotError):
            snap.restore(malformed,s.commit_object,files,snap.sha(malformed))

    def test_sha256_manifest_restore(self):
        self.root=Path(self.tmp.name)/"sha256-restore"
        self.root.mkdir()
        self.git("init","-q","--object-format=sha256")
        self.git("config","user.name","Fixture")
        self.git("config","user.email","fixture@example.invalid")
        self.source("app.py",b"x=1\n")
        s=snap.capture(self.root,self.commit())
        self.assertEqual(snap.restore(snap.canonical(s.manifest()),s.commit_object,
            {e.path:e.data for e in s.entries},s.digest()),s)

    def test_default_head_inspection_pins_once(self):
        commit=self.baseline()
        original=snap.capture
        out=io.StringIO()
        with patch.object(snap,"resolve_head",wraps=snap.resolve_head) as resolve, \
                patch.object(snap,"capture",wraps=original) as capture,contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["--project",str(self.root),"repo","inspect"]),0)
        resolve.assert_called_once()
        capture.assert_called_once_with(self.root,commit)
        self.assertEqual(json.loads(out.getvalue())["manifest"]["commit"],commit)

    def test_reviewed_one_step_publication_and_reuse_without_git(self):
        captured=snap.capture(self.root,self.baseline())
        parent=Path(self.tmp.name)/"store"
        parent.mkdir(mode=0o700)
        args=["--project",str(self.root),"repo","inspect","--publish-to",str(parent)]
        out,err=io.StringIO(),io.StringIO()
        with patch("sys.stdin.isatty",return_value=True), \
                patch("builtins.input",return_value="EXPORT "+captured.digest()), \
                patch.object(snap,"capture",wraps=snap.capture) as capture, \
                contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            self.assertEqual(sofie.main(args),0)
        capture.assert_called_once()
        result=json.loads(out.getvalue())
        self.assertIn(captured.digest(),err.getvalue())
        self.assertFalse(result["artifact"]["disclosure_authorized"])
        self.root.rename(self.root.with_name("moved"))
        out=io.StringIO()
        with patch.object(snap,"capture",side_effect=AssertionError("unexpected Git reread")), \
                contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["repo","export","--artifact",captured.digest(),
                  "--store",str(parent),"--approve",captured.digest(),"--output-parent",str(parent)]),0)
        self.assertTrue(json.loads(out.getvalue())["reused"])

    def test_one_step_publication_requires_interactive_exact_approval(self):
        self.baseline()
        parent=Path(self.tmp.name)/"store"
        parent.mkdir(mode=0o700)
        args=["--project",str(self.root),"repo","inspect","--publish-to",str(parent)]
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            with patch("sys.stdin.isatty",return_value=False):
                self.assertEqual(sofie.main(args),2)
            with patch("sys.stdin.isatty",return_value=True),patch("builtins.input",return_value="YES"):
                self.assertEqual(sofie.main(args),2)
        self.assertEqual(list(parent.iterdir()),[])

    def test_capture_deadline_fails_closed(self):
        commit=self.baseline()
        with patch.object(snap,"TIMEOUT",0),self.assertRaises(snap.SnapshotError):
            snap.capture(self.root,commit)

    def test_export_parent_must_be_private_not_symlink(self):
        s=snap.capture(self.root,self.baseline())
        parent=Path(self.tmp.name)/"public"
        parent.mkdir(mode=0o755)
        parent.chmod(0o755)
        with self.assertRaises(snap.SnapshotError):
            snap.export(s,parent,s.digest())
        link=Path(self.tmp.name)/"link"
        link.symlink_to(parent,target_is_directory=True)
        with self.assertRaises(snap.SnapshotError):
            snap.export(s,link,s.digest())


if __name__=="__main__":
    unittest.main()
