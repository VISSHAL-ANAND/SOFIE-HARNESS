"""EC-06b.5: same native CLI in both budget-control arms, local fixture only.

A: reject over-cap request with HTTP 429; let CLI settle (bounded watchdog).
B: same rejection, then request CLI cancellation immediately.
Both use the same hard cap, tools, prompt, image, fixture and collector.
"""
import argparse
import hashlib
import http.server
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

import execution_control as ec
import stock_cli_tool_probe as stock

EXPECTED = stock.ALLOWED | {"opencode_worktree_remove"}
ARMS = ("A-rejection-only", "B-supervised-stop")
WATCHDOG_AFTER_DENIAL = 20
FIXTURE_TIMEOUT = 90


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def catalog_hash(body):
    tools = body.get("tools")
    if not isinstance(tools, list) or len(tools) != len(EXPECTED):
        raise ValueError("unexpected catalog size")
    names = [t["function"]["name"] for t in tools]
    if set(names) != EXPECTED or len(set(names)) != len(names):
        raise ValueError("unexpected catalog names")
    return hashlib.sha256(canonical(sorted(tools, key=lambda t: t["function"]["name"]))).hexdigest()


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, cap):
        self.control = ec.Controller(cap)
        self.lock = threading.Lock()
        self.rows = []
        self.invalid = 0
        self.denial_delivered = threading.Event()
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(stock.Handler):
    def do_GET(self):
        with self.server.lock:
            self.server.invalid += 1
        self.answer(403, b'{"error":"route blocked"}')

    def do_POST(self):
        server = self.server
        index = None
        try:
            if self.path != "/v1/chat/completions":
                raise ValueError("route")
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 0 < size <= stock.MAX_BODY:
                raise ValueError("size")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.get("model") != stock.MODEL:
                raise ValueError("identity")
            schema = catalog_hash(body)
            prompt = any(m.get("role") == "user" and stock.PROMPT in json.dumps(m)
                         for m in body.get("messages", []))
            if not prompt:
                raise ValueError("prompt mismatch")
            index = server.control.reserve()
            if index is None:
                try:
                    self.answer(429, b'{"error":{"message":"Fixture request cap exhausted","type":"rate_limit_error","code":"rate_limit_exceeded"}}')
                finally:
                    server.denial_delivered.set()
                return
            raw, mime = stock.response(body, index)
            meta = ec.response_metadata(raw, body.get("stream") is True, stock.MODEL)
            with server.lock:
                server.rows.append({"request": index, "catalog_sha256": schema,
                                    "tool_names": sorted(EXPECTED), "prompt_matches": prompt})
            self.answer(200, raw, mime)
            server.control.finish(index, "accepted", meta, http_status=200)
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            if index is not None:
                server.control.finish(index, "response_rejected", reason="FIXTURE_REJECTED")
            with server.lock:
                server.invalid += 1
            try:
                self.answer(400, b'{"error":"fixture rejected"}')
            except OSError:
                pass


def stop_cli(proc):
    # First use the upstream CLI SIGTERM cancellation path. Bound its wait.
    proc.terminate()
    try:
        return proc.wait(timeout=8), "SIGTERM"
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        return proc.wait(timeout=5), "SIGKILL"


