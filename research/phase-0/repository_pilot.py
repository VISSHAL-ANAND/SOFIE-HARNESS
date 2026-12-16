"""Real-repository OpenCode pilot: isolated Docker worker and host-side relay."""
import argparse
import getpass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import uuid
import warnings
from email.message import Message

import live_sdk_relay as transport
import swebench_verified as verified
from qualify_sofie import MODELS

HERE = Path(__file__).resolve().parent
TOOLS = {"read", "edit", "write", "glob", "grep", "shell"}
MAX_REQUESTS = 12
MAX_OUTPUT = 2048
MAX_ARCHIVE = 300_000_000
PIN = verified.OPENCODE
MARKER = ".sofie-native-preflight.txt"
MARKER_TEXT = "SOFIE_NATIVE_SHELL_OK"
FILES = ("repository_pilot.py", "repository_agent.ts", "repository_container.py",
         "repository-agent.Dockerfile", "live_sdk_relay.py", "qualify_sofie.py", "swebench_verified.py")


def source_hashes():
    return {f: verified.sha(HERE / f) for f in FILES}


def prepare(raw, model):
    if not raw or len(raw) > transport.MAX_INPUT:
        raise ValueError("body size")
    body = json.loads(raw)
    if not isinstance(body, dict) or body.get("model") != model:
        raise ValueError("model mismatch")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages or any(
            not isinstance(m, dict) or m.get("role") not in
            ("system", "developer", "user", "assistant", "tool") for m in messages):
        raise ValueError("messages")
    tools = body.get("tools", [])
    if not isinstance(tools, list) or len(tools) > len(TOOLS):
        raise ValueError("tool inventory")
    names = set()
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or not isinstance(tool.get("function"), dict)
                or tool["function"].get("name") not in TOOLS):
            raise ValueError("unapproved tool")
        name = tool["function"]["name"]
        if name in names:
            raise ValueError("duplicate tool")
        names.add(name)
    if type(body.get("stream")) is not bool or body.get("n", 1) != 1:
        raise ValueError("invalid protocol")
    allowed = {"model", "messages", "stream", "tools", "tool_choice", "temperature",
               "top_p", "stop", "seed", "stream_options", "parallel_tool_calls",
               "presence_penalty", "frequency_penalty"}
    filtered = {k: v for k, v in body.items() if k in allowed}
    old = body.get("max_tokens", body.get("max_completion_tokens", MAX_OUTPUT))
    filtered["max_tokens"] = min(old, MAX_OUTPUT) if type(old) is int and old > 0 else MAX_OUTPUT
    return filtered


def path_ok(value):
    if not isinstance(value, str) or not value or "\0" in value or len(value) > 4096:
        return False
    path = PurePosixPath(value)
    return ".." not in path.parts and ".git" not in path.parts and (
        not path.is_absolute() or path == PurePosixPath("/testbed") or
        PurePosixPath("/testbed") in path.parents)


