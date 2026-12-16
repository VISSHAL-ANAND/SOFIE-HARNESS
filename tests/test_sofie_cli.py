"""Offline acceptance tests for Phase 1 local preview; no real network."""
import contextlib
import io
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import sofie


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        sofie.init(self.root)

    def test_init_and_private_state(self):
        self.assertEqual(sofie.init(self.root)["status"], "ALREADY_INITIALIZED")
        self.assertEqual((self.root / ".sofie").stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / ".sofie/state.sqlite3").stat().st_mode & 0o777, 0o600)

    def test_nested_project_discovery(self):
        child = self.root / "nested"
        child.mkdir()
        self.assertEqual(sofie.project_root(child), self.root)

    def test_session_roundtrip(self):
        sid = sofie.create_session(self.root, "Implement a parser", sofie.MODELS[0])
        row = sofie.get_session(self.root, sid)
        self.assertEqual(row["status"], "PENDING")
        self.assertEqual(sofie.sessions(self.root)[0]["id"], sid)
        self.assertEqual([r["state"] for r in row["events"]], ["PENDING"])

    def test_unapproved_model_and_empty_task(self):
        for task, model in (("task", "external"), ("  ", sofie.MODELS[0])):
            with self.assertRaises(sofie.SofieError):
                sofie.create_session(self.root, task, model)
        self.assertEqual(sofie.sessions(self.root), [])

    def test_plan_persistence_not_verified(self):
        sid = sofie.create_session(self.root, "Design a parser", sofie.MODELS[1])
        row = sofie.plan_session(self.root, sid, "fixture-key",
                                 provider=lambda task, model, key: "Proposed tests and design")
        self.assertEqual(row["status"], "PLAN_READY")
        self.assertEqual(row["plan"], "Proposed tests and design")
        self.assertEqual([r["state"] for r in row["events"]], ["PENDING", "PLANNING", "PLAN_READY"])
        self.assertNotIn(b"fixture-key", (self.root / ".sofie/state.sqlite3").read_bytes())
        with self.assertRaises(sofie.SofieError):
            sofie.plan_session(self.root, sid, "fixture-key", provider=lambda *args: "duplicate")

    def test_failed_plan_can_retry(self):
        sid = sofie.create_session(self.root, "Design a parser", sofie.MODELS[0])
        def fail(*args):
            raise sofie.SofieError("fixture failure")
        with self.assertRaises(sofie.SofieError):
            sofie.plan_session(self.root, sid, "fixture-key", provider=fail)
        self.assertEqual(sofie.get_session(self.root, sid)["status"], "FAILED")
        self.assertEqual(sofie.plan_session(self.root, sid, "fixture-key",
                         provider=lambda *args: "plan")["status"], "PLAN_READY")

    def test_recovery_requires_inactive_session(self):
        sid = sofie.create_session(self.root, "task", sofie.MODELS[0])
        sofie.transition(self.root, sid, ("PENDING",), "PLANNING")
        with sofie.session_lock(self.root, sid):
            with self.assertRaises(sofie.SofieError):
                sofie.recover_session(self.root, sid)
        self.assertEqual(sofie.recover_session(self.root, sid)["status"], "INTERRUPTED")

    def test_cli_json_status(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sofie.main(["--project", str(self.root), "status"]), 0)
        self.assertEqual(json.loads(out.getvalue())["coding_execution"], "ISOLATED_CANDIDATE_PREVIEW")


class GatewayTests(unittest.TestCase):
    def fake(self, model, finish="stop"):
        result = {"model": model, "choices": [{"finish_reason": finish,
                  "message": {"role": "assistant", "content": "proposed plan"}}]}
        response = io.BytesIO(json.dumps(result).encode())
        response.status = 200
        return response

    def test_fixed_gateway_request(self):
        with patch("sofie.urllib.request.build_opener") as build:
            build.return_value.open.return_value = self.fake(sofie.MODELS[0])
            self.assertEqual(sofie.request_plan("task", sofie.MODELS[0], "fixture-key"), "proposed plan")
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, sofie.ENDPOINT)
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(json.loads(req.data)["max_tokens"], sofie.MAX_OUTPUT)
            self.assertEqual(build.call_args.args[0].proxies, {})

    def test_wrong_model_or_incomplete_response_rejected(self):
        for model, finish in (("external", "stop"), (sofie.MODELS[0], "length")):
            with patch("sofie.urllib.request.build_opener") as build:
                build.return_value.open.return_value = self.fake(model, finish)
                with self.assertRaises(sofie.SofieError):
                    sofie.request_plan("task", sofie.MODELS[0], "fixture-key")

    def test_redirect_blocked(self):
        with self.assertRaises(sofie.SofieError):
            sofie.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com/")


if __name__ == "__main__":
    unittest.main()
