"""EC-06b.6b: canonical Pylint worker, offline build and native mock CLI.

No model credentials, evaluator rows or reference patches in build or worker.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

import correctness_verifier as correctness
import multi_repo_preflight as multi
import pylint_source_gate as gate
import repository_live as live
import repository_pilot as pilot
import stock_cli_tool_probe as stock
import swebench_verified as verified

SOURCE_RUN = "pylint-source-gate-64e6a80c0f0e4603899fb37372587138"
TREE = "bd33b01d14be515d58ff55cb4877e04682a81a94"
OFFICIAL_HEAD = "64e918f89c57906880665890f779c2d82a694ef4"
OFFICIAL_TREE = "3a55ae29baa8adf26e0f8211d621806f435f1580"
RUNTIME = "sha256:2053673860dcda55e23245c21772a6479e8d1342b3f9e7ab85b2ceb50f11c785"
STOCK_HASH = "900dbff0ac8f0839f194709d8e1614d81fe70aa200feec74104fc489ad096bf9"
OLD_COMMAND = "python bin/test sympy/core/tests/test_basic.py"
NEW_COMMAND = "python -c 'import pylint'"

DOCKERFILE = r"""ARG RUNTIME_IMAGE
ARG BASE_IMAGE
FROM $RUNTIME_IMAGE AS runtime
FROM $BASE_IMAGE
USER root
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG BASE_COMMIT
ARG BASE_TREE
ARG AGENT_UID
ARG AGENT_GID
RUN set -eux; \
    git -C /testbed rev-parse HEAD > /opt/sofie-image-head; \
    git -C /testbed rev-parse HEAD^{tree} > /opt/sofie-image-tree; \
    rm -rf /testbed; mkdir /testbed
COPY canonical-source/ /testbed/
RUN set -eux; \
    git -C /testbed init -q; \
    git -C /testbed -c core.hooksPath=/dev/null -c core.autocrlf=false add -f -A; \
    test "$(git -C /testbed write-tree)" = "$BASE_TREE"; \
    git -C /testbed -c user.name=Baseline -c user.email=baseline@invalid \
      -c core.hooksPath=/dev/null commit -qm 'Clean Pylint baseline'; \
    printf '%s\n' "$BASE_COMMIT" > /opt/sofie-base-commit; \
    printf '%s\n' "$BASE_TREE" > /opt/sofie-base-tree; \
    test "$(git -C /testbed rev-list --all --count)" = 1; \
    test -z "$(git -C /testbed remote)"
RUN set -eux; \
    envdir=""; \
    for d in /opt/miniconda3/envs/testbed /opt/conda/envs/testbed /opt/miniconda/envs/testbed /root/miniconda3/envs/testbed; do \
      if test -x "$d/bin/python"; then envdir="$d"; break; fi; \
    done; \
    test -n "$envdir"; ln -s "$envdir" /opt/sofie-test-env
COPY --from=runtime /usr/local/bin/bun /usr/local/bin/bun
COPY --from=runtime /opt/opencode/ /opt/opencode/
COPY --from=runtime /opt/sofie-container.py /opt/sofie-container.py
RUN set -eux; \
    if ! getent group "$AGENT_GID" >/dev/null; then groupadd -g "$AGENT_GID" sofie-agent; fi; \
    if ! getent passwd "$AGENT_UID" >/dev/null; then useradd -u "$AGENT_UID" -g "$AGENT_GID" -d /home/sofie-agent -s /bin/bash sofie-agent; fi; \
    mkdir -p /home/sofie-agent; \
    chown -R "$AGENT_UID:$AGENT_GID" /testbed /home/sofie-agent; \
    chmod 700 /home/sofie-agent; \
    chmod a+r /opt/sofie-container.py /opt/sofie-base-commit /opt/sofie-base-tree
WORKDIR /testbed
USER $AGENT_UID:$AGENT_GID
RUN test -x /opt/sofie-test-env/bin/python && \
    test ! -w /opt/opencode/packages/cli && \
    test "$(/usr/local/bin/bun --version)" = 1.4.4
