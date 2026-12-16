"""Offline W6 harness checks; never enter live workflow or ask for credentials."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import sofie_acceptance as acceptance
import sofie_engine as engine
import sofie_live_acceptance as live
import sofie_repository as repository
import sofie_spec as spec
import sofie_verifier as verifier


class LiveAcceptanceTests(unittest.TestCase):
    def test_fixture_has_distinct_write_scopes_and_cumulative_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            view,manifest=live.prepare(root)
            self.assertEqual(view["analysis"]["order"],["T1","T2"])
            self.assertEqual(view["document"]["tasks"][0]["files"],["pricing.py"])
            self.assertEqual(view["document"]["tasks"][1]["files"],["invoice.py"])
            self.assertEqual(view["document"]["tasks"][1]["depends_on"],["T1"])
            self.assertEqual(repository.snapshot(root,list(live.SOURCE)),live.SOURCE)
            with self.assertRaises(verifier.VerificationError):
                verifier.validate_manifest(manifest,view)
            for stage in spec.STAGES:
                view=spec.approve(root,view["spec_id"],stage,view["sha256"])
            verifier.validate_manifest(manifest,view)
            self.assertEqual(len(verifier.cases(manifest,view,["T1"])),3)
            self.assertEqual(len(verifier.cases(manifest,view,["T1","T2"])),6)
            self.assertNotIn('"expected":',spec.task_prompt(view,view["document"]["tasks"][0]))

    def test_gate_requires_current_private_completed_deterministic_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"acceptance.json"
            row={"status":"PASS","stage":"COMPLETE","actual_upstream_attempts":0,
                 "environment":verifier.identity(),
                 "acceptance_source_sha256":hashlib.sha256(Path(acceptance.__file__).read_bytes()).hexdigest(),
                 "native_scope":{"status":"MOCK_PASS","container_removed":True,"actual_upstream_attempts":0},
                 "generic_verifier":{"status":"PASS",
                     "positive":{"status":"PASS","container_removed":True},
                     "negative":{"status":"FAIL","container_removed":True}},
                 "legacy_rest_regression":{"status":"PASS"}}
            def save():
                path.write_text(json.dumps(row))
                path.chmod(0o600)
            save()
            self.assertEqual(live.gate(path),hashlib.sha256(path.read_bytes()).hexdigest())
            row["generic_verifier"]["negative"]["status"]="PASS"
            save()
            with self.assertRaises(engine.AdmissionError):
                live.gate(path)
            row["generic_verifier"]["negative"]["status"]="FAIL"
            row["environment"]={}
            save()
            with self.assertRaises(engine.AdmissionError):
                live.gate(path)

    def test_gate_does_not_accept_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"target").write_text("{}")
            (root/"link").symlink_to(root/"target")
            with self.assertRaises(OSError):
                live.gate(root/"link")


if __name__=="__main__":
    unittest.main()
