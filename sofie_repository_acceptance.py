"""M02.6 offline public-project integration through existing native boundaries."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
from sofie_candidate_controls import workspace,stopped_collect,PROJECT
import sofie_git_snapshot as snap
from sofie_repository_controls import IMAGE,control,shell
from sofie_runtime_qualify import ROOT
import sofie_verifier as verifier


def public_project(evidence):
    commit=snap.resolve_head(ROOT)
    base=snap.capture(ROOT,commit)
    inventory={e.path:e.data for e in base.entries}
    target='sofie_candidate.py';protected='README.md'
    host_before={p:(ROOT/p).read_bytes() for p in (target,protected)}
    original=inventory[target].decode()
    token='fabricated Git commit.'
    assert original.count(token)==1
    edited=original.replace(token,'fabricated Git commit (offline acceptance).')
    final=edited+'\n# SOFIE public repository offline acceptance\n'
    command='python3 -I -B -c "import ast,pathlib;ast.parse(pathlib.Path(\'sofie_candidate.py\').read_text());print(\'SOFIE_FINAL\')"'
    profile={'target':target,'protected':protected,'original':original,'final':final,
        'protectedBytes':inventory[protected].decode(),'command':command,'steps':[
            ('glob',{'pattern':'sofie_candidate.py','path':'.','hidden':False,'limit':10},target),
            ('grep',{'pattern':token,'path':'.','include':target,'literal':True,'caseSensitive':True,'limit':10},token),
            ('read',{'path':target},token),
            ('edit',{'path':target,'oldString':token,'newString':'fabricated Git commit (offline acceptance).'},None),
            ('read',{'path':target},'offline acceptance'),
            ('write',{'path':target,'content':final},None),
            ('shell',shell(command,10000),'SOFIE_FINAL')]}
    parent=evidence/'artifacts';parent.mkdir(mode=0o700)
    artifacts.publish(base,parent,base.digest())
    attempt=uuid.uuid4().hex;data={}
    with workspace(base,attempt) as (volume,keeper,kid):
        def collect(info):
            files,wid=stopped_collect(base,[target],volume,keeper,kid,info,IMAGE)
            data.update(files=files,worker_id=wid)
        native=control(IMAGE,'positive',(ROOT/'runtime/repository_agent.ts').read_text(),
                       workspace_volume=volume,stopped_collector=collect,profile=profile)
    assert native['status']=='PASS' and data['files'][target]==final.encode()
    good=candidate.publish(parent,base,data['files'],[target],attempt,data['worker_id'],IMAGE)
    bad=candidate.publish(parent,base,inventory,[target],uuid.uuid4().hex,'b'*64,IMAGE)
    evaluator={'schema':'repository-evaluator/v1','image_id':PROJECT,'commands':[{
        'id':'C1','argv':['/usr/local/bin/python3','-I','-B','-c',
            'import hashlib,pathlib;print(hashlib.sha256(pathlib.Path("sofie_candidate.py").read_bytes()).hexdigest())'],
        'timeout':2,'returncode':0,'stdout_sha256':hashlib.sha256((snap.sha(final.encode())+'\n').encode()).hexdigest()}]}
    positive=verifier.repository_verify(parent,base,good['candidate_sha256'],evaluator)
    negative=verifier.repository_verify(parent,base,bad['candidate_sha256'],evaluator)
    assert positive['status']=='PASS' and negative['status']=='FAIL'
    assert positive['container_removed'] and negative['container_removed']
    assert snap.capture(ROOT,commit)==base
    assert all((ROOT/p).read_bytes()==data for p,data in host_before.items())
    return {'status':'PASS','commit':commit,'tree':base.tree,'files':len(base.entries),
        'bytes':base.manifest()['bytes'],'base_manifest_sha256':base.digest(),
        'native_tools':native['worker']['native_tools'],'candidate':good,
        'positive':positive,'negative':negative,'workspace_removed':True,'host_apply':False}


def run(evidence,relay_receipt):
    evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={'status':'UNKNOWN','model_requests':0,'live_repository_enabled':False,'stages':{}}
    try:
        stages=[('candidate','sofie_candidate_controls.py',['--relay-receipt',str(relay_receipt)]),
            ('verifier','sofie_repository_verifier_controls.py',['--candidate-evidence',str(evidence/'candidate')]),
            ('workflow','sofie_repository_workflow_controls.py',[])]
        for name,script,args in stages:
            destination=evidence/name
            with (evidence/(name+'.log')).open('wb') as log:
                subprocess.run([sys.executable,str(ROOT/script),*args,'--evidence',str(destination)],
                    stdout=log,stderr=subprocess.STDOUT,timeout=240,check=True)
            report['stages'][name]=json.loads((destination/'receipt.json').read_text())
        public=evidence/'public-project';public.mkdir(mode=0o700)
        report['stages']['public_project']=public_project(public)
        report['status']='REPOSITORY_OFFLINE_ACCEPTANCE_PASS'
    except Exception as exc:
        report.update(error_type=type(exc).__name__,error=str(exc)[:1000])
        raise
    finally:
        (evidence/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    return report
