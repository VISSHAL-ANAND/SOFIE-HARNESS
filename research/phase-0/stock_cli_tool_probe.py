"""EC-06b.4: native CLI coding-tool fixture with common deny-by-default policy.

Derived from the accepted stock_cli_probe.py; previous evidence stays frozen.
No live calls, no upstream edits, no image rebuild.
"""
import argparse
import hashlib
import http.server
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

MODEL = "sofie-code-0"
PROVIDER = "sofie-fixture"
PROMPT = "Run the existing harmless test and create the preflight marker, read the marker, then complete."
MARKER = "SOFIE_STOCK_CLI_OK"
ENTRY = "/opt/opencode/packages/cli/src/index.ts"
MAX_REQUESTS = 3
PATCH_MARKER = ".sofie-native-preflight.txt"
PATCH_TEXT = "SOFIE_NATIVE_SHELL_OK"
ALLOWED = {"read", "edit", "write", "glob", "grep", "shell"}
EXPECTED_PATCH = "3a4c12ecd23ac6f0cbdedf2f75118767a9271338df05afcad711cba875905273"
MAX_BODY = 262144


def permissions():
    return [{"action": "*", "resource": "*", "effect": "deny"},
            *[{"action": name, "resource": "*", "effect": "allow"}
              for name in ("read", "edit", "glob", "grep", "shell")],
            {"action": "external_directory", "resource": "*", "effect": "deny"}]


def response(body, index):
    if not isinstance(body, dict) or body.get("model") != MODEL:
        raise ValueError("model mismatch")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages or not all(isinstance(m, dict) for m in messages):
        raise ValueError("messages invalid")
    if index not in (1, 2, 3):
        raise ValueError("fixture step")
    names = {t["function"]["name"] for t in body.get("tools", [])}
    if not ALLOWED <= names:
        raise ValueError("required tool missing")
    feedback = [m for m in messages if m.get("role") == "tool"]
    if len(feedback) != index - 1 or any(m.get("tool_call_id") != "stock_call_" + str(i)
                                          for i, m in enumerate(feedback, 1)):
        raise ValueError("feedback mismatch")
    if index == 3 and PATCH_TEXT not in json.dumps(feedback[-1]):
        raise ValueError("marker feedback missing")
    base = {"id": "stock_fixture_" + str(index), "created": 1, "model": MODEL}
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    message = {"role": "assistant", "content": MARKER}
    finish = "stop"
    if index < 3:
        tool, args = (("shell", {"command": "python bin/test sympy/core/tests/test_basic.py && printf 'SOFIE_NATIVE_SHELL_OK\\n' > .sofie-native-preflight.txt", "timeout": 120000})
                      if index == 1 else ("read", {"path": PATCH_MARKER}))
        call = {"id": "stock_call_" + str(index), "type": "function",
                "function": {"name": tool, "arguments": json.dumps(args)}}
        if body.get("stream") is True:
            call["index"] = 0
        message = {"role": "assistant", "content": None, "tool_calls": [call]}
        finish = "tool_calls"
    if body.get("stream") is True:
        chunks = [{**base, "object": "chat.completion.chunk", "choices": [
            {"index": 0, "delta": message, "finish_reason": None}]},
            {**base, "object": "chat.completion.chunk", "choices": [
                {"index": 0, "delta": {}, "finish_reason": finish}]},
            {**base, "object": "chat.completion.chunk", "choices": [], "usage": usage}]
        return (b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks)
                + b"data: [DONE]\n\n"), "text/event-stream"
    return json.dumps({**base, "object": "chat.completion", "choices": [
        {"index": 0, "message": message, "finish_reason": finish}],
        "usage": usage}).encode(), "application/json"


class FixtureServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.lock = threading.Lock()
        self.attempts = 0
        self.accepted = []
        self.denied = 0
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, status, raw=b"", mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        with self.server.lock:
            self.server.denied += 1
        self.answer(403, b'{"error":"route blocked"}')

    def do_POST(self):
        server = self.server
        with server.lock:
            if self.path != "/v1/chat/completions" or server.attempts >= MAX_REQUESTS:
                server.denied += 1
                return self.answer(403, b'{"error":"route or budget blocked"}')
            server.attempts += 1
            index = server.attempts
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 0 < size <= MAX_BODY:
                raise ValueError("size")
            body = json.loads(self.rfile.read(size))
            raw, mime = response(body, index)
            prompt_seen = any(m.get("role") == "user" and PROMPT in json.dumps(m) for m in body["messages"])
            tools = body.get("tools") or []
            names = [t.get("function", {}).get("name") for t in tools if isinstance(t, dict)]
            safe_names = sorted(set(n for n in names if isinstance(n, str) and n.isascii()
                                    and n.replace("_", "").replace("-", "").isalnum() and len(n) <= 64))
            with server.lock:
                server.accepted.append({"request": index, "model_matches": True,
                                        "prompt_seen": prompt_seen, "stream": body.get("stream") is True,
                                        "tool_names": safe_names, "tool_count": len(tools)})
            self.answer(200, raw, mime)
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            with server.lock:
                server.denied += 1
            self.answer(400, b'{"error":"fixture rejected"}')