"""


def reviewed_source(proof):
    expected = {"kind": "pylint_source_gate", "run_id": SOURCE_RUN,
                "status": "AUDIT_COMPLETE", "instance_id": multi.FIRST,
                "candidate_sha256": multi.CANDIDATE_HASH, "evaluator_run": gate.RUN,
                "canonical_base_commit": gate.BASE, "official_image_id": gate.IMAGE,
                "source_sha256": "8114544b2453f1ffed9dc8a083a8c1cb01bebc3d08031e56c4fa1af4366cddaa",
                "canonical_tree": TREE, "official_head": OFFICIAL_HEAD, "official_tree": OFFICIAL_TREE,
                "canonical_files": 3323, "official_files": 3323, "identical_entries": 8,
                "mode_only_count": 3315, "mode_transitions": {"100644->100755": 3315},
                "content_difference_count": 0, "type_difference_count": 0,
                "added_count": 0, "removed_count": 0, "same_paths_and_blob_ids": True,
                "source_gate_decision": "MODE_ONLY_REVIEW_REQUIRED", "model_requests": 0,
                "live_execution_authorized": False}
    if not isinstance(proof, dict) or any(proof.get(k) != v for k, v in expected.items()):
        raise ValueError("Pylint reviewed source evidence mismatch")
    return True


def fixture_source():
    source = Path(stock.__file__).read_text(encoding="utf-8")
    if verified.sha(Path(stock.__file__)) != STOCK_HASH or source.count(OLD_COMMAND) != 1:
        raise ValueError("accepted stock fixture source changed")
    result = source.replace(OLD_COMMAND, NEW_COMMAND)
    prelude = ("import pathlib, pylint\n"
               "assert pathlib.Path(pylint.__file__).resolve().as_posix().startswith('/testbed/')\n")
    raw = (prelude + result).encode()
    compile(raw, "<pylint-fixture>", "exec")
    return raw


def export_canonical(context):
    with tempfile.TemporaryDirectory(prefix="sofie-pylint-export-") as tmp:
        root = Path(tmp)
        home, repo = root / "home", root / "repo"
        home.mkdir()
        repo.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home),
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
               "GIT_TERMINAL_PROMPT": "0"}
        cmd = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null",
               "-c", "credential.helper=", "-c", "http.followRedirects=false"]
        subprocess.run([*cmd, "init", "-q"], env=env, check=True, timeout=30)
        subprocess.run([*cmd, "fetch", "--depth=1", "--no-tags", gate.URL, gate.BASE],
                       env=env, check=True, timeout=300)
        if (pilot.output([*cmd, "rev-parse", "FETCH_HEAD"], env=env) != gate.BASE
                or pilot.output([*cmd, "rev-parse", "FETCH_HEAD^{tree}"], env=env) != TREE):
            raise ValueError("canonical checkout identity mismatch")
        entries = subprocess.check_output([*cmd, "ls-tree", "-r", "-z", "--full-tree", "FETCH_HEAD"],
                                          env=env, timeout=30)
        parsed = pilot.parse_tree(entries)
        if len(parsed) != 3323 or any(v[1] != b"blob" or v[0] not in (b"100644", b"100755")
                                      for v in parsed.values()):
            raise ValueError("unsupported canonical entries for this collector")
        subprocess.run([*cmd, "read-tree", "FETCH_HEAD"], env=env, check=True, timeout=30)
        dest = context / "canonical-source"
        dest.mkdir()
        subprocess.run([*cmd, "checkout-index", "--all", "--prefix=" + str(dest) + "/"],
                       env=env, check=True, timeout=120)
        if (dest / ".git").exists():
            raise RuntimeError("history in export")


def build_worker():
    tags = {"BASE_IMAGE": "sofie-pylint-base:" + gate.IMAGE[7:23],
            "RUNTIME_IMAGE": "sofie-pylint-runtime:" + RUNTIME[7:23]}
    ids = {"BASE_IMAGE": gate.IMAGE, "RUNTIME_IMAGE": RUNTIME}
    for key in tags:
        if pilot.inspect_image(ids[key])["Id"] != ids[key]:
            raise RuntimeError("required local image missing")
        subprocess.run(["docker", "image", "tag", ids[key], tags[key]], check=True, timeout=30)
    tag = "sofie-pylint-worker:" + hashlib.sha256(
        (TREE + gate.IMAGE + RUNTIME + DOCKERFILE + str(os.getuid()) + ":" + str(os.getgid())).encode()).hexdigest()[:20]
    with tempfile.TemporaryDirectory(prefix="sofie-pylint-build-") as tmp:
        context = Path(tmp)
        export_canonical(context)
        (context / "Dockerfile").write_text(DOCKERFILE)
        args = {**tags, "BASE_COMMIT": gate.BASE, "BASE_TREE": TREE,
                "AGENT_UID": str(os.getuid()), "AGENT_GID": str(os.getgid())}
        cmd = ["docker", "build", "--network=none", "--pull=false", "--tag", tag]
        for key, value in args.items():
            cmd += ["--build-arg", key + "=" + value]
        subprocess.run([*cmd, str(context)], check=True, timeout=900)
    if any(pilot.inspect_image(tags[k])["Id"] != ids[k] for k in tags):
        raise RuntimeError("local image reference drift")
    return pilot.inspect_image(tag)["Id"]


def check_worker_tree(image):
    cmd = ["docker", "run", "--rm", *pilot.flags(), image, "-i",
           "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null", "GIT_OPTIONAL_LOCKS=0",
           "/opt/sofie-test-env/bin/python", "-c", live.WORKTREE_CHECK, "/testbed"]
    result = subprocess.run(cmd, capture_output=True, timeout=90, check=True)
    row = json.loads(result.stdout)
    if row.get("tracked_entries") != 3323 or row.get("mismatch_count") != 0:
        raise RuntimeError("raw Pylint worktree mismatch")
    return row


def assert_isolated(name):
    info = json.loads(pilot.output(["docker", "inspect", name], timeout=30))[0]
    hc = info["HostConfig"]
    if (info["Mounts"] or hc["NetworkMode"] != "none" or hc["Privileged"]
            or "ALL" not in (hc.get("CapDrop") or []) or hc.get("Devices")
            or hc.get("PidMode") not in ("", "private") or hc.get("IpcMode") != "private"
            or not any(str(x).startswith("no-new-privileges") for x in hc.get("SecurityOpt", []))
            or info["Config"]["User"] != str(os.getuid()) + ":" + str(os.getgid())
            or hc["Memory"] != 5 * 1024**3 or hc["PidsLimit"] != 256
            or hc["NanoCpus"] != 2_000_000_000):
        raise RuntimeError("Pylint worker isolation mismatch")


class Tests(unittest.TestCase):
    def test_unreviewed_source_blocked(self):
        for row in ({}, {"status": "AUDIT_COMPLETE"}, None):
            with self.assertRaises(ValueError):
                reviewed_source(row)

    def test_fixture_scope(self):
        raw = fixture_source()
        self.assertNotIn(OLD_COMMAND.encode(), raw)
        self.assertIn(NEW_COMMAND.encode(), raw)
        self.assertIn(b"import pathlib, pylint", raw)

    def test_offline_image_construction(self):
        self.assertIn("COPY --from=runtime /opt/opencode/", DOCKERFILE)
        self.assertNotIn("bun install", DOCKERFILE)
        self.assertNotIn("evaluator-instance", DOCKERFILE)
        self.assertIn('test "$(git -C /testbed write-tree)" = "$BASE_TREE"', DOCKERFILE)


def main():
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
    run_id = "pylint-worker-preflight-" + uuid.uuid4().hex
    directory = state / "runs" / run_id
    directory.mkdir(mode=0o700)
    name = "sofie-" + run_id
    receipt = {"kind": "pylint_worker_preflight", "run_id": run_id, "status": "FAIL_OR_UNKNOWN",
               "instance_id": multi.FIRST, "canonical_tree": TREE, "base_commit": gate.BASE,
               "official_image_id": gate.IMAGE, "runtime_image_id": RUNTIME,
               "model_requests": 0, "live_execution_authorized": False,
               "source_sha256": verified.sha(Path(__file__))}
    created = False
    try:
        task = gate.bind(state)
        reviewed_source(correctness.load_json(state / "runs" / SOURCE_RUN / "receipt.json"))
        receipt["storage_before"] = multi.disk_check(state, 20)
        raw = fixture_source()
        receipt["fixture_sha256"] = hashlib.sha256(raw).hexdigest()
        image = build_worker()
        receipt["worker_image_id"] = image
        if multi.image_identity(task["image"])["id"] != gate.IMAGE:
            raise RuntimeError("official image changed")
        receipt["raw_tree_check"] = check_worker_tree(image)
        receipt["storage_after_build"] = multi.disk_check(state, 10)
        cmd = ["docker", "create", "-i", "--name", name, *pilot.flags(), image, "-i",
               "HOME=/home/sofie-agent", "PATH=/opt/sofie-test-env/bin:/usr/local/bin:/usr/bin:/bin",
               "SHELL=/bin/bash", "CI=1", "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null",
               "PYTHONDONTWRITEBYTECODE=1", "/opt/sofie-test-env/bin/python", "-", "--container"]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=30)
        created = True
        assert_isolated(name)
        with (directory / "stdout.log").open("wb") as out, (directory / "stderr.log").open("wb") as err:
            proc = subprocess.run(["docker", "start", "-ai", name], input=raw, stdout=out, stderr=err,
                                  timeout=420, check=False)
        receipt["container_exit"] = proc.returncode
        rows = [json.loads(line) for line in correctness.bounded_read(directory / "stdout.log", 1_000_000).splitlines()
                if line.startswith(b'{"kind": "stock_cli_tool_container_probe"')]
        if len(rows) == 1:
            receipt["worker"] = rows[0]
        if len(rows) != 1 or proc.returncode != 0 or rows[0]["status"] != "PASS":
            raise RuntimeError("native Pylint CLI fixture blocked; inspect private stderr.log")
        if pilot.output(["docker", "inspect", "--format", "{{.State.Running}}", name], timeout=30) != "false":
            raise RuntimeError("worker still running")
        patch = pilot.collect(name, image, directory)
        target = directory / "candidate.patch"
        target.write_text(patch, encoding="utf-8")
        receipt["patch_sha256"] = verified.sha(target)
        if receipt["patch_sha256"] != stock.EXPECTED_PATCH:
            raise RuntimeError("marker patch mismatch")
        receipt["status"] = "PASS"
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        receipt["error_type"] = type(exc).__name__
        print("BLOCKED:", str(exc), file=sys.stderr)
    finally:
        receipt["container_removed"] = not created or subprocess.run(
            ["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=30).returncode == 0
        if not receipt["container_removed"]:
            receipt["status"] = "FAIL_OR_UNKNOWN"
        verified.write_json(directory / "receipt.json", receipt)
        print(json.dumps(receipt, indent=2))
        print("Private receipt:", directory / "receipt.json")
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("BLOCKED:", str(exc), file=sys.stderr)
        sys.exit(2)
