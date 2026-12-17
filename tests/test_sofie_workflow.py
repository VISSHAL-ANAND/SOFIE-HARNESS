"""W1: deterministic ledger, migration, concurrency and recovery contracts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import sofie
import sofie_engine as engine
import sofie_spec as spec
import sofie_workflow as wf
import sofie_verifier as verifier


def document():
    return {
        "summary":"Two dependent tasks","assumptions":[],"issues":[],
        "requirements":[{"id":"R1","actor":"User","statement":"First operation","acceptance":"Expected first value"},
                        {"id":"R2","actor":"User","statement":"Second operation","acceptance":"Expected second value"}],
        "design":[{"id":"D1","requirements":["R1","R2"],"approach":"Separate functions","risks":[]}],
        "tasks":[{"id":"T1","title":"First","requirements":["R1"],"depends_on":[],"files":["app.py"],
                  "instructions":"Implement first","checks":[{"requirement":"R1","method":"First example"}]},
                 {"id":"T2","title":"Second","requirements":["R2"],"depends_on":["T1"],"files":["app.py"],
                  "instructions":"Implement second","checks":[{"requirement":"R2","method":"Second example"}]}]}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        sofie.init(self.root)
        self.sid=sofie.create_session(self.root,"Implement two functions","sofie-code-0")
        self.source={"app.py":"x = 1\n"}
        (self.root/"app.py").write_text(self.source["app.py"])
        view=spec.create(self.root,sofie.get_session(self.root,self.sid),["app.py"],document())
        for stage in spec.STAGES:
            view=spec.approve(self.root,self.sid,stage,view["sha256"])
        self.view=view
        self.policy=engine.ExecutionPolicy("sofie-code-0").receipt()
        self.identity=verifier.identity()
        self.manifest={"schema_version":1,"adapter":verifier.ADAPTER,"spec_sha256":view["sha256"],
            "checks":[{"id":"C"+str(i),"task_id":"T"+str(i),"requirement_id":"R"+str(i),
                       "module":"app","function":"operation","kind":"example","args":[i],
                       "kwargs":{},"expected":i} for i in (1,2)]}

    def make(self,budget=16):
        return wf.create(self.root,self.view,self.manifest,self.source,self.policy,self.identity,budget)

    def reserve(self,rid,task="T1",limit=8):
        head=wf.inspect(self.root,rid)["head"]
        return wf.reserve(self.root,rid,task,head,self.identity,limit)

    def receipt(self,n):
        return {"actual_upstream_attempts":n,"execution_control":{"attempts":n,"settled":n,"in_flight":0},
                "container_removed":True}

    def test_schema_migration_preserves_legacy_session(self):
        # Reconstruct a real schema-1 state by removing only the new tables.
        path=self.root/".sofie/state.sqlite3"
        with sqlite3.connect(path) as db:
            for name in ("ve_events","ve_attempts","ve_checkpoints","ve_runs"):
                db.execute("DROP TABLE "+name)
            db.execute("PRAGMA user_version=1")
        before=self.sid
        self.assertEqual(sofie.get_session(self.root,before)["task"],"Implement two functions")
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],wf.SCHEMA)
            self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE name='ve_runs'").fetchone())
        self.assertEqual(sofie.get_session(self.root,before)["status"],"PENDING")

    def test_intermediate_schema_migration_preserves_reservations(self):
        rid=self.make()
        self.reserve(rid)
        path=self.root/".sofie/state.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE ve_runs DROP COLUMN artifact_schema")
            db.execute("ALTER TABLE ve_runs DROP COLUMN epoch")
            db.execute("ALTER TABLE ve_attempts DROP COLUMN epoch")
            db.execute("PRAGMA user_version=2")
        row=wf.inspect(self.root,rid)
        self.assertEqual(row["charged"],8)
        self.assertEqual(row["epoch"],0)
        self.assertEqual(row["attempts"][0]["epoch"],0)
        self.assertEqual(row["status"],"RUNNING")

    def test_migration_rollback(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("PRAGMA user_version=1")
        # An intentionally conflicting schema must not partially migrate.
        db.execute("CREATE TABLE ve_checkpoints(x)")
        db.commit()
        with self.assertRaises(sqlite3.Error):
            wf.migrate(db)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],1)
        self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='ve_runs'").fetchone())

    def test_invalid_manifest_rejected_before_run(self):
        self.manifest["checks"].pop()
        with self.assertRaises(verifier.VerificationError):
            self.make()
        with wf.transaction(self.root) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ve_runs").fetchone()[0],0)

    def test_single_open_run_and_dependency_order(self):
        rid=self.make()
        with self.assertRaises(wf.WorkflowError):
            self.make()
        with self.assertRaises(wf.WorkflowError):
            self.reserve(rid,"T2")
        row=wf.inspect(self.root,rid)
        self.assertEqual(row["remaining"],16)
        self.assertEqual(row["checkpoint"]["payload"]["files"],self.source)
        self.assertEqual(row["checkpoint"]["evidence"]["verified_tasks"],[])

    def test_atomic_reservation_concurrent(self):
        rid=self.make(5)
        head=wf.inspect(self.root,rid)["head"]
        def try_reserve():
            try:
                return wf.reserve(self.root,rid,"T1",head,self.identity)
            except wf.WorkflowError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:try_reserve(),range(2)))
        accepted=[r for r in results if r is not None]
        self.assertEqual(len(accepted),1)
        self.assertEqual(accepted[0]["allowance"],5)
        self.assertEqual(wf.inspect(self.root,rid)["remaining"],0)

    def test_one_bounded_repair_refunds_settled_usage(self):
        rid=self.make(10)
        first=self.reserve(rid)
        self.assertEqual(wf.settle_failed(self.root,rid,first["attempt_id"],observed_fail=True,
                                         receipt=self.receipt(3)),"READY")
        self.assertEqual(wf.inspect(self.root,rid)["remaining"],7)
        second=self.reserve(rid)
        self.assertEqual(second["allowance"],7)
        self.assertEqual(wf.settle_failed(self.root,rid,second["attempt_id"],observed_fail=True,
                                         receipt=self.receipt(2)),"FAILED")
        self.assertEqual(wf.inspect(self.root,rid)["charged"],5)
        with self.assertRaises(wf.WorkflowError):
            self.reserve(rid)

    def test_unknown_keeps_reservation_and_blocks_retry(self):
        rid=self.make()
        attempt=self.reserve(rid)
        receipt=self.receipt(2)
        receipt["container_removed"]=False
        self.assertEqual(wf.settle_failed(self.root,rid,attempt["attempt_id"],observed_fail=True,
                                         receipt=receipt),"RECOVERY_REQUIRED")
        self.assertEqual(wf.inspect(self.root,rid)["charged"],8)
        with self.assertRaises(wf.WorkflowError):
            self.reserve(rid)
        with self.assertRaises(wf.WorkflowError):
            self.make()

    def test_restart_recovery_requires_inactive_lock(self):
        rid=self.make()
        self.reserve(rid)
        with sofie.session_lock(self.root,self.sid):
            with self.assertRaises(sofie.SofieError):
                wf.recover_inactive(self.root,rid)
        self.assertEqual(wf.recover_inactive(self.root,rid),"RECOVERY_REQUIRED")
        row=wf.inspect(self.root,rid)
        self.assertEqual(row["charged"],8)
        self.assertEqual(row["attempts"][0]["status"],"RECOVERY_REQUIRED")

    def test_stale_source_and_environment_block_reservation(self):
        rid=self.make()
        head=wf.inspect(self.root,rid)["head"]
        with self.assertRaises(wf.WorkflowError):
            wf.reserve(self.root,rid,"T1",head,{"fixture":"changed"})
        (self.root/"app.py").write_text("x = 2\n")
        with self.assertRaises(wf.WorkflowError):
            self.reserve(rid)
        self.assertEqual(wf.inspect(self.root,rid)["charged"],0)

    def test_stale_revision_and_checkpoint_tampering(self):
        rid=self.make()
        changed=document()
        changed["summary"]="Revised"
        spec.revise(self.root,self.sid,changed)
        with self.assertRaises(wf.WorkflowError):
            self.reserve(rid)
        with wf.transaction(self.root) as db:
            db.execute("UPDATE ve_checkpoints SET evidence='{}' WHERE run_id=?",(rid,))
        with self.assertRaises(wf.WorkflowError):
            wf.inspect(self.root,rid)


if __name__=="__main__":
    unittest.main()