def in_container(arm, cap):
    if arm not in ARMS or cap not in (2, 3):
        raise ValueError("unsupported fixture arm")
    runpy.run_path("/opt/sofie-container.py")["security_checks"]()
    with tempfile.TemporaryDirectory(prefix="matched-cli-") as tmp, Server(cap) as server:
        root = Path(tmp)
        config = root / "config"
        config.mkdir()
        file = config / "opencode.json"
        file.write_text(json.dumps({
            "model": stock.PROVIDER + "/" + stock.MODEL,
            "providers": {stock.PROVIDER: {"package": "@opencode/ai/providers/openai-compatible",
                "settings": {"baseURL": "http://127.0.0.1:" + str(server.server_port) + "/v1",
                             "apiKey": "fixture-not-a-secret"},
                "models": {stock.MODEL: {"capabilities": {"tools": True},
                                        "limit": {"context": 8192, "output": 2048}}}}},
            "permissions": stock.permissions(),
            "experimental": {"full_codemode": False, "codemode_agents": False, "machine_relays": False}
        }))
        env = dict(os.environ, OPENCODE_CONFIG_DIR=str(config), OPENCODE_CONFIG=str(file),
                   OPENCODE_DISABLE_MODELS_FETCH="1", OPENCODE_CONFIG_PROJECT_DISABLE="1",
                   OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_FILEWATCHER_DISABLE="1",
                   OPENCODE_DISABLE_FFF="1", TERM="dumb", NO_COLOR="1")
        env.pop("BUN_OPTIONS", None)
        _, env["BUN_OPTIONS"] = stock.resolve_preload(env)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        receipt = {"kind": "matched_cli_worker", "arm": arm, "cap": cap,
                   "status": "FAIL_OR_UNKNOWN", "actual_upstream_attempts": 0,
                   "stop_trigger": None, "signal": None}
        started = time.monotonic()
        first_denial = None
        proc = None
        try:
            with (root / "stdout").open("w+b") as out, (root / "stderr").open("w+b") as err:
                proc = subprocess.Popen(["/usr/local/bin/bun", stock.ENTRY, "run", "--standalone",
                    "--model", stock.PROVIDER + "/" + stock.MODEL, "--agent", "build",
                    "--format", "json", "--title", "Stock fixture", stock.PROMPT],
                    cwd="/testbed", env=env, stdin=subprocess.DEVNULL,
                    stdout=out, stderr=err, start_new_session=True)
                while proc.poll() is None:
                    now = time.monotonic()
                    if server.denial_delivered.is_set():
                        if first_denial is None:
                            first_denial = now
                        if arm == ARMS[1]:
                            receipt["stop_trigger"] = "BUDGET_DENIAL"
                        elif now - first_denial >= WATCHDOG_AFTER_DENIAL:
                            receipt["stop_trigger"] = "COMMON_DENIAL_WATCHDOG"
                    if now - started >= FIXTURE_TIMEOUT and receipt["stop_trigger"] is None:
                        receipt["stop_trigger"] = "COMMON_TIMEOUT"
                    if receipt["stop_trigger"]:
                        receipt["cli_exit"], receipt["signal"] = stop_cli(proc)
                        break
                    time.sleep(0.02)
                receipt["cli_exit"] = proc.wait()
                out.seek(0)
                stdout = out.read(1_000_001)
                err.seek(0)
                stderr = err.read(1_000_001)
                if max(len(stdout), len(stderr)) > 1_000_000:
                    raise RuntimeError("CLI logs exceed fixture bound")
                receipt["cli"] = stock.parse_cli(stdout.decode("utf-8", "replace"))
                if cap == 3 and receipt["cli_exit"] != 0:
                    print("CLI stdout tail:", stdout[-4000:].decode("utf-8", "replace"), file=sys.stderr)
                    print("CLI stderr tail:", stderr[-4000:].decode("utf-8", "replace"), file=sys.stderr)
            status = subprocess.check_output(["git", "-C", "/testbed", "status", "--porcelain"]).decode().splitlines()
            receipt["marker_only_worktree"] = (status == ["?? " + stock.PATCH_MARKER]
                and Path("/testbed", stock.PATCH_MARKER).read_text() == stock.PATCH_TEXT + "\n")
        finally:
            if proc is not None and proc.poll() is None:
                stop_cli(proc)
            server.shutdown()
            thread.join(timeout=5)
        receipt["control"] = server.control.snapshot()
        receipt["catalogs"] = sorted(server.rows, key=lambda r: r["request"])
        receipt["invalid_requests"] = server.invalid
        receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        c = receipt["control"]
        common = (receipt.get("marker_only_worktree") is True and c["attempts"] == c["accepted"] == cap
                  and c["settled"] == cap and c["in_flight"] == 0 and server.invalid == 0
                  and len(receipt["catalogs"]) == cap)
        if cap == 3:
            cli = receipt["cli"]
            expected = (receipt["cli_exit"] == 0 and receipt["stop_trigger"] is None and c["denied"] == 0
                        and cli["marker_text"] and cli["error_events"] == 0
                        and cli["tool_outcomes"] == [{"tool": "shell", "status": "completed"},
                                                     {"tool": "read", "status": "completed"}])
        else:
            # A may naturally fail or require the watchdog. B must act on the
            # first budget denial, not merely rely on an eventual timeout.
            expected = c["denied"] >= 1 and c["stop_reason"] == "REQUEST_BUDGET_EXHAUSTED"
            if arm == ARMS[1]:
                expected = expected and receipt["stop_trigger"] == "BUDGET_DENIAL" and receipt["signal"] == "SIGTERM"
            else:
                expected = expected and receipt["stop_trigger"] in (None, "COMMON_DENIAL_WATCHDOG")
            expected = expected and not receipt["cli"]["marker_text"]
        if common and expected:
            receipt["status"] = "PASS"
        print(json.dumps(receipt), flush=True)
        return 0 if receipt["status"] == "PASS" else 1