def validate_response(raw, stream):
    """Protocol guard, not a shell sandbox. Docker is the isolation boundary."""
    calls = {}
    if stream:
        done = False
        for line in raw.splitlines():
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                done = True
                break
            if not data:
                continue
            for choice in json.loads(data).get("choices", []):
                if choice.get("index", 0) != 0:
                    raise ValueError("unexpected choice")
                delta = choice.get("delta") or {}
                if delta.get("function_call") is not None:
                    raise ValueError("legacy function call")
                for item in delta.get("tool_calls") or []:
                    index = item["index"]
                    if type(index) is not int or not 0 <= index < 8:
                        raise ValueError("tool index")
                    entry = calls.setdefault(index, {"name": "", "arguments": "", "id": ""})
                    fn = item.get("function") or {}
                    for field in ("name", "arguments"):
                        entry[field] += fn.get(field) or ""
                    entry["id"] += item.get("id") or ""
        if not done:
            raise ValueError("missing stream end")
    else:
        choices = json.loads(raw)["choices"]
        if len(choices) != 1:
            raise ValueError("unexpected choice")
        message = choices[0]["message"]
        if message.get("function_call") is not None:
            raise ValueError("legacy function call")
        for index, item in enumerate(message.get("tool_calls") or []):
            calls[index] = {"name": item["function"]["name"], "arguments": item["function"]["arguments"],
                            "id": item["id"]}
    if len(calls) > 8:
        raise ValueError("too many calls")
    ids = set()
    for call in calls.values():
        name = call["name"]
        if name not in TOOLS or not call["id"] or call["id"] in ids:
            raise ValueError("unapproved tool or call identity")
        ids.add(call["id"])
        if len(call["arguments"].encode()) > 65536:
            raise ValueError("argument bound")
        args = json.loads(call["arguments"])
        if not isinstance(args, dict):
            raise ValueError("unapproved argument")
        for field in ("path", "workdir"):
            if field in args and not path_ok(args[field]):
                raise ValueError("unapproved path")
        if name == "shell":
            if (not isinstance(args.get("command"), str) or not args["command"].strip()
                    or args.get("background", False) is not False
                    or type(args.get("timeout", 120000)) is not int
                    or not 0 < args.get("timeout", 120000) <= 120000):
                raise ValueError("unapproved argument")
        elif name in {"read", "edit", "write"} and not path_ok(args.get("path")):
            raise ValueError("unapproved path")


