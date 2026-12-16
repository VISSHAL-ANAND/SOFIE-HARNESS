"""EC-05: deterministic routing/admission tests and two native mock sessions.

No live inference. Reuse the frozen EC-01 local fixture and immutable image.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid

import model_routing as routing
import execution_control_probe as control
import repository_pilot as pilot
import repository_live as live
import swebench_verified as verified

CODE, THINK = "sofie-code-0", "sofie-think-0"


def profiles():
    # These numbers are deliberately synthetic, not discovered college quotas
    # or verified model context limits.
    return tuple(routing.Profile(a, True, True, routing.CAPABILITIES, 8192, 12, "fixture")
                 for a in (CODE, THINK))


def task(**changes):
    base = routing.Task(routing.CAPABILITIES, 4096, 3, routing.ALIASES, (CODE, THINK))
    return replace(base, **changes)


class Tests(unittest.TestCase):
    def test_preference(self):
        self.assertEqual(routing.select(task(), profiles())["selected"], CODE)
        self.assertEqual(routing.select(task(preferred=(THINK, CODE)), profiles())["selected"], THINK)

    def test_pinned_never_falls_back(self):
        p = profiles()
        blocked = routing.select(task(pinned=CODE), (replace(p[0], available=False), p[1]))
        self.assertIsNone(blocked["selected"])
        self.assertEqual(blocked["reason"], "PINNED_MODEL_INELIGIBLE")
        self.assertEqual(routing.select(task(pinned=THINK), p)["selected"], THINK)

    def test_budget_and_capability_fallback(self):
        p = profiles()
        for changed in (replace(p[0], remaining_requests=2), replace(p[0], available=False),
                        replace(p[0], capabilities=frozenset({"text"})),
                        replace(p[0], context_limit=2048), replace(p[0], enabled=False)):
            result = routing.select(task(), (changed, p[1]))
            self.assertEqual(result["selected"], THINK)
            self.assertTrue(result["rejected"][CODE])

    def test_unknown_fails_closed(self):
        p = profiles()
        for changes in ({"remaining_requests": None}, {"context_limit": None},
                        {"evidence_scope": "unverified"}, {"available": None}):
            result = routing.select(task(), tuple(replace(a, **changes) for a in p))
            self.assertEqual(result["status"], "BLOCKED")
            self.assertIsNone(result["selected"])

    def test_allowlist_and_missing(self):
        p = profiles()
        self.assertEqual(routing.select(task(allowed_models=frozenset({THINK}), preferred=(THINK,)), p)["selected"], THINK)
        self.assertEqual(routing.select(task(pinned=CODE), (p[1],))["rejected"][CODE], ["PROFILE_MISSING"])

    def test_invalid_policy(self):
        for t in (task(request_budget=0), task(context_tokens=True),
                  task(allowed_models=frozenset({"external"})),
                  task(preferred=(CODE, CODE)), task(pinned="external")):
            with self.assertRaises(ValueError):
                routing.select(t, profiles())
        with self.assertRaises(ValueError):
            routing.select(task(), profiles(), scope="live")
        with self.assertRaises(ValueError):
            routing.select(task(), (profiles()[0], profiles()[0]))

    def test_headroom_tie_break(self):
        p = profiles()
        self.assertEqual(routing.select(task(preferred=()), (p[0], replace(p[1], remaining_requests=20)))["selected"], THINK)
        self.assertEqual(routing.select(task(preferred=()), tuple(reversed(p)))["selected"], CODE)

    def test_atomic_reservation(self):
        allocator = routing.FixtureAllocator(profiles())
        with ThreadPoolExecutor(max_workers=8) as pool:
            decisions = list(pool.map(lambda n: allocator.admit("task-" + str(n), task()), range(16)))
        selected = [d for d in decisions if d["status"] == "SELECTED"]
        self.assertEqual(len(selected), 8)
        self.assertEqual(sum(d["reserved_requests"] for d in selected), 24)
        self.assertEqual(sum(d["selected"] == CODE for d in selected), 4)
        self.assertEqual(sum(d["selected"] == THINK for d in selected), 4)

    def test_duplicate_reservation(self):
        allocator = routing.FixtureAllocator(profiles())
        allocator.admit("same", task())
        with self.assertRaises(ValueError):
            allocator.admit("same", task())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        return 1
    if args.self_test:
        return 0
    if os.geteuid() == 0:
        raise RuntimeError("normal operator required")
    os.umask(0o077)
    verified.check()
    verified.require_package()
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("private state required")
    manifest, input_task = pilot.load_task(state)
    proof = json.loads((state / "repository-preflight.json").read_text())
    detail = json.loads((state / "repository-source-detail.json").read_text())
    image = live.validate_binding(proof, detail, manifest, input_task)
    if (pilot.inspect_image(manifest["official_image"])["Id"] != live.OFFICIAL_IMAGE or
            pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("immutable image identity changed")
    live.check_tracked_worktree(image["image_id"], image["uid"], image["gid"])
    run_dir = state / "runs" / ("routing-mock-" + uuid.uuid4().hex)
    run_dir.mkdir(mode=0o700)
    p = profiles()
    unavailable = (replace(p[0], remaining_requests=2), p[1])
    scenarios = [
        ("pinned_code", task(pinned=CODE), p, CODE),
        ("preferred_code_insufficient_budget", task(), unavailable, THINK),
        ("pinned_code_insufficient_budget", task(pinned=CODE), unavailable, None),
        ("both_context_unknown", task(), tuple(replace(a, context_limit=None) for a in p), None),
    ]
    receipt = {"kind": "model_routing_summary", "status": "FAIL_OR_UNKNOWN",
               "run_id": run_dir.name, "actual_upstream_attempts": 0,
               "profile_scope": "synthetic_fixture_only", "synthetic_context_limit": 8192,
               "synthetic_task_context_requirement": 4096, "image_id": image["image_id"],
               "source_hashes": {p.name: verified.sha(p) for p in (Path(__file__), Path(routing.__file__))},
               "scenarios": []}
    try:
        all_ok = True
        for label, policy, inventory, expected in scenarios:
            decision = routing.FixtureAllocator(inventory).admit(label, policy)
            row = {"scenario": label, "expected_model": expected, "decision": decision,
                   "native_worker_started": False}
            receipt["scenarios"].append(row)
            if decision["selected"] != expected:
                all_ok = False
                continue
            if expected is None:
                all_ok = all_ok and decision["status"] == "BLOCKED"
                continue
            row["native_worker_started"] = True
            result = control.run_fixture(state, input_task, image, decision["selected"], policy.request_budget)
            row.update(native_run_id=result["run_id"], native_status=result["status"],
                       native_model_alias=result["model_alias_fixture_only"],
                       patch_sha256=result.get("patch_sha256"),
                       accepted_requests=result["control"]["accepted"],
                       actual_upstream_attempts=result["actual_upstream_attempts"],
                       container_removed=result["container_removed"])
            all_ok = all_ok and (result["status"] == "PASS"
                and row["native_model_alias"] == expected
                and row["patch_sha256"] == proof["patch_sha256"]
                and row["accepted_requests"] == 3 and row["actual_upstream_attempts"] == 0
                and row["container_removed"])
        if all_ok:
            receipt["status"] = "PASS"
    finally:
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