def version_matches(stdout):
    # The pinned unbundled CLI renders "opencode vlocal". A release
    # build may render its semantic version instead. Neither replaces
    # the immutable image and source revision checks.
    return stdout.strip() in ("opencode vlocal", "opencode v2.5.1", "local", "2.5.1")


def parse_cli(stdout):
    events = []
    for line in stdout.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(row, dict):
            events.append(row)
    text = "".join(row.get("part", {}).get("text", "") for row in events
                   if row.get("type") == "text" and isinstance(row.get("part"), dict)
                   and isinstance(row["part"].get("text"), str))
    return {"marker_text": text.strip() == MARKER,
            "error_events": sum(r.get("type") == "error" for r in events),
            "tool_events": sum(r.get("type") == "tool_use" for r in events),
            "tool_outcomes": [{"tool": r.get("part", {}).get("tool"), "status": r.get("part", {}).get("state", {}).get("status")} for r in events if r.get("type") == "tool_use"],
            "step_finish_events": sum(r.get("type") == "step_finish" for r in events)}


def preload_options(path):
    """Require installed preload inside the pinned image's dependency tree."""
    if not isinstance(path, str) or not path.startswith("/opt/opencode/") or any(ch.isspace() for ch in path):
        raise ValueError("unexpected Solid preload path")
    if not Path(path).is_file():
        raise ValueError("Solid preload missing")
    return "--preload=" + path


