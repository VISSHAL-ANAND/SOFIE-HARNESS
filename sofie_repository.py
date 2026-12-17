"""Approved source snapshots and reviewable change sets, without host mutations."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid

import sofie_runtime as runtime

MAX_SNAPSHOT = 65536


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_source(root, name, *, max_file=runtime.MAX_FILE):
    runtime.approved_files([name])
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        parts = name.split("/")
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > max_file:
                raise ValueError("Source must be a bounded single-link regular file.")
            data = stream.read(max_file + 1)
            after = os.fstat(stream.fileno())
        if (len(data) != before.st_size or len(data) > max_file or b"\0" in data
                or (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
                   (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise ValueError("Source changed during snapshot or contains unsupported bytes.")
        return data.decode("utf-8")
    finally:
        os.close(fd)


def snapshot(root, files, *, repository=False):
    names = runtime.approved_files(files)
    from sofie_git_snapshot import MAX_FILE as REPOSITORY_FILE, MAX_BYTES as REPOSITORY_BYTES
    captured = {name: read_source(root, name, max_file=REPOSITORY_FILE if repository else runtime.MAX_FILE) for name in names}
    if sum(len(v.encode()) for v in captured.values()) > (REPOSITORY_BYTES if repository else MAX_SNAPSHOT):
        raise ValueError("Selected source exceeds snapshot byte budget.")
    return captured


def hashes(source):
    return {name: digest(text.encode()) for name, text in source.items()}


def review_diff(before, after):
    if set(before) != set(after):
        raise ValueError("Candidate file inventory differs from approved source.")
    # Human-readable review artifact, not an auto-applicable git patch.
    lines = []
    for name in before:
        if before[name] == after[name]:
            continue
        for line in difflib.unified_diff(before[name].splitlines(keepends=True),
                                        after[name].splitlines(keepends=True),
                                        fromfile="a/" + name, tofile="b/" + name):
            lines.append(line)
            if not line.endswith("\n"):
                lines.append("\n\\ No newline at end of file\n")
    return "".join(lines)


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("Invalid private edit state directory.")
    return path


def save(path, value):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def candidate_source(root, receipt, names, session_id, initial_hashes):
    rid = receipt.get("build_id")
    if (not isinstance(rid, str) or not re.fullmatch(r"[a-f0-9]{32}", rid)
            or receipt.get("status") != "CANDIDATE_READY" or receipt.get("mode") != "LIVE"
            or receipt.get("session_id") != session_id or receipt.get("image") != runtime.IMAGE
            or receipt.get("source_hashes") != runtime.source_identity()
            or receipt.get("initial_hashes") != initial_hashes
            or receipt.get("container_removed") is not True
            or receipt.get("files") != names
            or set(receipt.get("artifacts", {})) != set(names)):
        raise ValueError("Candidate evidence does not match the approved snapshot.")
    build = root / ".sofie" / "builds" / rid
    directory = build / "candidate"
    for path in (build.parent, build, directory):
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("Unsafe candidate state.")
    after = {name: read_source(directory, name) for name in names}
    if hashes(after) != receipt["artifacts"]:
        raise ValueError("Candidate bytes do not match build receipt.")
    return after


def run(root, session, before, key, *, builder=runtime.build):
    names = runtime.approved_files(list(before))
    if not key or session["model"] not in runtime.protocol.MODELS:
        raise ValueError("Approved SOFIE model and credential required.")
    original = hashes(before)
    parent = private_dir(root / ".sofie" / "edits")
    rid = uuid.uuid4().hex
    directory = parent / rid
    directory.mkdir(mode=0o700)
    receipt = {"edit_id":rid, "session_id":session["id"],"model":session["model"],
               "files":names,"initial_hashes":original,"status":"RUNNING",
               "correctness":"UNKNOWN","project_modified":False,"external_fallback":False,
               "receipt_path":str(directory / "receipt.json")}
    save(directory / "receipt.json", receipt)
    try:
        # Preserve approved base bytes to support reproducible review.
        for name,text in before.items():
            dest = directory / "base" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(text.encode())
        work = {**session, "task":session["task"] +
                "\nUse the existing approved source files. Read relevant files, make only necessary changes, "
                "preserve unrelated behavior, and finish with a concise summary. No shell or tests are available."}
        candidate = builder(root, work, names, key, initial=before)
        receipt.update(build_id=candidate.get("build_id"), build_status=candidate.get("status"),
                       actual_upstream_attempts=candidate.get("actual_upstream_attempts"),
                       execution_control=candidate.get("execution_control"),
                       context_projection=candidate.get("context_projection"),
                       context_policy=candidate.get("context_policy"))
        if candidate.get("status") != "CANDIDATE_READY":
            receipt["status"] = "BUILD_BLOCKED"
        else:
            after = candidate_source(root, candidate, names, session["id"], original)
            changed = [name for name in names if before[name] != after[name]]
            text = review_diff(before, after)
            diff = directory / "review.diff"
            diff.write_bytes(text.encode())
            try:
                stale = hashes(snapshot(root, names)) != original
            except (OSError, ValueError):
                stale = True
            receipt.update(status="REVIEW_READY" if changed else "NO_CHANGE",
                           changed_files=changed, candidate_hashes=hashes(after),
                           candidate_directory=str(root/".sofie"/"builds"/candidate["build_id"]/"candidate"),
                           review_diff=str(diff), review_diff_sha256=digest(text.encode()),
                           working_tree_changed_since_snapshot=stale)
    except KeyboardInterrupt:
        receipt["status"] = "INTERRUPTED"
        raise
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        receipt.update(status="FAILED_OR_UNKNOWN", error_type=type(exc).__name__)
    finally:
        save(directory / "receipt.json", receipt)
    return receipt
