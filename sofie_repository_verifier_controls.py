#!/usr/bin/env python3
"""Credential-free M02.4 controls over an accepted stopped-worker artifact."""
import argparse
import hashlib
import json
from pathlib import Path
import uuid

import sofie_artifacts as artifacts
import sofie_candidate as candidate
import sofie_verifier as verifier


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidate-evidence',type=Path,required=True)
    p.add_argument('--evidence',type=Path,required=True)
    a=p.parse_args()
    a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={'status':'UNKNOWN','model_requests':0,'controls':{}}
    try:
        previous=json.loads((a.candidate_evidence/'receipt.json').read_text())
        assert previous['status']=='CANDIDATE_COLLECTION_PASS'
        pointer=previous['checks']['positive']['candidate']
        parent=a.candidate_evidence/'artifacts'
        base=artifacts.load(parent,pointer['base_manifest_sha256'])
        manifest={'schema':'repository-evaluator/v1','image_id':verifier.PROJECT_IMAGE,
                  'commands':[{'id':'C1','argv':['/usr/local/bin/python3','-I','-B','-c',
                      'import runpy;print(runpy.run_path("target.py")["VALUE"])'],
                      'timeout':2,'returncode':0,
                      'stdout_sha256':hashlib.sha256(b'SOFIE_FINAL\n').hexdigest()}]}
        good=pointer['candidate_sha256']
        bad=candidate.publish(parent,base,{e.path:e.data for e in base.entries},['target.py'],
                              uuid.uuid4().hex,'b'*64,verifier.PROJECT_IMAGE)['candidate_sha256']
        for label,digest,expected in [('positive',good,'PASS'),('negative',bad,'FAIL')]:
            result=verifier.repository_verify(parent,base,digest,manifest)
            report['controls'][label]=result
            assert result['status']==expected and result['container_removed'],label
        for label,script in [('timeout','import time;time.sleep(5)'),
                             ('background','import subprocess;subprocess.Popen(["sleep","5"])')]:
            uncertain={**manifest,'commands':[{**manifest['commands'][0],
                'argv':['/usr/local/bin/python3','-I','-c',script],'timeout':1}]}
            result=verifier.repository_verify(parent,base,good,uncertain)
            report['controls'][label]=result
            assert result['status']=='UNKNOWN' and result['container_removed'],label
        report['status']='REPOSITORY_VERIFIER_PASS'
    finally:
        (a.evidence/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
