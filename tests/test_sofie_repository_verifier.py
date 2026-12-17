"""Repository oracle binding, fail-closed parsing, and protected expectations."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_verifier as verifier
from test_sofie_candidate import fixture


class RepositoryVerifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)/'repo';root.mkdir()
        self.base=fixture(root)
        self.parent=Path(self.tmp.name)/'artifacts';self.parent.mkdir(mode=0o700)
        artifacts.publish(self.base,self.parent,self.base.digest())
        self.pointer=candidate.publish(self.parent,self.base,{e.path:e.data for e in self.base.entries},
            ['src/app.py'],'a'*32,'b'*64,verifier.PROJECT_IMAGE)['candidate_sha256']
        self.manifest={'schema':'repository-evaluator/v1','image_id':verifier.PROJECT_IMAGE,
            'commands':[{'id':'C1','argv':['/usr/local/bin/python3','-c','print(1)'],
                'timeout':1,'returncode':0,'stdout_sha256':hashlib.sha256(b'1\n').hexdigest()}]}

    def run_observation(self,rows,removed=True):
        seen=[]
        def transport(name,payload,*args):
            seen.append(json.loads(payload))
            return json.dumps({'kind':'sofie_repository_observations_v1','rows':rows}).encode()
        with patch.object(verifier,'worker_transport',side_effect=transport),patch.object(verifier.subprocess,'run') as cleanup:
            cleanup.return_value.returncode=0 if removed else 1
            result=verifier.repository_verify(self.parent,self.base,self.pointer,self.manifest)
        self.assertNotIn('stdout_sha256',json.dumps(seen))
        return result

    def test_exact_binding_and_host_comparison(self):
        row={'id':'C1','kind':'command','returncode':0,'stdout_sha256':self.manifest['commands'][0]['stdout_sha256']}
        result=self.run_observation([row])
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['candidate_sha256'],self.pointer)
        self.assertEqual(self.run_observation([{**row,'stdout_sha256':'0'*64}])['status'],'FAIL')

    def test_incomplete_unknown_and_failed_cleanup_never_pass(self):
        for rows in ([],[{'id':'C1','kind':'unknown'}],[{'id':'C2','kind':'command','returncode':0,'stdout_sha256':'0'*64}]):
            self.assertEqual(self.run_observation(rows)['status'],'UNKNOWN')
        self.assertEqual(self.run_observation([],removed=False)['reason'],'CLEANUP_UNCONFIRMED')

    def test_unqualified_image_and_corruption_rejected_before_execution(self):
        self.manifest['image_id']='sha256:'+'0'*64
        with self.assertRaises(ValueError):
            verifier.repository_verify(self.parent,self.base,self.pointer,self.manifest)
        self.manifest['image_id']=verifier.PROJECT_IMAGE
        (self.parent/('candidate-'+self.pointer)/'manifest.json').write_text('{}\n')
        with self.assertRaises(ValueError):
            verifier.repository_verify(self.parent,self.base,self.pointer,self.manifest)
