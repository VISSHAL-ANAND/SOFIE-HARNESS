"""M01.3: local synthetic disclosure controls; no real credentials or network."""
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

import sofie
import sofie_artifacts as art
import sofie_disclosure as disclose
import sofie_git_snapshot as snap


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"repo"
        self.root.mkdir()
        self.git("init","-q","--object-format=sha1")
        self.git("config","user.name","Fixture")
        self.git("config","user.email","fixture@example.invalid")
        self.op="a"*32
        self.model=sofie.MODELS[0]

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.root),*args],
                 env=snap.git_environment(),stderr=subprocess.DEVNULL,timeout=10)

    def capture(self,files):
        for name,data in files.items():
            target=self.root/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data)
        self.git("add","-A")
        self.git("commit","--allow-empty","-qm","synthetic")
        return snap.capture(self.root,self.git("rev-parse","HEAD").decode().strip())

    def test_review_shows_complete_binding_before_confirm(self):
        s=self.capture({"app.py":b"print(123)\n"})
        seen=[]
        def show(report):
            self.assertFalse(report["disclosure_authorized"])
            self.assertEqual(report["manifest"],s.manifest())
            self.assertEqual(report["endpoint"],sofie.ENDPOINT)
            seen.append(report)
        def confirm(challenge):
            self.assertEqual(len(seen),1)
            self.assertEqual(challenge,disclose.challenge(seen[0]))
            return challenge
        g=disclose.authorize(s,self.model,self.op,present=show,confirm=confirm)
        self.assertEqual(disclose.assert_authorized(s,g,self.model,self.op)["status"],"AUTHORIZED_SCOPE")

    def test_local_export_is_not_disclosure(self):
        s=self.capture({"app.py":b"x=1\n"})
        parent=Path(self.tmp.name)/"store"
        parent.mkdir(mode=0o700)
        receipt=art.publish(s,parent,s.digest())
        self.assertFalse(receipt["disclosure_authorized"])
        self.assertFalse(disclose.review(s,self.model,self.op)["disclosure_authorized"])
        with self.assertRaises(snap.SnapshotError):
            disclose.assert_authorized(s,None,self.model,self.op)

    def test_detect_synthetic_secrets_without_exposing_values(self):
        canaries=[
            b"-----BEGIN "+b"PRIVATE KEY-----",
            b"AK"+"IA".encode()+b"Z"*16,
            b"gh"+"p_".encode()+b"Z"*36,
            b"sk"+b"-"+b"Z"*25,
            b'api_key = "'+b"Z"*24+b'"',
            b"https://user:"+b"Z"*24+b"@example.invalid",
        ]
        s=self.capture({f"fixture{i}.txt":value for i,value in enumerate(canaries)})
        report=disclose.review(s,self.model,self.op)
        self.assertEqual(report["status"],"BLOCKED")
        self.assertGreaterEqual(report["finding_count"],len(canaries))
        output=json.dumps(report)
        for value in canaries:
            self.assertNotIn(value.decode(),output)
        def forbidden(_):
            self.fail("A blocked source must not reach confirmation")
        with self.assertRaises(snap.SnapshotError):
            disclose.authorize(s,self.model,self.op,present=lambda _:None,confirm=forbidden)

    def test_opaque_binary_lfs_and_extra_exclusions_block(self):
        s=self.capture({"src/app.py":b"x=1\n","src/data.bin":b"\0\xff",
                        "assets/large.txt":b"version https://git-lfs.github.com/spec/v1\n"})
        r=disclose.screen(s,["src/app.py"])
        self.assertEqual({x["rule"] for x in r["findings"]},
                         {"MANAGED_PATH_EXCLUSION","OPAQUE_CONTENT","UNRESOLVED_LFS_POINTER"})
        with self.assertRaises(snap.SnapshotError):
            disclose.screen(s,["../src"])

    def test_grant_is_exact_source_operation_policy_model_and_operator(self):
        s=self.capture({"app.py":b"x=1\n"})
        g=disclose.authorize(s,self.model,self.op,present=lambda _:None,confirm=lambda x:x)
        for model,op,exclusions in ((sofie.MODELS[1],self.op,[]),(self.model,"b"*32,[]),
                                    (self.model,self.op,["other.py"])):
            with self.assertRaises(snap.SnapshotError):
                disclose.assert_authorized(s,g,model,op,exclusions)
        for altered in (replace(g,operator_uid=os.getuid()+1),replace(g,endpoint="https://example.invalid"),
                        replace(g,expires_monotonic=0)):
            with self.assertRaises(snap.SnapshotError):
                disclose.assert_authorized(s,altered,self.model,self.op)
        changed=self.capture({"app.py":b"x=2\n"})
        with self.assertRaises(snap.SnapshotError):
            disclose.assert_authorized(changed,g,self.model,self.op)
        with self.assertRaises(snap.SnapshotError):
            disclose.review(s,"external-model",self.op)

    def test_confirmation_cannot_be_generic_or_missing(self):
        s=self.capture({"app.py":b"x=1\n"})
        for value in ("YES","",None):
            with self.assertRaises(snap.SnapshotError):
                disclose.authorize(s,self.model,self.op,present=lambda _:None,confirm=lambda _:value)

    def test_truncated_findings_still_block(self):
        s=self.capture({"one.txt":b"\0","two.txt":b"\0"})
        with patch.object(disclose,"MAX_FINDINGS",1):
            report=disclose.screen(s)
        self.assertEqual(report["finding_count"],2)
        self.assertTrue(report["findings_truncated"])
        self.assertEqual(report["status"],"BLOCKED")

    def test_cli_disclosure_preview_no_source_values(self):
        s=self.capture({"app.py":b"print('private-source-marker')\n"})
        parent=Path(self.tmp.name)/"store"
        parent.mkdir(mode=0o700)
        art.publish(s,parent,s.digest())
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["repo","disclosure","--artifact",s.digest(),"--store",str(parent)]),0)
        report=json.loads(out.getvalue())
        self.assertEqual(report["status"],"SCREEN_CLEAR")
        self.assertFalse(report["disclosure_authorized"])
        self.assertNotIn("private-source-marker",out.getvalue())


if __name__=="__main__":
    unittest.main()
