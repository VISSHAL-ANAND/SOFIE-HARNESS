"""M01.2: real private artifact storage, corruption and publication controls."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sofie_artifacts as art
import sofie_git_snapshot as snap


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"repo"
        self.root.mkdir()
        self.parent=Path(self.tmp.name)/"store"
        self.parent.mkdir(mode=0o700)
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root),*args],
                env=snap.git_environment(),stderr=subprocess.DEVNULL,timeout=10)
        git("init","-q","--object-format=sha1")
        git("config","user.name","Fixture")
        git("config","user.email","fixture@example.invalid")
        (self.root/"src").mkdir()
        (self.root/"src/app.py").write_bytes(b"x=1\n")
        (self.root/"run.sh").write_bytes(b"#!/bin/sh\nexit 0\n")
        (self.root/"run.sh").chmod(0o755)
        git("add","-A")
        git("commit","-qm","fixture")
        self.snapshot=snap.capture(self.root,git("rev-parse","HEAD").decode().strip())
        self.digest=self.snapshot.digest()
        self.final=self.parent/art.artifact_name(self.digest)

    def publish(self):
        return art.publish(self.snapshot,self.parent,self.digest)

    def test_publish_load_reuse_after_original_repository_gone(self):
        a=self.publish()
        self.assertFalse(a["reused"])
        self.assertEqual(a["artifact_id"],self.digest)
        self.assertFalse(a["disclosure_authorized"])
        self.root.rename(self.root.with_name("moved"))
        self.assertEqual(art.load(self.parent,self.digest),self.snapshot)
        b=self.publish()
        self.assertTrue(b["reused"])
        self.assertEqual(a["directory"],b["directory"])
        self.assertEqual(list(self.parent.iterdir()),[self.final])

    def test_corruption_is_not_replaced(self):
        self.publish()
        file=self.final/"source/src/app.py"
        file.write_bytes(b"x=9\n")
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)
        with self.assertRaises(snap.SnapshotError):
            self.publish()
        self.assertEqual(file.read_bytes(),b"x=9\n")

    def test_mode_and_metadata_corruption(self):
        self.publish()
        file=self.final/"source/run.sh"
        file.chmod(0o600)
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)
        file.chmod(0o700)
        proof=self.final/"commit.object"
        proof.write_bytes(proof.read_bytes()+b"x")
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)

    def test_reject_links_fifo_and_nonprivate_permissions(self):
        self.publish()
        file=self.final/"source/src/app.py"
        original=file.read_bytes()
        file.chmod(0o644)
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)
        file.unlink()
        outside=Path(self.tmp.name)/"outside"
        outside.write_bytes(original)
        outside.chmod(0o600)
        for kind in ("symlink","hardlink","fifo"):
            if kind=="symlink":
                file.symlink_to(outside)
            elif kind=="hardlink":
                os.link(outside,file)
            else:
                os.mkfifo(file,0o600)
            with self.subTest(kind=kind),self.assertRaises(snap.SnapshotError):
                art.load(self.parent,self.digest)
            file.unlink()
        self.assertEqual(outside.read_bytes(),original)

    def test_unexpected_extra_directory_and_file(self):
        self.publish()
        empty=self.final/"source/empty"
        empty.mkdir(mode=0o700)
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)
        empty.rmdir()
        extra=self.final/"unexpected"
        extra.write_bytes(b"x")
        extra.chmod(0o600)
        with self.assertRaises(snap.SnapshotError):
            art.load(self.parent,self.digest)

    def test_interrupted_stage_and_retry(self):
        real=art.write_file
        def fail(fd,name,data,mode):
            real(fd,name,data,mode)
            raise OSError("injected write interruption")
        with patch.object(art,"write_file",side_effect=fail),self.assertRaises(snap.SnapshotError):
            self.publish()
        self.assertFalse(self.final.exists())
        self.assertEqual(list(self.parent.iterdir()),[])
        # Represents a process death before publication, leaving a private stage.
        abandoned=self.parent/(".stage-"+"a"*32)
        abandoned.mkdir(mode=0o700)
        (abandoned/"partial").write_bytes(b"partial")
        self.publish()
        self.assertFalse(abandoned.exists())
        self.assertEqual(art.load(self.parent,self.digest),self.snapshot)

    def test_failed_publication_fsync_not_reported_as_success(self):
        real=os.fsync
        def fail_after_rename(fd):
            if self.final.exists():
                raise OSError("injected parent fsync failure")
            return real(fd)
        with patch.object(art.os,"fsync",side_effect=fail_after_rename),self.assertRaises(snap.SnapshotError):
            self.publish()
        self.assertTrue(self.final.is_dir())
        self.assertTrue(self.publish()["reused"])
        self.assertEqual(art.load(self.parent,self.digest),self.snapshot)

    def test_concurrent_publishers_reuse_exact_artifact(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _: self.publish(),range(2)))
        self.assertEqual(sorted(r["reused"] for r in results),[False,True])
        self.assertEqual(list(self.parent.iterdir()),[self.final])

    def test_conflicting_final_and_stage_symlinks_not_followed(self):
        outside=Path(self.tmp.name)/"outside-dir"
        outside.mkdir(mode=0o700)
        marker=outside/"marker"
        marker.write_bytes(b"keep")
        self.final.symlink_to(outside,target_is_directory=True)
        with self.assertRaises(snap.SnapshotError):
            self.publish()
        self.final.unlink()
        stage=self.parent/(".stage-"+"b"*32)
        stage.symlink_to(outside,target_is_directory=True)
        with self.assertRaises(snap.SnapshotError):
            self.publish()
        self.assertEqual(marker.read_bytes(),b"keep")

    def test_bad_identity_and_private_parent(self):
        for value in ("../x","a"*63,"A"*64):
            with self.assertRaises(snap.SnapshotError):
                art.load(self.parent,value)
        self.parent.chmod(0o755)
        with self.assertRaises(snap.SnapshotError):
            self.publish()
        self.assertEqual(list(self.parent.iterdir()),[])


if __name__=="__main__":
    unittest.main()
