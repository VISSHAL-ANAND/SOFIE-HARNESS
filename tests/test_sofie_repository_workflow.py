"""Repository pointers through the existing ledger; no candidate host execution."""
import ast
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

import sofie_candidate as candidate
import sofie_git_snapshot as snap
import sofie_verifier as verifier
import sofie_workflow as wf
from sofie_repository_controls import IMAGE
import test_sofie_scheduler as fixtures
source=fixtures.source


class RepositoryWorkflowTests(unittest.TestCase):
    def setUp(self):
        fixtures.SchedulerTests.setUp(self)
        def git(*args):
            subprocess.run(['git','-C',str(self.root),*args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        git('init','-q','--template=')
        git('add','app.py','helper.py')
        git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','base')
        self.base=snap.capture(self.root,snap.resolve_head(self.root))
        self.mapping={'schema':'repository-workflow-evaluator/v1','tasks':{}}
        for i,name in [(1,'first'),(2,'second')]:
            self.mapping['tasks']['T'+str(i)]={'requirements':['R'+str(i)],'evaluator':{
                'schema':'repository-evaluator/v1','image_id':verifier.PROJECT_IMAGE,'commands':[{
                    'id':'C'+str(i),'argv':['/usr/local/bin/python3','-I','-c',
                        'import runpy;print(runpy.run_path("app.py")["'+name+'"]())'],
                    'timeout':2,'returncode':0,'stdout_sha256':hashlib.sha256((str(i)+'\n').encode()).hexdigest()}]}}

    def make(self,budget=8):
        return wf.create(self.root,self.view,self.mapping,self.before,self.policy,verifier.identity(),budget,
                         repository_base=self.base)

    def reserve(self,rid,tid='T1',limit=2):
        return wf.reserve(self.root,rid,tid,wf.inspect(self.root,rid)['head'],verifier.identity(),limit)

    def receipt(self,res,a,b):
        files={e.path:e.data for e in self.base.entries};files['app.py']=source(a,b).encode()
        pointer=candidate.publish(self.root/'.sofie/artifacts',self.base,files,['app.py'],res['attempt_id'],
                                  'b'*64,IMAGE)
        return {'status':'REPOSITORY_CANDIDATE_READY','attempt_id':res['attempt_id'],'max_requests':res['allowance'],
            'candidate_sha256':pointer['candidate_sha256'],'worker_id':'b'*64,'image_id':IMAGE,
            'container_removed':True,'actual_upstream_attempts':1,
            'execution_control':{'attempts':1,'settled':1,'in_flight':0}}

    def oracle(self,parent,base,digest,manifest):
        # Parse fixture literals, never import candidate code on the host.
        files=candidate.load(parent,base,digest)[1]
        values={n.name:ast.literal_eval(n.body[0].value) for n in ast.parse(files['app.py']).body}
        checks=[]
        for c in manifest['commands']:
            name='first' if c['id']=='C1' else 'second'
            actual=hashlib.sha256((str(values[name])+'\n').encode()).hexdigest()
            checks.append({'id':c['id'],'status':'PASS' if actual==c['stdout_sha256'] else 'FAIL'})
        return {'status':'PASS' if all(c['status']=='PASS' for c in checks) else 'FAIL',
                'container_removed':True,'candidate_sha256':digest,'manifest_sha256':wf.digest(manifest),'checks':checks}

    def complete(self,rid,res,a,b,**changes):
        receipt={**self.receipt(res,a,b),**changes}
        with patch.object(verifier,'repository_verify',side_effect=self.oracle):
            return wf.complete(self.root,rid,res['attempt_id'],receipt)

    def test_durable_promotion_review_rewind_and_no_host_apply(self):
        rid=self.make();initial=wf.inspect(self.root,rid)['head']
        self.assertEqual(self.complete(rid,self.reserve(rid),1,0),'READY')
        self.assertEqual(self.complete(rid,self.reserve(rid,'T2'),1,2),'VERIFIED')
        row=wf.inspect(self.root,rid)
        self.assertNotIn('files',row['checkpoint']['payload'])
        self.assertEqual(row['artifact_schema'],'repository/v1')
        self.assertEqual(row['charged'],2)
        from sofie_engine import workflow_summary
        metrics=workflow_summary(row)['telemetry']
        self.assertEqual(metrics['budget']['complete_settled_requests'],2)
        self.assertEqual([x['verification']['status'] for x in metrics['attempts']],['PASS','PASS'])
        self.assertEqual([x['verification']['observed_cases'] for x in metrics['attempts']],[1,2])
        self.assertTrue(all(x['candidate_sha256'] for x in metrics['attempts']))
        self.assertIn('+    return 2',wf.review(self.root,rid)['diff'])
        self.assertEqual(len(wf.checkpoints(self.root,rid)),3)
        wf.rewind(self.root,rid,initial)
        self.assertEqual(wf.inspect(self.root,rid)['charged'],2)
        self.assertEqual((self.root/'app.py').read_text(),self.before['app.py'])

    def test_cumulative_regression_repair_and_bound(self):
        rid=self.make();self.complete(rid,self.reserve(rid),1,0)
        self.assertEqual(self.complete(rid,self.reserve(rid,'T2'),0,2),'READY')
        self.assertEqual(self.complete(rid,self.reserve(rid,'T2'),0,2),'FAILED')
        with self.assertRaises(wf.WorkflowError):self.reserve(rid,'T2')
        self.assertEqual(len(wf.checkpoints(self.root,rid)),2)

    def test_kill_recovery_and_failed_cleanup_retain_budget(self):
        for kind in ('kill','cleanup'):
            with self.subTest(kind=kind):
                rid=self.make();res=self.reserve(rid)
                if kind=='kill': self.assertEqual(wf.recover_inactive(self.root,rid),'RECOVERY_REQUIRED')
                else: self.assertEqual(self.complete(rid,res,1,0,container_removed=False),'RECOVERY_REQUIRED')
                self.assertEqual(wf.inspect(self.root,rid)['charged'],2)
                # Close uncertain test run directly only to isolate next case.
                with wf.transaction(self.root) as db:
                    db.execute("UPDATE ve_runs SET status='STALE' WHERE id=?",(rid,))

    def test_corrupted_artifact_never_promotes(self):
        rid=self.make();res=self.reserve(rid);receipt=self.receipt(res,1,0)
        path=self.root/'.sofie/artifacts'/('candidate-'+receipt['candidate_sha256'])/'changes/00000'
        path.write_bytes(b'corrupt')
        self.assertEqual(wf.complete(self.root,rid,res['attempt_id'],receipt),'RECOVERY_REQUIRED')
        self.assertEqual(len(wf.checkpoints(self.root,rid)),1)

    def test_budget_dependency_competing_and_stale(self):
        rid=self.make(budget=1)
        with self.assertRaises(wf.WorkflowError):self.reserve(rid,'T2')
        res=self.reserve(rid)
        with self.assertRaises(wf.WorkflowError):self.reserve(rid)
        self.assertEqual(self.complete(rid,res,1,0),'BLOCKED')
        with self.assertRaises(wf.WorkflowError):self.reserve(rid,'T2')
        (self.root/'app.py').write_text(source(5,5))
        with self.assertRaises(wf.WorkflowError):wf.review(self.root,rid)

    def test_schema3_migration_preserves_reserved_attempt(self):
        rid=fixtures.SchedulerTests.make(self);self.reserve(rid)
        with sqlite3.connect(self.root/'.sofie/state.sqlite3') as db:
            db.execute('ALTER TABLE ve_runs DROP COLUMN artifact_schema')
            db.execute('PRAGMA user_version=3')
        row=wf.inspect(self.root,rid)
        self.assertEqual(row['charged'],2)
        self.assertEqual(row['status'],'RUNNING')
        # Schema 3 could not contain repository workflows; reconstruct a bounded marker here.
        self.assertEqual(row['artifact_schema'],'bounded/v1')

    def test_repository_admission_uses_repository_byte_limits(self):
        self.before['app.py'] += '#'+'x'*9000+'\n'
        (self.root/'app.py').write_text(self.before['app.py'])
        subprocess.run(['git','-C',str(self.root),'add','app.py'],check=True)
        subprocess.run(['git','-C',str(self.root),'-c','user.name=Fixture','-c',
            'user.email=fixture@example.invalid','commit','-qm','larger source'],check=True)
        self.base=snap.capture(self.root,snap.resolve_head(self.root))
        rid=self.make()
        self.assertEqual(self.complete(rid,self.reserve(rid),1,0),'READY')
        self.assertNotIn('files',wf.inspect(self.root,rid)['checkpoint']['payload'])
