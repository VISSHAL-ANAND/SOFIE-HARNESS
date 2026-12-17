#!/usr/bin/env python3
"""M02.5 real SQLite promotion plus independent Docker evaluator controls.

Reuse the deterministic scheduler fixture and existing admission/recovery tests.
No inference and no candidate code execution on the host.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

import sofie_workflow as wf


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence',type=Path,required=True)
    a=p.parse_args();a.evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
    sys.path.insert(0,str(Path(__file__).resolve().parent/'tests'))
    from test_sofie_repository_workflow import RepositoryWorkflowTests
    fixture=RepositoryWorkflowTests()
    report={'status':'UNKNOWN','model_requests':0,'steps':[]}
    try:
        fixture.setUp()
        rid=fixture.make();initial=wf.inspect(fixture.root,rid)['head']
        for tid,first,second,expected in [('T1',1,0,'READY'),('T2',0,2,'READY'),('T2',1,2,'VERIFIED')]:
            reservation=fixture.reserve(rid,tid)
            receipt=fixture.receipt(reservation,first,second)
            status=wf.complete(fixture.root,rid,reservation['attempt_id'],receipt)
            report['steps'].append({'task':tid,'status':status,'candidate_sha256':receipt['candidate_sha256']})
            assert status==expected,(tid,status)
        row=wf.inspect(fixture.root,rid)
        assert len(wf.checkpoints(fixture.root,rid))==3 and row['charged']==3
        assert wf.review(fixture.root,rid)['project_modified'] is False
        wf.rewind(fixture.root,rid,initial)
        assert wf.inspect(fixture.root,rid)['charged']==3
        report.update(status='REPOSITORY_WORKFLOW_PASS',run_id=rid,checkpoints=3,
                      charged_fixture_requests=3,private_rewind=True,host_apply=False)
        shutil.copytree(fixture.root,a.evidence/'project')
    finally:
        fixture.doCleanups()
        (a.evidence/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))


if __name__=='__main__':main()