class Fixture:
    """No network opener; deterministic shell then read, no real issue solution."""
    def __init__(self, model):
        self.model = model
        self.calls = 0

    def open(self, request, timeout=None):
        body = json.loads(request.data)
        step = self.calls
        self.calls += 1
        feedback = [m for m in body["messages"] if m["role"] == "tool"]
        if step != len(feedback) or step > 2 or body["model"] != self.model:
            raise ValueError("preflight fixture mismatch")
        if step == 2 and MARKER_TEXT not in json.dumps(feedback[-1]):
            raise ValueError("preflight fixture mismatch")
        names = {t["function"]["name"] for t in body.get("tools", [])}
        if step < 2:
            name = ("shell", "read")[step]
            if name not in names:
                raise ValueError("preflight tool missing")
            args = {"command": "python bin/test sympy/core/tests/test_basic.py && printf 'SOFIE_NATIVE_SHELL_OK\\n' > .sofie-native-preflight.txt",
                    "timeout": 120000} if step == 0 else {"path": MARKER}
            call = {"id": "call_repo_" + str(step), "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)}}
            if body["stream"]:
                call["index"] = 0
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
            finish = "tool_calls"
        else:
            message = {"role": "assistant", "content": "PREFLIGHT_DONE"}
            finish = "stop"
        base = {"id": "repo_fixture_" + str(step), "model": self.model, "created": 1}
        if body["stream"]:
            chunks = [{**base, "object": "chat.completion.chunk",
                       "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                      {**base, "object": "chat.completion.chunk",
                       "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]
            raw = b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"
            mime = "text/event-stream"
        else:
            raw = json.dumps({**base, "object": "chat.completion",
                              "choices": [{"index": 0, "message": message, "finish_reason": finish}]}).encode()
            mime = "application/json"
        response = io.BytesIO(raw)
        response.headers = Message()
        response.headers["Content-Type"] = mime
        return response


def output(cmd, **kwargs):
    return subprocess.check_output(cmd, **kwargs).decode().strip()


def inspect_image(name):
    info = json.loads(output(["docker", "image", "inspect", name], timeout=30))[0]
    if info["Os"] != "linux" or info["Architecture"] != "amd64":
        raise RuntimeError("wrong Docker image platform")
    return info


def load_task(state):
    manifest = verified.load_lock(state)
    task = json.loads((state / "agent-input.json").read_text())
    if set(task) != {"instance_id", "repo", "base_commit", "problem_statement"}:
        raise RuntimeError("agent input contains unexpected fields")
    if task["instance_id"] != verified.SMOKE or task["base_commit"] != manifest["base_commit"]:
        raise RuntimeError("task identity mismatch")
    receipts = [json.loads(p.read_text()) for p in (state / "runs").glob("gold-preflight-*/receipt.json")]
    if not any(r.get("status") == "PASS" and r.get("official_verdict") == "RESOLVED"
               and r.get("dataset_revision") == verified.REVISION and r.get("instance_id") == task["instance_id"]
               and r.get("evaluator_version") == verified.VERSION and r.get("official_image") == manifest["official_image"]
               for r in receipts):
        raise RuntimeError("successful gold preflight required")
    return manifest, task


def parse_tree(raw):
    entries = {}
    for item in raw.split(b"\0"):
        if not item:
            continue
        meta, path = item.split(b"\t", 1)
        mode, kind, oid = meta.split(b" ")
        if path in entries or kind not in (b"blob", b"commit"):
            raise RuntimeError("unexpected git tree entry")
        if not re.fullmatch(rb"[0-9a-f]{40}", oid):
            raise RuntimeError("invalid git object")
        entries[path] = (mode, kind, oid)
    return entries


def compare_trees(canonical, official):
    old = parse_tree(canonical)
    new = parse_tree(official)
    changed = sorted(p for p in old.keys() & new.keys() if old[p] != new[p])
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    def names(paths):
        return [p.decode("utf-8", errors="backslashreplace") for p in paths[:30]]
    return {"same_tree_entries": not (added or removed or changed),
            "canonical_files": len(old), "official_files": len(new),
            "changed_count": len(changed), "added_count": len(added),
            "removed_count": len(removed), "changed_paths_sample": names(changed),
            "added_paths_sample": names(added), "removed_paths_sample": names(removed)}


def audit_official_source(image_id, canonical_entries):
    # Trusted read-only metadata inspection, not an inference worker. No host
    # mounts, credentials, external network or file contents returned.
    name = "sofie-source-audit-" + uuid.uuid4().hex
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--user", "0:0", "--memory", "512m", "--pids-limit", "64",
           "--entrypoint", "/bin/bash", image_id, "-ec",
           "GIT_OPTIONAL_LOCKS=0 git -c safe.directory=/testbed -C /testbed ls-tree -r -z --full-tree HEAD"]
    try:
        entries = subprocess.check_output(cmd, timeout=60)
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=30)
    audit = compare_trees(canonical_entries, entries)
    print(json.dumps({"kind": "official_source_audit", **audit}), flush=True)
    return audit


def prepare_canonical_source(context, commit):
    """Fetch only the original public base commit; export tracked files, not Git history."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("invalid canonical base commit")
    with tempfile.TemporaryDirectory(prefix="sofie-canonical-base-") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        checkout = root / "repo"
        checkout.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home),
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
               "GIT_TERMINAL_PROMPT": "0"}
        cmd = ["git", "-C", str(checkout), "-c", "core.hooksPath=/dev/null",
               "-c", "credential.helper="]
        subprocess.run([*cmd, "init", "-q"], env=env, check=True, timeout=30)
        subprocess.run([*cmd, "fetch", "--depth=1", "--no-tags",
                        "https://github.com/sympy/sympy.git", commit],
                       env=env, check=True, timeout=300)
        if output([*cmd, "rev-parse", "FETCH_HEAD"], env=env) != commit:
            raise RuntimeError("canonical fetch identity mismatch")
        tree = output([*cmd, "rev-parse", "FETCH_HEAD^{tree}"], env=env)
        if not re.fullmatch(r"[0-9a-f]{40}", tree):
            raise RuntimeError("invalid canonical tree identity")
        # checkout-index exports all tracked files, including export-ignore
        # entries omitted by git archive. Never copy the .git directory.
        subprocess.run([*cmd, "read-tree", "FETCH_HEAD"], env=env, check=True, timeout=30)
        dest = context / "canonical-source"
        dest.mkdir()
        subprocess.run([*cmd, "checkout-index", "--all", "--prefix=" + str(dest) + "/"],
                       env=env, check=True, timeout=120)
        if (dest / ".git").exists():
            raise RuntimeError("unexpected history in canonical source")
        print(json.dumps({"kind": "canonical_source", "commit": commit, "tree": tree}), flush=True)
        entries = subprocess.check_output([*cmd, "ls-tree", "-r", "-z", "--full-tree", "FETCH_HEAD"],
                                          env=env, timeout=30)
        return tree, entries


def build_image(manifest, checkout):
    if output(["git", "-C", str(checkout), "rev-parse", "HEAD"]) != PIN:
        raise RuntimeError("wrong OpenCode checkout pin")
    if output(["git", "-C", str(checkout), "status", "--porcelain"]):
        raise RuntimeError("OpenCode checkout is dirty")
    bun = shutil.which("bun")
    if not bun or output([bun, "--version"]) != "1.4.4":
        raise RuntimeError("Bun 1.4.4 required")
    base = inspect_image(manifest["official_image"])
    base_id = base["Id"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", base_id):
        raise RuntimeError("unexpected image ID")
    base_tag = "sofie-swe-base:" + base_id[7:23]
    subprocess.run(["docker", "image", "tag", base_id, base_tag], check=True)
    hashes = source_hashes()
    fingerprint = hashlib.sha256(json.dumps([base_id, manifest["base_commit"], hashes,
        verified.sha(Path(bun).resolve()), os.getuid(), os.getgid()], sort_keys=True).encode()).hexdigest()[:20]
    tag = "sofie-swe-agent:" + fingerprint
    with tempfile.TemporaryDirectory(prefix="sofie-agent-build-") as tmp:
        context = Path(tmp)
        canonical_tree, canonical_entries = prepare_canonical_source(context, manifest["base_commit"])
        source_audit = audit_official_source(base_id, canonical_entries)
        (context / "opencode").mkdir()
        archive = context / "source.tar"
        with archive.open("wb") as out:
            subprocess.run(["git", "-C", str(checkout), "archive", "--format=tar", PIN], stdout=out, check=True)
        with tarfile.open(archive) as tf:
            tf.extractall(context / "opencode", filter="data")
        archive.unlink()
        shutil.copy2(Path(bun).resolve(), context / "bun")
        for name in ("repository-agent.Dockerfile", "repository_agent.ts", "repository_container.py"):
            shutil.copy2(HERE / name, context / name)
        print("Building task image from pinned source and retained official image; no model calls.", flush=True)
        subprocess.run(["docker", "build", "--pull=false", "--tag", tag,
                        "--file", str(context / "repository-agent.Dockerfile"),
                        "--build-arg", "BASE_IMAGE=" + base_tag,
                        "--build-arg", "BASE_COMMIT=" + manifest["base_commit"],
                        "--build-arg", "BASE_TREE=" + canonical_tree,
                        "--build-arg", "AGENT_UID=" + str(os.getuid()),
                        "--build-arg", "AGENT_GID=" + str(os.getgid()), str(context)], check=True, timeout=1800)
    if inspect_image(manifest["official_image"])["Id"] != base_id:
        raise RuntimeError("official tag changed during preparation")
    image = inspect_image(tag)
    return {"image_id": image["Id"], "official_image_id": base_id,
            "official_repo_digests": base.get("RepoDigests", []), "agent_tag": tag,
            "base_commit": manifest["base_commit"], "base_tree": canonical_tree, "source_audit": source_audit, "source_hashes": hashes,
            "bun_sha256": verified.sha(Path(bun).resolve()), "uid": os.getuid(), "gid": os.getgid()}


def flags():
    return ["--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", "256", "--memory", "5g", "--memory-swap", "5g", "--cpus", "2",
            "--user", str(os.getuid()) + ":" + str(os.getgid()), "--init", "--ipc", "private",
            "--log-driver", "local", "--log-opt", "max-size=10m", "--log-opt", "max-file=2",
            "--entrypoint", "/usr/bin/env"]


def container_command(*args):
    return ["-i", "HOME=/home/sofie-agent",
            "PATH=/opt/sofie-test-env/bin:/usr/local/bin:/usr/bin:/bin",
            "SHELL=/bin/bash", "CI=1", "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null",
            "PYTHONDONTWRITEBYTECODE=1", "/opt/sofie-test-env/bin/python", "/opt/sofie-container.py", *args]


def assert_container(name, relay_dir):
    info = json.loads(output(["docker", "inspect", name], timeout=30))[0]
    hc = info["HostConfig"]
    if hc["NetworkMode"] != "none" or hc["Privileged"] or "ALL" not in (hc.get("CapDrop") or []):
        raise RuntimeError("Docker policy mismatch")
    if hc.get("PidMode") not in ("", "private") or hc.get("IpcMode") != "private":
        raise RuntimeError("Docker namespace mismatch")
    if (hc.get("Memory") != 5 * 1024**3 or hc.get("PidsLimit") != 256
            or hc.get("NanoCpus") != 2_000_000_000 or hc.get("Devices")
            or not any(str(opt).startswith("no-new-privileges") for opt in hc.get("SecurityOpt") or [])):
        raise RuntimeError("Docker resource or security policy mismatch")
    mounts = info["Mounts"]
    if len(mounts) != 1 or mounts[0]["Destination"] != "/relay" or mounts[0]["RW"] or \
            Path(mounts[0]["Source"]).resolve() != relay_dir.resolve():
        raise RuntimeError("unexpected container mounts")


def worker_diagnostics(name):
    result = subprocess.run(["docker", "logs", "--tail", "2000", name], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, check=True, timeout=30)
    evidence = {"catalog_calls": 0}
    for line in result.stdout.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(row, dict):
            continue
        if row.get("kind") == "repository_container":
            evidence["container_check"] = {k: row.get(k) for k in
                                           ("status", "uid", "network", "base_commit", "base_tree",
                                            "official_image_head", "official_image_tree")}
        elif row.get("kind") == "repository_catalog":
            evidence["catalog_calls"] += 1
        elif row.get("kind") == "repository_sdk":
            evidence["sdk_summary"] = {k: row.get(k) for k in
                                       ("status", "toolCalls", "toolFailures", "blockedFetches")}
    return evidence


def collect(name, image_id, run_dir):
    # Docker streams the stopped container's tree. Bound the host-side archive;
    # never unpack the model's files onto the host.
    with tempfile.TemporaryFile(dir=run_dir) as archive:
        proc = subprocess.Popen(["timeout", "120s", "docker", "cp", name + ":/testbed", "-"],
                                stdout=subprocess.PIPE)
        try:
            total = 0
            while True:
                chunk = proc.stdout.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE:
                    raise RuntimeError("workspace archive too large")
                archive.write(chunk)
            if proc.wait(timeout=10):
                raise RuntimeError("workspace export failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        archive.seek(0)
        # Fresh image, no relay, no host mounts, no model-controlled git history.
        collector = "sofie-collector-" + uuid.uuid4().hex
        try:
            result = subprocess.run(["docker", "run", "--rm", "--name", collector, "-i", *flags(), image_id,
                                     *container_command("collect")],
                                    stdin=archive, stdout=subprocess.PIPE, check=True, timeout=180)
        finally:
            subprocess.run(["docker", "rm", "-f", collector], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False, timeout=30)
    if len(result.stdout) > 1_000_000:
        raise RuntimeError("patch too large")
    return result.stdout.decode("utf-8", errors="strict")


def run_worker(state, manifest, task, image, model, preflight, key):
    run_id = ("repo-preflight-" if preflight else "repo-live-") + uuid.uuid4().hex
    run_dir = state / "runs" / run_id
    run_dir.mkdir(mode=0o700)
    name = "sofie-" + run_id
    started = time.monotonic()
    receipt = {"kind": "repository_pilot", "mode": "preflight" if preflight else "live",
               "instance_id": task["instance_id"], "dataset_revision": verified.REVISION,
               "model": model, "run_id": run_id, "image": image, "max_requests": 3 if preflight else MAX_REQUESTS,
               "max_output_per_request": MAX_OUTPUT, "status": "FAIL_OR_UNKNOWN"}
    try:
        with tempfile.TemporaryDirectory(prefix="sofie-repo-relay-") as directory:
            relay_dir = Path(directory)
            prompt = ("Write the harmless preflight marker using the native shell tool, then read it."
                      if preflight else task["problem_statement"])
            verified.write_json(relay_dir / "input.json", {"prompt": prompt,
                                 "mode": "preflight" if preflight else "live"})
            socket = relay_dir / "api.sock"
            with transport.Relay(str(socket), model, key, prepare_request=prepare,
                                 max_requests=receipt["max_requests"], validate_response=validate_response) as relay:
                if preflight:
                    relay.opener = Fixture(model)
                os.chmod(socket, 0o600)
                thread = threading.Thread(target=relay.serve_forever, daemon=True)
                thread.start()
                try:
                    subprocess.run(["docker", "create", "--name", name, *flags(),
                                    "--mount", "type=bind,source=" + str(relay_dir) + ",target=/relay,readonly",
                                    image["image_id"], *container_command("agent", model)],
                                   check=True, stdout=subprocess.DEVNULL, timeout=30)
                    assert_container(name, relay_dir)
                    try:
                        result = subprocess.run(["docker", "start", "-a", name], check=False,
                                                timeout=300 if preflight else 900)
                        receipt["sdk_exit"] = result.returncode
                    except subprocess.TimeoutExpired:
                        receipt["sdk_exit"] = None
                        receipt["timed_out"] = True
                        subprocess.run(["docker", "stop", "-t", "2", name], check=False, timeout=20)
                finally:
                    relay.shutdown()
                    thread.join()
                    relay.key = ""
                    with relay.lock:
                        receipt.update(requests=relay.count, successful_requests=relay.success,
                                       rejected=relay.rejected, feedback_seen=relay.feedback,
                                       actual_upstream_attempts=0 if preflight else relay.count,
                                       request_receipts=list(relay.receipts),
                                       rejection_receipts=list(relay.rejection_receipts))
            # No agent process may be running during export; relay is closed.
            if output(["docker", "inspect", "--format", "{{.State.Running}}", name], timeout=30) != "false":
                raise RuntimeError("worker still running")
            receipt.update(worker_diagnostics(name))
            patch = collect(name, image["image_id"], run_dir)
            patch_path = run_dir / "candidate.patch"
            patch_path.write_text(patch, encoding="utf-8")
            receipt["patch_sha256"] = verified.sha(patch_path)
            complete = (receipt.get("container_check", {}).get("status") == "PASS"
                        and receipt.get("container_check", {}).get("base_tree") == image["base_tree"]
                        and receipt.get("container_check", {}).get("base_commit") == task["base_commit"]
                        and receipt.get("sdk_summary", {}).get("status") == "COMPLETED"
                        and receipt.get("sdk_exit") == 0 and receipt["requests"] > 0
                        and receipt["requests"] == receipt["successful_requests"]
                        and receipt["rejected"] == 0 and receipt["feedback_seen"])
            if preflight:
                expected_header = "diff --git a/" + MARKER + " b/" + MARKER
                if complete and receipt["requests"] == 3 and receipt.get("sdk_summary", {}).get("toolCalls") == 2 \
                        and receipt.get("sdk_summary", {}).get("toolFailures") == 0 and patch.count("diff --git ") == 1 \
                        and expected_header in patch and "+" + MARKER_TEXT + "\n" in patch:
                    receipt["status"] = "PASS"
            else:
                prediction = {"instance_id": task["instance_id"], "model_name_or_path": "opencode-2.5.1/" + model,
                              "model_patch": patch}
                verified.validate_prediction(prediction, task["instance_id"], model)
                pred_path = run_dir / "prediction.jsonl"
                pred_path.write_text(json.dumps(prediction) + "\n", encoding="utf-8")
                receipt["prediction_path"] = str(pred_path)
                receipt["status"] = "GENERATED" if complete else "INCOMPLETE_PATCH"
                # Neither status means resolved; only the official evaluator decides.
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("Repository pilot blocked:", type(exc).__name__, file=sys.stderr)
    finally:
        removed = subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, check=False, timeout=30)
        receipt["container_removed"] = removed.returncode == 0
        if not receipt["container_removed"] and receipt["status"] == "PASS":
            receipt["status"] = "FAIL_OR_UNKNOWN"
        usage = [r.get("usage", {}).get("total_tokens") for r in receipt.get("request_receipts", [])]
        known = [n for n in usage if type(n) is int and n >= 0]
        receipt["known_total_tokens"] = sum(known)
        receipt["complete_token_total"] = sum(known) if receipt.get("requests") and len(known) == receipt["requests"] else None
        receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        verified.write_json(run_dir / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", run_dir / "receipt.json")
    if preflight and receipt["status"] == "PASS":
        verified.write_json(state / "repository-preflight.json", receipt)
    return 0 if receipt["status"] in ("PASS", "GENERATED") else 1


class Tests(unittest.TestCase):
    def test_tree_audit(self):
        def entry(path, oid, mode=b"100644"):
            return mode + b" blob " + oid * 40 + b"\t" + path + b"\0"
        a = entry(b"a.py", b"a") + entry(b"gone.py", b"b")
        b = entry(b"a.py", b"c") + entry(b"new.py", b"d")
        self.assertTrue(compare_trees(a, a)["same_tree_entries"])
        diff = compare_trees(a, b)
        self.assertEqual((diff["changed_count"], diff["added_count"], diff["removed_count"]), (1, 1, 1))
        self.assertFalse(diff["same_tree_entries"])
        self.assertEqual(diff["changed_paths_sample"], ["a.py"])

    def test_path(self):
        for p in ("sympy/core/basic.py", "/testbed/sympy/core/basic.py", "."):
            self.assertTrue(path_ok(p))
        for p in ("/root/file", "../file", "/testbed/.git/config", "/testbed2/file", ""):
            self.assertFalse(path_ok(p))

    def test_model_and_tools(self):
        body = {"model": MODELS[0], "messages": [{"role": "user", "content": "fixture"}],
                "stream": True, "max_tokens": 9999, "tools": [{"type": "function",
                "function": {"name": "shell"}}]}
        self.assertEqual(prepare(json.dumps(body).encode(), MODELS[0])["max_tokens"], MAX_OUTPUT)
        with self.assertRaises(ValueError):
            prepare(json.dumps(body).encode(), MODELS[1])
        body["tools"][0]["function"]["name"] = "webfetch"
        with self.assertRaises(ValueError):
            prepare(json.dumps(body).encode(), MODELS[0])

    def test_response(self):
        def response(args):
            return json.dumps({"choices": [{"message": {"tool_calls": [{"id": "x",
                "function": {"name": "shell", "arguments": json.dumps(args)}}]}}]}).encode()
        validate_response(response({"command": "pwd"}), False)
        with self.assertRaises(ValueError):
            validate_response(response({"command": "pwd", "background": True}), False)
        with self.assertRaises(ValueError):
            validate_response(response({"command": "pwd", "workdir": "/root"}), False)

    def test_fixture(self):
        from urllib.request import Request
        fixture = Fixture(MODELS[0])
        body = {"model": MODELS[0], "messages": [{"role": "user", "content": "fixture"}],
                "stream": True, "tools": [{"type": "function", "function": {"name": n}} for n in ("shell", "read")]}
        for step in range(3):
            if step:
                body["messages"].append({"role": "tool", "content": MARKER_TEXT})
            request = Request("https://invalid.example/", json.dumps(body).encode())
            with fixture.open(request) as resp:
                raw = resp.read()
                self.assertTrue(transport.response_identity(raw, True, MODELS[0]))
                validate_response(raw, True)
        self.assertEqual(fixture.calls, 3)

    def test_archive_projection(self):
        from repository_container import extract_candidate
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            for name, contents in (("testbed/sympy.py", b"source"), ("testbed/.git/config", b"do not copy")):
                item = tarfile.TarInfo(name)
                item.size = len(contents)
                tar.addfile(item, io.BytesIO(contents))
        data.seek(0)
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            extract_candidate(data, dest)
            self.assertEqual((dest / "sympy.py").read_bytes(), b"source")
            self.assertFalse((dest / ".git").exists())

    def test_archive_escape_and_symlink(self):
        from repository_container import extract_candidate
        for name, kind in (("testbed/../escape", tarfile.REGTYPE),
                           ("testbed/symlink", tarfile.SYMTYPE),
                           ("testbed/hardlink", tarfile.LNKTYPE)):
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w") as tar:
                item = tarfile.TarInfo(name)
                item.type = kind
                item.linkname = "/etc/passwd"
                tar.addfile(item)
            data.seek(0)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(RuntimeError):
                    extract_candidate(data, Path(tmp))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("self-test", "preflight", "live"))
    parser.add_argument("--state", type=Path, default=verified.DEFAULT_STATE)
    parser.add_argument("--checkout", type=Path, default=Path.home() / "sofie-opencode-v2.5.1")
    parser.add_argument("--model", choices=MODELS, default=MODELS[0])
    args = parser.parse_args()
    tests = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not tests.wasSuccessful():
        return 1
    if args.command == "self-test":
        return 0
    if os.geteuid() == 0:
        raise RuntimeError("run as nonroot operator")
    os.umask(0o077)
    verified.check()
    verified.require_package()
    state = args.state.expanduser().resolve()
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("state directory must be private")
    manifest, task = load_task(state)
    if args.command == "preflight":
        (state / "repository-preflight.json").unlink(missing_ok=True)
        image = build_image(manifest, args.checkout.expanduser().resolve())
        return run_worker(state, manifest, task, image, args.model, True, "local-fixture")
    proof_path = state / "repository-preflight.json"
    if not proof_path.is_file():
        raise RuntimeError("repository preflight has not passed; run preflight before live")
    proof = json.loads(proof_path.read_text())
    image = proof["image"]
    if (proof["status"] != "PASS" or proof["mode"] != "preflight" or proof["actual_upstream_attempts"] != 0
            or proof["instance_id"] != task["instance_id"] or proof["dataset_revision"] != verified.REVISION
            or image["source_hashes"] != source_hashes() or image["base_commit"] != task["base_commit"]
            or not re.fullmatch(r"[0-9a-f]{40}", image.get("base_tree", ""))
            or proof.get("container_check", {}).get("base_tree") != image["base_tree"]
            or image["uid"] != os.getuid() or image["gid"] != os.getgid()
            or inspect_image(manifest["official_image"])["Id"] != image["official_image_id"]
            or inspect_image(image["image_id"])["Id"] != image["image_id"]):
        raise RuntimeError("matching successful repository preflight required")
    if not image.get("source_audit", {}).get("same_tree_entries", False):
        raise RuntimeError("official image source differs from canonical source; research review required before live inference")
    if not sys.stdin.isatty():
        raise RuntimeError("interactive terminal required")
    print("Real public issue; up to", MAX_REQUESTS, "SOFIE requests, requested output cap", MAX_OUTPUT,
          "per request. Disposable sandbox; no full security guarantee.")
    if input("Confirm authorized model access, quota and disposable host [type YES]: ") != "YES":
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("SOFIE API key (hidden): ").strip()
    if not key or "\r" in key or "\n" in key:
        raise RuntimeError("invalid credential")
    return run_worker(state, manifest, task, image, args.model, False, key)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