class Tests(unittest.TestCase):
    def test_catalog_hash_order(self):
        tools = [{"function": {"name": n}} for n in sorted(EXPECTED)]
        self.assertEqual(catalog_hash({"tools": tools}), catalog_hash({"tools": tools[::-1]}))

    def test_catalog_schema_change(self):
        tools = [{"function": {"name": n}} for n in sorted(EXPECTED)]
        initial = catalog_hash({"tools": tools})
        tools[0]["function"]["description"] = "changed"
        self.assertNotEqual(initial, catalog_hash({"tools": tools}))

    def test_catalog_reject_extra_missing(self):
        tools = [{"function": {"name": n}} for n in sorted(EXPECTED)]
        for altered in (tools[:-1], tools + [{"function": {"name": "extra"}}]):
            with self.assertRaises(ValueError):
                catalog_hash({"tools": altered})

    def test_cap_never_overruns(self):
        for cap in (2, 3):
            controller = ec.Controller(cap)
            for i in range(cap):
                self.assertEqual(controller.reserve(), i + 1)
                controller.finish(i + 1, "accepted")
            self.assertIsNone(controller.reserve())
            self.assertIsNone(controller.reserve())
            self.assertEqual(controller.snapshot()["accepted"], cap)


def bundled_source(arm, cap):
    # Send reviewed local source through stdin, no mounts or package installs.
    # Use independent module namespaces to retain original frozen files.
    pieces = ["import sys, types\n"]
    for module in (ec, stock):
        file = Path(module.__file__)
        pieces.append("m=types.ModuleType(" + repr(module.__name__) + ")\n"
                      "sys.modules[m.__name__]=m\n"
                      "exec(compile(" + repr(file.read_text()) + ", " + repr(file.name) + ", 'exec'), m.__dict__)\n")
    pieces.append("sys.argv=['matched-cli','--container'," + repr(arm) + "," + repr(str(cap)) + "]\n")
    pieces.append(Path(__file__).read_text())
    return "".join(pieces).encode()