def resolve_preload(env):
    # Resolve from CLI package (its declared dependency), not the task repo.
    # BUN_OPTIONS is inherited by standalone's selfCommand() child, which
    # otherwise relaunches Bun without explicit CLI flags.
    proc = subprocess.run(["/usr/local/bin/bun", "-e",
        'console.log(Bun.resolveSync("@opentui/solid/preload", "/opt/opencode/packages/cli"))'],
        cwd="/opt/opencode/packages/cli", env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
    if proc.returncode != 0:
        print("Solid preload resolution stderr:", proc.stderr.decode("utf-8", "replace")[-4000:], file=sys.stderr)
        raise RuntimeError("cannot resolve installed upstream Solid preload")
    path = proc.stdout.decode("utf-8").strip()
    options = preload_options(path)
    return path, options


def in_container():
    # Existing trusted image guard: user, capabilities, loopback, clean baseline.
    runpy.run_path("/opt/sofie-container.py")["security_checks"]()
    with tempfile.TemporaryDirectory(prefix="stock-cli-") as tmp, FixtureServer() as server:
        root = Path(tmp)
        config = root / "config"
        config.mkdir()
        file = config / "opencode.json"
        file.write_text(json.dumps({
            "model": PROVIDER + "/" + MODEL,
            "providers": {PROVIDER: {"package": "@opencode/ai/providers/openai-compatible",
                "settings": {"baseURL": "http://127.0.0.1:" + str(server.server_port) + "/v1",
                             "apiKey": "fixture-not-a-secret"},
                "models": {MODEL: {"capabilities": {"tools": True},
                                   "limit": {"context": 8192, "output": 2048}}}}},
            "permissions": permissions(),
            "experimental": {"full_codemode": False, "codemode_agents": False, "machine_relays": False}
        }))
        env = dict(os.environ, OPENCODE_CONFIG_DIR=str(config), OPENCODE_CONFIG=str(file),
                   OPENCODE_DISABLE_MODELS_FETCH="1", OPENCODE_CONFIG_PROJECT_DISABLE="1",
                   OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_FILEWATCHER_DISABLE="1",
                   OPENCODE_DISABLE_FFF="1", TERM="dumb", NO_COLOR="1")
        env.pop("BUN_OPTIONS", None)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        receipt = {"kind": "stock_cli_tool_container_probe", "status": "FAIL_OR_UNKNOWN",
                   "network": "loopback_only", "uid": os.geteuid(),
                   "entrypoint_sha256": hashlib.sha256(Path(ENTRY).read_bytes()).hexdigest(),
                   "checks": [], "actual_upstream_attempts": 0}
        try:
            preload, env["BUN_OPTIONS"] = resolve_preload(env)
            receipt["solid_preload"] = {"path": preload, "sha256": hashlib.sha256(Path(preload).read_bytes()).hexdigest(),
                                        "method": "inherited_BUN_OPTIONS"}
            checks = [("version", ["--version"]), ("run_help", ["run", "--help"]),
                      ("model_catalog", ["models", "--standalone"]),
                      ("tool_run", ["run", "--standalone", "--model", PROVIDER + "/" + MODEL,
                                    "--agent", "build", "--format", "json", "--title", "Stock fixture", PROMPT])]
            for label, args in checks:
                started = time.monotonic()
                try:
                    proc = subprocess.run(["/usr/local/bin/bun", ENTRY, *args], cwd="/testbed",
                        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, timeout=90, check=False)
                except subprocess.TimeoutExpired:
                    receipt["checks"].append({"name": label, "status": "TIMEOUT"})
                    break
                stdout = proc.stdout.decode("utf-8", "replace")
                stderr = proc.stderr.decode("utf-8", "replace")
                row = {"name": label, "exit": proc.returncode,
                       "elapsed_ms": round((time.monotonic() - started) * 1000, 2)}
                if label == "version":
                    # Pinned unbundled source deliberately reports "local".
                    ok = version_matches(stdout)
                    row["reported_version"] = stdout.strip() if ok else None
                elif label == "run_help":
                    ok = all(flag in stdout for flag in ("--model", "--format", "--standalone"))
                elif label == "model_catalog":
                    ok = PROVIDER + "/" + MODEL in stdout.splitlines()
                else:
                    row.update(parse_cli(stdout))
                    ok = (row["marker_text"] and row["error_events"] == 0 and row["tool_events"] == 2
                          and row["tool_outcomes"] == [{"tool": "shell", "status": "completed"}, {"tool": "read", "status": "completed"}]
                          and row["step_finish_events"] >= 1 and any(r["prompt_seen"] for r in server.accepted))
                row["status"] = "PASS" if proc.returncode == 0 and ok else "FAIL_OR_UNKNOWN"
                receipt["checks"].append(row)
                if row["status"] != "PASS":
                    # Local fixture only; store diagnostics in private host log.
                    print("CLI diagnostic stdout tail:", stdout[-4000:], file=sys.stderr)
                    print("CLI diagnostic stderr tail:", stderr[-4000:], file=sys.stderr)
                    break
            status = subprocess.check_output(["git", "-C", "/testbed", "status", "--porcelain"]).decode().splitlines()
            marker_ok = (status == ["?? " + PATCH_MARKER] and Path("/testbed", PATCH_MARKER).is_file()
                         and Path("/testbed", PATCH_MARKER).read_text() == PATCH_TEXT + "\n")
            receipt["marker_only_worktree"] = marker_ok
            if len(receipt["checks"]) == 4 and all(r["status"] == "PASS" for r in receipt["checks"]) and marker_ok:
                receipt["status"] = "PASS"
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            receipt["startup_error_type"] = type(exc).__name__
            print("CLI startup blocked:", str(exc), file=sys.stderr)
        finally:
            server.shutdown()
            thread.join(timeout=5)
        receipt["fixture_requests"] = server.attempts
        receipt["fixture_accepted"] = sorted(server.accepted, key=lambda r: r["request"])
        receipt["fixture_denied"] = server.denied
        if (server.attempts != MAX_REQUESTS or server.denied or
                len(server.accepted) != server.attempts):
            receipt["status"] = "FAIL_OR_UNKNOWN"
        print(json.dumps(receipt), flush=True)
        return 0 if receipt["status"] == "PASS" else 1


class Tests(unittest.TestCase):
    def body(self, step=1, stream=True):
        return {"model": MODEL, "stream": stream,
                "tools": [{"function": {"name": name}} for name in ALLOWED],
                "messages": [{"role": "user", "content": PROMPT}] +
                [{"role": "tool", "tool_call_id": "stock_call_" + str(i),
                  "content": PATCH_TEXT if i == 2 else "success"} for i in range(1, step)]}

    def test_shell_and_read_sequence(self):
        for i, tool in ((1, "shell"), (2, "read")):
            raw, mime = response(self.body(i, False), i)
            row = json.loads(raw)["choices"][0]
            self.assertEqual(row["message"]["tool_calls"][0]["function"]["name"], tool)
            self.assertEqual(row["finish_reason"], "tool_calls")

    def test_final_requires_marker(self):
        body = self.body(3)
        raw, mime = response(body, 3)
        self.assertIn(MARKER.encode(), raw)
        body["messages"][-1]["content"] = "missing"
        with self.assertRaises(ValueError):
            response(body, 3)

    def test_identity_and_catalog(self):
        body = self.body()
        body["model"] = "other"
        with self.assertRaises(ValueError):
            response(body, 1)
        body = self.body()
        body["tools"] = []
        with self.assertRaises(ValueError):
            response(body, 1)

    def test_permissions(self):
        rows = permissions()
        self.assertEqual(rows[0], {"action": "*", "resource": "*", "effect": "deny"})
        self.assertEqual(rows[-1]["action"], "external_directory")
        self.assertEqual({r["action"] for r in rows if r["effect"] == "allow"},
                         {"read", "edit", "glob", "grep", "shell"})

    def test_tool_events(self):
        result = parse_cli(json.dumps({"type": "tool_use", "part": {"tool": "read", "state": {"status": "completed"}}}))
        self.assertEqual(result["tool_outcomes"], [{"tool": "read", "status": "completed"}])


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
    run_id = "stock-cli-tool-preflight-" + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    receipt = {"kind": "stock_cli_tool_preflight", "run_id": run_id, "status": "FAIL_OR_UNKNOWN",
               "image_id": image["image_id"], "upstream_source_revision": verified.OPENCODE,
               "actual_upstream_attempts": 0, "live_execution_authorized": False,
               "source_sha256": verified.sha(Path(__file__))}
    created = False
    try:
        cmd = ["docker", "create", "-i", "--name", name, *pilot.flags(), image["image_id"],
               "-i", "HOME=/home/sofie-agent", "PATH=/opt/sofie-test-env/bin:/usr/local/bin:/usr/bin:/bin",
               "SHELL=/bin/bash", "CI=1", "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null",
               "PYTHONDONTWRITEBYTECODE=1", "/opt/sofie-test-env/bin/python", "-", "--container"]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=30)
        created = True
        info = json.loads(pilot.output(["docker", "inspect", name], timeout=30))[0]
        hc = info["HostConfig"]
        if (info["Mounts"] or hc["NetworkMode"] != "none" or hc["Privileged"]
                or "ALL" not in (hc.get("CapDrop") or []) or hc.get("Devices")
                or hc.get("PidMode") not in ("", "private") or hc.get("IpcMode") != "private"
                or not any(str(x).startswith("no-new-privileges") for x in hc.get("SecurityOpt", []))
                or info["Config"]["User"] != str(os.getuid()) + ":" + str(os.getgid())
                or hc["Memory"] != 5 * 1024**3 or hc["PidsLimit"] != 256
                or hc["NanoCpus"] != 2_000_000_000):
            raise RuntimeError("container isolation mismatch")
        with (run_dir / "stdout.log").open("wb") as out, (run_dir / "stderr.log").open("wb") as err:
            proc = subprocess.run(["docker", "start", "-ai", name], input=Path(__file__).read_bytes(),
                                  stdout=out, stderr=err, timeout=420, check=False)
        receipt["container_exit"] = proc.returncode
        raw = correctness.bounded_read(run_dir / "stdout.log", 1_000_000)
        rows = [json.loads(line) for line in raw.splitlines() if line.startswith(b'{"kind": "stock_cli_tool_container_probe"')]
        if len(rows) == 1:
            receipt["worker"] = rows[0]
            if proc.returncode == 0 and rows[0]["status"] == "PASS":
                patch = pilot.collect(name, image["image_id"], run_dir)
                target = run_dir / "candidate.patch"
                target.write_text(patch, encoding="utf-8")
                receipt["patch_sha256"] = verified.sha(target)
                receipt["same_marker_patch"] = receipt["patch_sha256"] == proof["patch_sha256"] == EXPECTED_PATCH
                receipt["catalog_matches_sdk_six"] = all(set(row["tool_names"]) == ALLOWED for row in rows[0]["fixture_accepted"])
                if receipt["same_marker_patch"]:
                    receipt["status"] = "PASS"
        if receipt["status"] != "PASS":
            # No live credentials; fixture diagnostics are retained privately.
            print("Stock CLI preflight blocked. Inspect private stderr.log for startup errors.")
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("BLOCKED:", str(exc), file=sys.stderr)
    finally:
        receipt["container_removed"] = not created or subprocess.run(
            ["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=30).returncode == 0
        if not receipt["container_removed"]:
            receipt["status"] = "FAIL_OR_UNKNOWN"
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
        print("Private CLI diagnostics:", run_dir / "stderr.log")
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(in_container() if sys.argv[1:] == ["--container"] else main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
