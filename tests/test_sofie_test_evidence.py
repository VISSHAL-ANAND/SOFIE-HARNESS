import io
import json
import unittest
from datetime import datetime,timezone
from pathlib import Path
import tempfile
import contextlib
import sofie_test_evidence as e

class TestEvidenceTests(unittest.TestCase):
    def test_pass_fail_skip_subtest_and_not_run(self):
        class Fixture(unittest.TestCase):
            def test_ok(self): pass
            def test_bad(self):
                with self.subTest(data="private-subtest-canary"):
                    self.fail("private-error-canary")
            @unittest.skip("private-skip-canary")
            def test_skip(self): pass
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(Fixture)
        planned=e.inventory(suite)+["test_fixture.Fixture.test_absent"]
        result=unittest.TextTestRunner(stream=io.StringIO(),resultclass=e.RecordingResult).run(suite)
        report=e.report(result,planned,{"commit":"a"*40},datetime.now(timezone.utc).isoformat())
        self.assertEqual(report["status"],"FAIL")
        self.assertEqual(report["summary"]["case_status_counts"],{"PASS":1,"FAIL":1,"SKIP":1,"NOT_RUN":1})
        self.assertNotIn("canary",json.dumps(report))

    def test_export_digest_and_no_overwrite(self):
        class Fixture(unittest.TestCase):
            def test_ok(self): pass
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(Fixture)
        planned=e.inventory(suite)
        result=unittest.TextTestRunner(stream=io.StringIO(),resultclass=e.RecordingResult).run(suite)
        report=e.report(result,planned,{"commit":"a"*40},datetime.now(timezone.utc).isoformat())
        self.assertEqual(report["status"],"PASS")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"report.json"
            stream=io.StringIO()
            with contextlib.redirect_stdout(stream):
                e.save_and_emit(report,path)
            self.assertEqual(json.loads(path.read_text()),report)
            self.assertIn("SOFIE_TEST_SHA256 "+e.digest(report),stream.getvalue())
            with self.assertRaises(FileExistsError):
                e.save_and_emit(report,path)