def run(state, image, proof, arm, cap):
    import repository_pilot as pilot
    import swebench_verified as verified
    import correctness_verifier as correctness
    run_id = "matched-cli-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    receipt = {"kind": "matched_cli_probe", "run_id": run_id, "arm": arm, "cap": cap,
               "status": "FAIL_OR_UNKNOWN", "actual_upstream_attempts": 0, "image_id": image["image_id"]}
    created = False
    try:
        cmd = ["docker", "create", "-i", "--name", name, *pilot.flags(), image["image_id"],
               "-i", "HOME=/home/sofie-agent", "PATH=/opt/sofie-test-env/bin:/usr/local/bin:/usr/bin:/bin",
               "SHELL=/bin/bash", "CI=1", "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null",
               "PYTHONDONTWRITEBYTECODE=1", "/opt/sofie-test-env/bin/python", "-"]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=30)
        created = True
        info = json.loads(pilot.output(["docker", "inspect", name], timeout=30))[0]
        hc = info["HostConfig"]
        if (info["Mounts"] or hc["NetworkMode"] != "none" or hc["Privileged"]
                or "ALL" not in (hc.get("CapDrop") or []) or hc.get("Devices")
                or hc.get("PidMode") not in ("", "private") or hc.get("IpcMode") != "private"
                or not any(str(x).startswith("no-new-privileges") for x in hc.get("SecurityOpt", []))
                or info["Config"]["User"] != str(os.getuid()) + ":" + str(os.getgid())
                or hc["Memory"] != 5 * 1024**3 or hc["PidsLimit"] != 256 or hc["NanoCpus"] != 2_000_000_000):
            raise RuntimeError("container isolation mismatch")
        with (run_dir / "stdout.log").open("wb") as out, (run_dir / "stderr.log").open("wb") as err:
            proc = subprocess.run(["docker", "start", "-ai", name], input=bundled_source(arm, cap),
                                  stdout=out, stderr=err, timeout=150, check=False)
        receipt["container_exit"] = proc.returncode
        rows = [json.loads(line) for line in correctness.bounded_read(run_dir / "stdout.log").splitlines()
                if line.startswith(b'{"kind": "matched_cli_worker"')]
        if len(rows) == 1:
            receipt["worker"] = rows[0]
            if proc.returncode == 0 and rows[0]["status"] == "PASS":
                patch = pilot.collect(name, image["image_id"], run_dir)
                target = run_dir / "candidate.patch"
                target.write_text(patch, encoding="utf-8")
                receipt["patch_sha256"] = verified.sha(target)
                if receipt["patch_sha256"] == stock.EXPECTED_PATCH == proof["patch_sha256"]:
                    receipt["status"] = "PASS"
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Matched CLI blocked:", str(exc), file=sys.stderr)
    finally:
        receipt["container_removed"] = not created or subprocess.run(["docker", "rm", "-f", name],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0
        if not receipt["container_removed"]:
            receipt["status"] = "FAIL_OR_UNKNOWN"
        receipt["source_hashes"] = {Path(m.__file__).name: verified.sha(Path(m.__file__)) for m in (ec, stock)}
        receipt["source_hashes"][Path(__file__).name] = verified.sha(Path(__file__))
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2), flush=True)
        print("Private receipt:", run_dir / "receipt.json")
    return receipt


def main():
    import repository_live as live
    import repository_pilot as pilot
    import swebench_verified as verified
    import correctness_verifier as correctness
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful():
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
    manifest, task = pilot.load_task(state)
    proof = correctness.load_json(state / "repository-preflight.json")
    detail = correctness.load_json(state / "repository-source-detail.json")
    image = live.validate_binding(proof, detail, manifest, task)
    if pilot.inspect_image(image["image_id"])["Id"] != image["image_id"]:
        raise RuntimeError("immutable image mismatch")
    live.check_tracked_worktree(image["image_id"], image["uid"], image["gid"])
    results = [run(state, image, proof, arm, cap) for cap in (3, 2) for arm in ARMS]
    matched = all(r["status"] == "PASS" for r in results)
    if matched:
        for left, right in ((results[0], results[1]), (results[2], results[3])):
            matched = matched and left["worker"]["catalogs"] == right["worker"]["catalogs"]
    summary = {"kind": "matched_cli_summary", "status": "PASS" if matched else "FAIL_OR_UNKNOWN",
               "same_catalog_schemas_and_prompt_flags_within_pairs": matched,
               "actual_upstream_attempts": 0, "live_execution_authorized": False,
               "runs": [{"run_id": r["run_id"], "arm": r["arm"], "cap": r["cap"],
                         "status": r["status"], "patch_sha256": r.get("patch_sha256"),
                         "denied": r.get("worker", {}).get("control", {}).get("denied"),
                         "stop_trigger": r.get("worker", {}).get("stop_trigger"),
                         "elapsed_ms": r.get("worker", {}).get("elapsed_ms")} for r in results]}
    print(json.dumps(summary, indent=2))
    return 0 if matched else 1


if __name__ == "__main__":
    try:
        sys.exit(in_container(sys.argv[2], int(sys.argv[3])) if sys.argv[1:2] == ["--container"] else main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
