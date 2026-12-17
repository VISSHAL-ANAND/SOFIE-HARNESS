"""Phase 1 candidate builder: explicit source snapshots, no generated code execution."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
from email.message import Message

HERE = Path(__file__).resolve().parent
# Reuse the qualified bounded protocol implementation, not benchmark orchestration.
sys.path.insert(0, str(HERE / "research" / "phase-0"))
import coding_pilot as protocol
from runtime.resource_limits import ResourceLimits
import live_sdk_relay as transport
from runtime import product_relay as controlled

IMAGE = "sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785"
WORKSPACE = "/tmp/sofie-product"
ADAPTER = "/opt/opencode/packages/sdk/test/sofie-product.ts"
CAP = 8
OUTPUT_CAP = controlled.OUTPUT_CAP
WORKER_TIMEOUT = 420
MAX_FILE = 8192
MARKER = "# SOFIE_NATIVE_PRODUCT_FIXTURE\n"
READ_MARKER = "# SOFIE_READ_ONLY_FIXTURE\n"


SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java",
                   ".c", ".h", ".cpp", ".hpp", ".md", ".html", ".css"}
BLOCKED_PARTS = {"node_modules", "vendor", "dist", "build", "secrets", "credentials",
                 "keys", "venv", "__pycache__", "target"}


def approved_files(files):
    if not 1 <= len(files) <= 12 or len(set(files)) != len(files):
        raise ValueError("Select one to twelve distinct relative source files.")
    for name in files:
        if not isinstance(name, str) or len(name) > 180:
            raise ValueError("Invalid source path.")
        parts = name.split("/")
        if (len(parts) > 8 or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", p)
                                  or p.lower() in BLOCKED_PARTS for p in parts)
                or Path(name).suffix.lower() not in SOURCE_SUFFIXES
                or re.search(r"(?:^|[_.-])(secret|credential|password|token|api[_-]?key|private[_-]?key)s?(?:[_.-]|$)",
                             parts[-1], re.I)):
            raise ValueError("Source path is outside the supported scope: " + name)
    if any(a != b and b.startswith(a + "/") for a in files for b in files):
        raise ValueError("Conflicting source paths.")
    return list(files)


def write_scope(files, writable=None):
    names = approved_files(files)
    writes = approved_files(names if writable is None else writable)
    if not set(writes) <= set(names):
        raise ValueError("Write scope exceeds read scope.")
    return writes


def strict_scope_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("Ambiguous duplicate JSON key.")
            result[key]=value
        return result
    def invalid(_):
        raise ValueError("Nonfinite JSON value.")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)


def validate_scoped_response(raw, stream, files, writable):
    """Apply the frozen protocol guard, then narrow mutation authority.

    The additional guard reassembles only the already validated native calls.
    No tool schema or path interpretation is widened.
    """
    writes = write_scope(files, writable)
    count = protocol.validate_response(raw, stream, Path(WORKSPACE), files)
    calls = {}
    if stream:
        for line in raw.splitlines():
            if not line.startswith(b"data:"):
                continue
            value = line[5:].strip()
            if value == b"[DONE]":
                break
            if not value:
                continue
            for choice in strict_scope_json(value).get("choices", []):
                for item in (choice.get("delta") or {}).get("tool_calls") or []:
                    call = calls.setdefault(item["index"], ["", ""])
                    fn = item.get("function") or {}
                    call[0] += fn.get("name") or ""
                    call[1] += fn.get("arguments") or ""
    else:
        items = strict_scope_json(raw)["choices"][0]["message"].get("tool_calls") or []
        calls = {i: [item["function"]["name"],item["function"]["arguments"]]
                 for i,item in enumerate(items)}
    if len(calls) != count:
        raise ValueError("Scope guard call inventory mismatch.")
    allowed = set(writes) | {"./"+p for p in writes} | {str(Path(WORKSPACE)/p) for p in writes}
    for name,args in calls.values():
        path = strict_scope_json(args)["path"]
        if name != "read" and path not in allowed:
            raise ValueError("Mutation outside approved write scope.")
    return count


def assert_preserved(candidates, initial, files, writable):
    if set(candidates) != set(files):
        raise ValueError("Candidate inventory mismatch.")
    if sum(len(v) for v in candidates.values()) > 65536:
        raise ValueError("Candidate aggregate byte bound.")
    for name in set(files)-set(writable):
        if candidates[name] != initial[name].encode():
            raise ValueError("Read-only source was modified.")


def output_file(raw, name):
    # Never extract an arbitrary worker archive to the host.
    if len(raw) > 65536:
        raise ValueError("candidate archive exceeds bound")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tf:
        members = tf.getmembers()
        if len(members) != 1:
            raise ValueError("unexpected candidate archive")
        m = members[0]
        if m.name != name or not m.isfile() or not 0 <= m.size <= MAX_FILE:
            raise ValueError("unsafe candidate entry")
        data = tf.extractfile(m).read(MAX_FILE + 1)
        if len(data) != m.size or b"\0" in data:
            raise ValueError("invalid candidate content")
        data.decode("utf-8")
        return data


class Mock:
    def __init__(self, model, filename, read_only=None):
        self.model, self.filename = model, filename
        self.read_only = read_only
        self.step = 0

    def open(self, request, timeout=None):
        body = json.loads(request.data)
        feedback = [m for m in body["messages"] if m["role"] == "tool"]
        step = self.step
        self.step += 1
        if body["model"] != self.model or len(feedback) != step or step > 3:
            raise ValueError("preflight fixture mismatch")
        if step == 1 and self.read_only and "SOFIE_READ_ONLY_FIXTURE" not in json.dumps(feedback[-1]):
            raise ValueError("Read-only mock feedback mismatch.")
        if step == 3 and "SOFIE_NATIVE_PRODUCT_FIXTURE" not in json.dumps(feedback[-1]):
            raise ValueError("preflight fixture mismatch")
        message = {"role": "assistant", "content": "Candidate ready"}
        finish = "stop"
        if step < 3:
            name = "write" if step == 1 else "read"
            args = {"path": self.read_only if step == 0 and self.read_only else self.filename}
            if step == 1:
                args["content"] = MARKER
            call = {"id": "product_fixture_" + str(step), "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)}}
            if body["stream"]:
                call["index"] = 0
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
            finish = "tool_calls"
        base = {"id": "fixture_" + str(step), "model": self.model, "created": 1}
        if body["stream"]:
            items = [{**base, "object": "chat.completion.chunk",
                      "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                     {**base, "object": "chat.completion.chunk",
                      "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]
            raw = b"".join(b"data: " + json.dumps(item).encode() + b"\n\n" for item in items) + b"data: [DONE]\n\n"
            mime = "text/event-stream"
        else:
            raw = json.dumps({**base, "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}]}).encode()
            mime = "application/json"
        response = io.BytesIO(raw)
        response.headers = Message()
        response.headers["Content-Type"] = mime
        return response


BOOT = r"""
import base64, hashlib, json, os, pathlib, stat, subprocess, sys
assert os.geteuid() != 0
status = dict(line.split(':',1) for line in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in line)
assert int(status['CapEff'].strip(),16) == 0 and status['NoNewPrivs'].strip() == '1'
assert set(os.listdir('/sys/class/net')) == {'lo'}
assert not pathlib.Path('/var/run/docker.sock').exists()
assert not pathlib.Path('/run/docker.sock').exists()
assert not any(k in os.environ for k in ('SOFIE_API_KEY','OPENAI_API_KEY','HF_TOKEN','GITHUB_TOKEN'))
root = pathlib.Path('/tmp/sofie-product')
root.mkdir(mode=0o700)
data = json.loads(pathlib.Path('/relay/input.json').read_text())
for name in data['files']:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data.get('initial', {}).get(name, ''), encoding='utf-8')
os.chdir('/opt/opencode/packages/sdk')
result = subprocess.run(['/usr/local/bin/bun','run',
    '/opt/opencode/packages/sdk/test/sofie-product.ts','/relay/api.sock',sys.argv[1],
    str(root),'/relay/input.json'], check=False)
