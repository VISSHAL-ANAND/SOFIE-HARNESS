"""M02.3 archive and content-addressed candidate controls, no Docker."""
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

import sofie_candidate as candidate
import sofie_git_snapshot as snap
import sofie_artifacts as artifacts

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL).decode().strip()

def fixture(root):
    git(root,"init","-q")
    (root/"src").mkdir()
    (root/"src/app.py").write_text("VALUE = 1\n")
    (root/"src/protected.py").write_text("KEEP = 1\n")
    git(root,"add",".")
    git(root,"-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","base")
    return snap.capture(root,snap.resolve_head(root))

def archive(files,*,extra=(),mode=0o644,omit_dir=False):
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode="w",format=tarfile.PAX_FORMAT) as tar:
        if not omit_dir:
            d=tarfile.TarInfo("src");d.type=tarfile.DIRTYPE;d.mode=0o755;tar.addfile(d)
        for name,data in files.items():
            m=tarfile.TarInfo(name);m.size=len(data);m.mode=mode
            tar.addfile(m,io.BytesIO(data))
        for m,data in extra:
            tar.addfile(m,io.BytesIO(data) if data is not None else None)
    return out.getvalue()

class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"repo";self.root.mkdir()
        self.base=fixture(self.root)
        self.files={e.path:e.data for e in self.base.entries}
        self.writable=["src/app.py"]
        self.parent=Path(self.tmp.name)/"artifacts";self.parent.mkdir(mode=0o700)
        self.binding=("a"*32,"b"*64,"sha256:"+"c"*64)

    def parse(self,raw):
        return candidate.archive_files(raw,self.base,self.writable)

    def test_publish_reload_and_preserve_host(self):
        new={**self.files,"src/app.py":b"VALUE = 2\n"}
        self.assertEqual(self.parse(archive(new)),new)
        artifacts.publish(self.base,self.parent,self.base.digest())
        r=candidate.publish(self.parent,self.base,new,self.writable,*self.binding)
        self.assertEqual(r["status"],"REVIEW_READY")
        self.assertEqual(r["changed_files"],self.writable)
        self.assertEqual(r["correctness"],"UNKNOWN")
        manifest,files,diff=candidate.load(self.parent,self.base,r["candidate_sha256"])
        self.assertEqual(files,new)
        self.assertIn(b"+VALUE = 2",diff)
        self.assertEqual(manifest["attempt_id"],self.binding[0])
        self.assertEqual((self.root/"src/app.py").read_bytes(),self.files["src/app.py"])
        self.assertEqual(candidate.publish(self.parent,self.base,new,self.writable,*self.binding),r)

    def test_wrong_attempt_changes_artifact_identity(self):
        first=candidate.publish(self.parent,self.base,self.files,self.writable,*self.binding)
        second=candidate.publish(self.parent,self.base,self.files,self.writable,"d"*32,*self.binding[1:])
        self.assertNotEqual(first["candidate_sha256"],second["candidate_sha256"])

    def test_reject_inventory_scope_modes(self):
        for raw in (archive({**self.files,"src/protected.py":b"changed"}),
                    archive({**self.files,"src/extra.py":b"x"}),
                    archive({"src/app.py":b"x"}),archive(self.files,mode=0o755),
                    archive(self.files,omit_dir=True),archive(self.files)+b"x"*512):
            with self.subTest(size=len(raw)),self.assertRaises(ValueError):
                self.parse(raw)

    def test_reject_link_special_traversal_duplicate(self):
        for name,kind in (("src/link",tarfile.SYMTYPE),("src/hard",tarfile.LNKTYPE),
                          ("src/fifo",tarfile.FIFOTYPE),("../escape",tarfile.REGTYPE),
                          ("src/app.py",tarfile.REGTYPE)):
            m=tarfile.TarInfo(name);m.type=kind;m.linkname="src/app.py" if kind in (tarfile.SYMTYPE,tarfile.LNKTYPE) else ""
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.parse(archive(self.files,extra=[(m,None)]))

    def test_reject_tampered_artifact(self):
        r=candidate.publish(self.parent,self.base,{**self.files,"src/app.py":b"VALUE=2\n"},self.writable,*self.binding)
        p=self.parent/("candidate-"+r["candidate_sha256"])/"changes"/"00000"
        p.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            candidate.load(self.parent,self.base,r["candidate_sha256"])

    def test_reject_wrong_binding_and_binary_change(self):
        with self.assertRaises(ValueError):
            candidate.publish(self.parent,self.base,self.files,self.writable,"bad",*self.binding[1:])
        with self.assertRaises(ValueError):
            candidate.publish(self.parent,self.base,{**self.files,"src/app.py":b"\0"},self.writable,*self.binding)
