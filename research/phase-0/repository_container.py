"""Trusted image-side checks and patch collection; no evaluator data."""
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path("/testbed")
MAX_FILES = 40000
MAX_BYTES = 250_000_000
MAX_PATCH = 1_000_000


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null",
                                    "-c", "core.fsmonitor=false", *args], cwd=str(cwd))


def security_checks():
    if os.geteuid() == 0:
        raise RuntimeError("root agent")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    if int(status["CapEff"].strip(), 16) or status["NoNewPrivs"].strip() != "1":
        raise RuntimeError("privilege check")
    if set(os.listdir("/sys/class/net")) != {"lo"}:
        raise RuntimeError("network check")
    if Path("/var/run/docker.sock").exists() or Path("/run/docker.sock").exists():
        raise RuntimeError("Docker socket visible")
    if any(k in os.environ for k in ("SOFIE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "HF_TOKEN", "GITHUB_TOKEN")):
        raise RuntimeError("credential environment")
    if git("rev-list", "--all", "--count").strip() != b"1" or git("remote").strip():
        raise RuntimeError("unexpected git history")
    if git("rev-parse", "HEAD^{tree}").decode().strip() != Path("/opt/sofie-base-tree").read_text().strip():
        raise RuntimeError("baseline tree mismatch")
    if git("status", "--porcelain").strip():
        raise RuntimeError("dirty baseline")


def run_agent(model):
    security_checks()
    if not Path("/relay/api.sock").is_socket():
        raise RuntimeError("relay socket absent")
    # Import verifies that the editable checkout and task Python work under the
    # nonroot account, not merely that an executable exists.
    subprocess.run([sys.executable, "-c",
                    "import pathlib,sympy; assert pathlib.Path(sympy.__file__).resolve().is_relative_to(pathlib.Path('/testbed'))" if sys.version_info >= (3, 9) else
                    "import sympy; assert sympy.__file__.startswith('/testbed/')"],
                   cwd=str(ROOT), check=True, timeout=30)
    print(json.dumps({"kind": "repository_container", "status": "PASS",
                      "uid": os.geteuid(), "network": "loopback_only",
                      "base_commit": Path("/opt/sofie-base-commit").read_text().strip(),
                      "base_tree": Path("/opt/sofie-base-tree").read_text().strip(),
                      "official_image_head": Path("/opt/sofie-image-head").read_text().strip(),
                      "official_image_tree": Path("/opt/sofie-image-tree").read_text().strip()}), flush=True)
    cmd = ["/usr/local/bin/bun", "run", "/opt/opencode/packages/sdk/test/sofie-repository.ts",
           "/relay/api.sock", model, str(ROOT), "/relay/input.json"]
    os.chdir("/opt/opencode/packages/sdk")
    os.execv(cmd[0], cmd)


def extract_candidate(stream, dest):
    """Read the stopped container's archive into a separate disposable container.
    Never extract the model workspace into the host, never use its .git directory.
    This pilot fails closed for symlinks, hardlinks and special files.
    """
    seen = set()
    total = 0
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != "testbed":
                raise RuntimeError("unexpected archive path")
            rel = path.parts[1:]
            if not rel or ".git" in rel:
                continue
            if rel in seen or len(seen) >= MAX_FILES:
                raise RuntimeError("archive entry bound")
            seen.add(rel)
            target = dest.joinpath(*rel)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile() or member.size < 0:
                raise RuntimeError("unsupported archive entry")
            total += member.size
            if total > MAX_BYTES:
                raise RuntimeError("archive byte bound")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
            target.chmod(0o755 if member.mode & 0o111 else 0o644)


def collect_patch():
    security_checks()
    if Path("/relay").exists():
        raise RuntimeError("collector must not have the inference mount")
    with tempfile.TemporaryDirectory(prefix="sofie-candidate-") as tmp:
        candidate = Path(tmp)
        extract_candidate(sys.stdin.buffer, candidate)
        flags = ["--git-dir=/testbed/.git", "--work-tree=" + str(candidate)]
        git(*flags, "add", "-A", cwd=candidate)
        patch = git(*flags, "diff", "--cached", "--binary", "--no-ext-diff",
                    "--no-textconv", "HEAD", "--", cwd=candidate)
        if len(patch) > MAX_PATCH:
            raise RuntimeError("patch byte bound")
        sys.stdout.buffer.write(patch)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "agent":
        run_agent(sys.argv[2])
    elif sys.argv[1:] == ["collect"]:
        collect_patch()
    else:
        raise SystemExit("invalid container command")