if result.returncode != 0:
    sys.exit(1)
# Trusted wrapper runs only after the SDK process returns. No generated code
# is executed. Use directory-relative no-follow opens and bounded reads.
fd = os.open(str(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
try:
    expected = set(data['files'])
    expected_dirs = {str(parent) for name in expected for parent in pathlib.PurePosixPath(name).parents
                     if str(parent) != '.'}
    observed, observed_dirs = set(), set()
    for folder, dirs, names in os.walk(root, followlinks=False):
        for d in dirs:
            path = pathlib.Path(folder) / d
            if path.is_symlink():
                raise ValueError('unexpected symlink directory')
            observed_dirs.add(str(path.relative_to(root)))
        for name in names:
            observed.add(str((pathlib.Path(folder) / name).relative_to(root)))
    if observed != expected or observed_dirs != expected_dirs:
        raise ValueError('unexpected candidate workspace entries')
    entries = []
    for name in data['files']:
        parent_fd = os.dup(fd)
        try:
            parts = name.split('/')
            for part in parts[:-1]:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
                os.close(parent_fd)
                parent_fd = next_fd
            item = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
        with os.fdopen(item, 'rb') as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or not 0 <= meta.st_size <= 8192:
                raise ValueError('unsafe candidate file')
            payload = stream.read(8193)
            if len(payload) != meta.st_size or b'\0' in payload:
                raise ValueError('invalid candidate size/content')
            payload.decode('utf-8')
        if name not in data['write_files'] and payload != data.get('initial', {}).get(name, '').encode():
            raise ValueError('read-only source modified')
        entries.append({'name': name, 'size': len(payload),
            'sha256': hashlib.sha256(payload).hexdigest(),
            'base64': base64.b64encode(payload).decode('ascii')})
    print(json.dumps({'kind':'sofie_candidate_export_v1','files':entries}), flush=True)
finally:
    os.close(fd)
"""


def assert_isolation(info, relay, adapter):
    hc = info["HostConfig"]
    expected = {"/relay": relay.resolve(), ADAPTER: adapter.resolve()}
    mounts = info["Mounts"]
    if (info["Image"] != IMAGE or hc["NetworkMode"] != "none" or hc["Privileged"]
            or "ALL" not in (hc.get("CapDrop") or []) or hc.get("CapAdd") or hc.get("Devices") or hc.get("DeviceRequests")
            or hc.get("PidMode") not in ("", "private") or hc.get("IpcMode") != "private"
            or not any(x in ("no-new-privileges","no-new-privileges:true") for x in (hc.get("SecurityOpt") or []))
            or any("unconfined" in x for x in (hc.get("SecurityOpt") or []))
            or info["Config"]["User"] != str(os.getuid()) + ":" + str(os.getgid())
            or hc["Memory"] != 5 * 1024**3 or hc["MemorySwap"] != 5 * 1024**3 or hc["PidsLimit"] != 256
            or hc["NanoCpus"] != 2_000_000_000 or len(mounts) != 2
            or any(m["RW"] or expected.get(m["Destination"]) != Path(m["Source"]).resolve()
                   for m in mounts)):
        raise ValueError("worker isolation mismatch")


def decode_candidates(rows, files):
    """Validate the bounded worker artifact envelope; never execute its contents."""
    files = approved_files(files)
    if len(rows) != 1 or not isinstance(rows[0], dict) or rows[0].get("kind") != "sofie_candidate_export_v1":
        raise ValueError("missing or duplicate candidate envelope; inspect private worker.log")
    entries = rows[0].get("files")
    if not isinstance(entries, list) or len(entries) != len(files):
        raise ValueError("candidate inventory mismatch")
    result = {}
    for row in entries:
        if not isinstance(row, dict) or set(row) != {"name", "size", "sha256", "base64"}:
            raise ValueError("invalid candidate record")
        name = row["name"]
        if not isinstance(name, str) or name not in files or name in result:
            raise ValueError("unexpected or duplicate candidate name")
        encoded = row["base64"]
        if (type(row["size"]) is not int or not 0 <= row["size"] <= MAX_FILE
                or not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_FILE + 2) // 3)):
            raise ValueError("candidate content bound")
        try:
            payload = base64.b64decode(encoded, validate=True)
            payload.decode("utf-8")
        except (ValueError, UnicodeError) as exc:
            raise ValueError("invalid candidate encoding") from exc
        if (len(payload) != row["size"] or b"\0" in payload
                or hashlib.sha256(payload).hexdigest() != row["sha256"]):
            raise ValueError("candidate hash or size mismatch")
        result[name] = payload
    if set(result) != set(files):
        raise ValueError("candidate inventory mismatch")
    return result


def source_identity():
    paths = [Path(__file__), HERE / "runtime" / "product_agent.ts",
             Path(protocol.__file__), Path(transport.__file__),
             Path(controlled.__file__), Path(controlled.ec.__file__), Path(controlled.projection.__file__),
             HERE / "runtime" / "resource_limits.py", HERE / "runtime" / "context_audit.py"]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def mock_qualified(root, session_id, files, writable=None):
    writes = write_scope(files, writable)
    state = root / ".sofie" / "builds"
    if state.is_symlink() or not state.is_dir() or state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        return False
    expected = source_identity()
    for p in state.glob("*/receipt.json"):
        try:
            if p.is_symlink() or p.parent.is_symlink() or p.stat().st_size > 262144:
                continue
            row = json.loads(p.read_text())
            if (row.get("session_id") == session_id and row.get("mode") == "MOCK"
                    and row.get("status") == "MOCK_PASS" and row.get("image") == IMAGE
                    and row.get("files") == files and row.get("write_files", files) == writes
                    and row.get("container_removed") is True
                    and row.get("source_hashes") == expected
                    and row.get("actual_upstream_attempts") == 0
                    and row.get("resource_limits") is None):
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def build(root, session, files, key=None, *, initial=None, context_mode="verbatim",
          writable=None, request_limit=CAP, attempt_id=None, resource_limits=None):
    # Scoped workflows always start from an approved complete snapshot.
    files = approved_files(files)
    mock = key is None
    if resource_limits is not None and (not mock or not isinstance(resource_limits,ResourceLimits)):
        raise ValueError("Resource-controlled native runtime is mock-only.")
    writes = write_scope(files, writable)
    if attempt_id is not None and (mock or not isinstance(attempt_id, str) or not re.fullmatch(r"[a-f0-9]{32}", attempt_id)):
        raise ValueError("Invalid workflow attempt identity.")
    if type(request_limit) is not int or not 1 <= request_limit <= CAP or (mock and resource_limits is None and request_limit != CAP):
        raise ValueError("Invalid runtime request limit.")
    if not mock and initial is None and set(writes) != set(files):
        raise ValueError("Scoped edit requires initial snapshot.")
    if context_mode not in ("verbatim", "compact") or (mock and context_mode != "verbatim"):
        raise ValueError("Invalid context policy.")
    if initial is not None:
        if mock or set(initial) != set(files) or any(not isinstance(v, str) or '\x00' in v or len(v.encode()) > MAX_FILE for v in initial.values()):
            raise ValueError("Invalid approved initial snapshot.")
        if sum(len(v.encode()) for v in initial.values()) > 65536:
            raise ValueError("Initial snapshot exceeds total byte bound.")
    if not mock and not mock_qualified(root, session["id"], files, writes):
        raise ValueError("Successful matching native mock build required before live build.")
    if os.geteuid() == 0:
        raise ValueError("Run as a normal user.")
    # Hard-coded local image identity, no pulls or Docker builds.
    info = json.loads(subprocess.check_output(["docker", "image", "inspect", IMAGE], timeout=30))[0]
    if info["Id"] != IMAGE or info["Os"] != "linux" or info["Architecture"] != "amd64":
        raise ValueError("Qualified local runtime image required.")
    if session["model"] not in protocol.MODELS:
        raise ValueError("Unapproved model.")
    adapter = HERE / "runtime" / "product_agent.ts"
    state = root / ".sofie" / "builds"
    state.mkdir(mode=0o700, exist_ok=True)
    if state.is_symlink() or state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise ValueError("Invalid build state.")
    rid = uuid.uuid4().hex
    directory = state / rid
    directory.mkdir(mode=0o700)
    name = "sofie-product-" + rid
    receipt = {"build_id": rid, "session_id": session["id"], "mode": "MOCK" if mock else "LIVE",
               "status": "FAILED_OR_UNKNOWN", "correctness": "UNKNOWN", "image": IMAGE,
               "model": session["model"], "files": files, "write_files": writes, "actual_upstream_attempts": 0,
               "attempt_id": attempt_id,
               "initial_hashes": ({name: hashlib.sha256(initial[name].encode()).hexdigest() for name in files}
                                  if initial is not None else None),
               "max_requests": request_limit, "max_output_tokens_per_request": OUTPUT_CAP,
               "context_policy": context_mode,
               "resource_limits":resource_limits.receipt() if resource_limits is not None else None,
               "source_hashes": source_identity(),
               "adapter_sha256": hashlib.sha256(adapter.read_bytes()).hexdigest()}
    seed = {f: (READ_MARKER if mock and f not in writes else "") for f in files} if initial is None else initial
    create_attempted = False
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-product-") as tmp:
            relay_path = Path(tmp)
            (relay_path / "input.json").write_text(json.dumps({
                "prompt": "Write and read the harmless fixture marker." if mock else session["task"],
                "files": files, "write_files": writes, "initial": seed}))
            sock = relay_path / "api.sock"
            controller = controlled.ProductController(request_limit,serial=resource_limits is not None,limits=resource_limits)
            with controlled.Relay(str(sock), session["model"], "mock-only" if mock else key,
                controller, lambda raw, stream: validate_scoped_response(raw, stream, files, writes),
                mock_opener=Mock(session["model"], writes[0], next((f for f in files if f not in writes), None)) if mock else None,
                context_mode=context_mode) as relay:
                sock.chmod(0o600)
                thread = threading.Thread(target=relay.serve_forever, daemon=True)
                thread.start()
                try:
                    cmd = ["docker", "create", "--name", name, "--network", "none",
                           "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                           "--pids-limit", "256", "--memory", "5g", "--memory-swap", "5g", "--cpus", "2",
                           "--user", str(os.getuid()) + ":" + str(os.getgid()), "--init", "--ipc", "private",
                           "--log-driver", "local", "--log-opt", "max-size=10m", "--log-opt", "max-file=2",
                           "--mount", "type=bind,source=" + str(relay_path) + ",target=/relay,readonly",
                           "--mount", "type=bind,source=" + str(adapter) + ",target=" + ADAPTER + ",readonly",
                           "--entrypoint", "/usr/bin/env", IMAGE, "-i", "HOME=/home/sofie-agent",
                           "PATH=/opt/sofie-test-env/bin:/usr/local/bin:/usr/bin:/bin", "CI=1",
                           "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null", "PYTHONDONTWRITEBYTECODE=1",
                           "/opt/sofie-test-env/bin/python", "-c", BOOT, session["model"]]
                    create_attempted = True
                    subprocess.run(cmd, check=True, timeout=30, stdout=subprocess.DEVNULL)
                    inspect = json.loads(subprocess.check_output(["docker", "inspect", name], timeout=30))[0]
                    assert_isolation(inspect, relay_path, adapter)
                    if controller.poll_resource_deadline():
                        raise ValueError("Resource deadline before worker start.")
                    with (directory / "worker.log").open("wb") as log:
                        proc = subprocess.Popen(["docker", "start", "-a", name], stdout=log, stderr=subprocess.STDOUT)
                        deadline = time.monotonic() + WORKER_TIMEOUT
                        try:
                            while proc.poll() is None:
                                if controller.poll_resource_deadline() or controller.stop_requested.is_set() or time.monotonic() >= deadline:
                                    receipt["worker_stop_reason"] = controller.snapshot()["stop_reason"] or "WORKER_TIMEOUT"
                                    subprocess.run(["docker", "stop", "-t", "2", name], stdout=subprocess.DEVNULL,
                                                   stderr=subprocess.DEVNULL, timeout=20, check=False)
                                    break
                                time.sleep(0.1)
                            receipt["worker_exit"] = proc.wait(timeout=15)
                            controller.poll_resource_deadline()
                        finally:
                            if proc.poll() is None:
                                proc.kill()
                                proc.wait(timeout=10)
                finally:
                    controller.poll_resource_deadline()
                    controller.seal()
                    relay.shutdown()
                    thread.join(timeout=5)
                    relay.key = ""
                    control = controller.snapshot()
                    with controller.lock:
                        contexts = [dict(request=i, **row) for i, row in sorted(relay.context_receipts.items())]
                    receipt["context_projection"] = {"policy": context_mode, "requests": contexts,
                        "saved_bytes": sum(row["saved_bytes"] for row in contexts),
                        "duplicates": sum(row["duplicates"] for row in contexts),
                        "measurement": "serialized JSON bytes, not tokens"}
                    receipt.update(requests=control["attempts"], accepted=control["accepted"],
                                   rejected=control["denied"] + relay.invalid_requests,
                                   request_receipts=control["requests"], execution_control=control,
                                   actual_upstream_attempts=0 if mock else control["attempts"])
        if subprocess.check_output(["docker", "inspect", "--format", "{{.State.Running}}", name],
                                   timeout=30).strip() != b"false":
            raise ValueError("worker still running")
        with (directory / "worker.log").open("rb") as log:
            raw = log.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("worker log exceeds bound")
        rows = []
        exports = []
        for line in raw.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("kind") == "coding_sdk":
                rows.append(row)
            if isinstance(row, dict) and row.get("kind") == "sofie_candidate_export_v1":
                exports.append(row)
        if (receipt["worker_exit"] != 0 or len(rows) != 1 or rows[0].get("status") != "COMPLETED"
                or rows[0].get("toolFailures") != 0 or receipt["accepted"] < 1
                or receipt["rejected"] or receipt["execution_control"]["in_flight"]
                or receipt["execution_control"]["stop_reason"] or receipt.get("worker_stop_reason")):
            raise ValueError("native agent did not complete; inspect private worker.log")
        receipt["native_summary"] = rows[0]
        candidates = decode_candidates(exports, files)
        receipt["artifact_transport"] = "bounded_post_sdk_worker_envelope_v1"
        assert_preserved(candidates, seed, files, writes)
        if mock and (receipt["requests"] != 4 or candidates[writes[0]] != MARKER.encode()
                     or any(candidates[f] != seed[f].encode() for f in files if f != writes[0])):
            raise ValueError("native mock artifact mismatch")
        if not mock and initial is None and any(not data.strip() for data in candidates.values()):
            raise ValueError("one or more approved output files are empty")
        out = directory / "candidate"
        out.mkdir(mode=0o700)
        receipt["artifacts"] = {}
        for f, data in candidates.items():
            (out / f).parent.mkdir(parents=True, exist_ok=True)
            (out / f).write_bytes(data)
            receipt["artifacts"][f] = hashlib.sha256(data).hexdigest()
        receipt["status"] = "MOCK_PASS" if mock else "CANDIDATE_READY"
        receipt["candidate_directory"] = str(out)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError, tarfile.TarError) as exc:
        receipt["error_type"] = type(exc).__name__
        receipt["diagnostic"] = str(exc) if isinstance(exc, ValueError) else "Runtime operation failed; inspect private worker.log."
    finally:
        try:
            receipt["container_removed"] = not create_attempted or subprocess.run(["docker", "rm", "-f", name],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0
        except (OSError, subprocess.SubprocessError):
            receipt["container_removed"] = False
        if not receipt["container_removed"]:
            receipt["status"] = "FAILED_OR_UNKNOWN"
        receipt["receipt_path"] = str(directory / "receipt.json")
        (directory / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt
