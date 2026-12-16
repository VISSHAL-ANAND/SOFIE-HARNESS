"""M01.4: credential-free repository capture/publication resource measurement.

Explicitly invoked in CI only for the scale acceptance gate. Each measured
case uses a fresh Python process; Linux ru_maxrss is KiB. Synthetic source
hits the exact file and aggregate byte ceilings with bounded generated data.
No inference, dependency install, or network.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

import sofie_artifacts as art
import sofie_git_snapshot as snap


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],
        env=snap.git_environment(),stderr=subprocess.DEVNULL,timeout=60)


def worker(root,commit):
    with tempfile.TemporaryDirectory(prefix="sofie-scale-artifacts-") as tmp:
        parent=Path(tmp)
        t=time.monotonic()
        source=snap.capture(root,commit)
        capture_seconds=time.monotonic()-t
        manifest=source.manifest()
        tracked=git(root,"ls-tree","-r","-z",commit).split(b"\x00")
        assert len(source.entries)==len([x for x in tracked if x])
        assert source.tree==git(root,"rev-parse",commit+"^{tree}").decode().strip()
        t=time.monotonic()
        receipt=art.publish(source,parent,source.digest())
        publish_seconds=time.monotonic()-t
        identity=source.digest()
        del source
        t=time.monotonic()
        restored=art.load(parent,identity)
        reload_seconds=time.monotonic()-t
        assert restored.digest()==identity
        assert receipt["artifact_id"]==identity and not receipt["reused"]
        return {"status":"PASS","commit":commit,"tree":restored.tree,
                "files":manifest["files"],"bytes":manifest["bytes"],
                "max_file_bytes":max(len(e.data) for e in restored.entries),
                "capture_seconds":round(capture_seconds,3),
                "publish_seconds":round(publish_seconds,3),
                "reload_seconds":round(reload_seconds,3),
                "python_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "child_peak_rss_kib":resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                "manifest_sha256":identity,"model_inference":False}


def run_worker(root,commit):
    result=subprocess.check_output([sys.executable,str(Path(__file__).resolve()),
        "--worker","--root",str(root),"--commit",commit],timeout=180)
    return json.loads(result)


def build_scale(root):
    root.mkdir()
    git(root,"init","-q","--object-format=sha1")
    git(root,"config","user.name","Scale fixture")
    git(root,"config","user.email","fixture@example.invalid")
    # 31 files at maximum individual size, 9968 small files, one remainder.
    # Every byte and file count is accounted for. Compression makes this a
    # synthetic ceiling test, not a representative workload benchmark.
    large=31
    small=snap.MAX_FILES-large-1
    tiny=128
    tail=snap.MAX_BYTES-large*snap.MAX_FILE-small*tiny
    assert 0<tail<=snap.MAX_FILE and small>0
    for i in range(small):
        dest=root/"a"/f"d{i//100:04d}"/f"f{i:05d}.txt"
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(f"{i:08d}".encode()+b"x"*(tiny-8))
    for i in range(large+1):
        dest=root/"b"/f"large{i:02d}.txt"
        dest.parent.mkdir(parents=True,exist_ok=True)
        size=snap.MAX_FILE if i<large else tail
        dest.write_bytes(bytes([65+i%26])*size)
    git(root,"add","-A")
    git(root,"commit","-qm","Synthetic exact repository ceiling")
    return git(root,"rev-parse","HEAD").decode().strip()


def measure(root,commit):
    actual=run_worker(root,commit)
    with tempfile.TemporaryDirectory(prefix="sofie-scale-repo-") as tmp:
        fixture=Path(tmp)/"repo"
        pinned=build_scale(fixture)
        maximum=run_worker(fixture,pinned)
        assert maximum["files"]==snap.MAX_FILES and maximum["bytes"]==snap.MAX_BYTES
        assert maximum["max_file_bytes"]==snap.MAX_FILE
        # One additional empty committed file exceeds file count, but not
        # aggregate source bytes. Confirm explicit failure rather than truncate.
        (fixture/"zz-extra.txt").write_bytes(b"")
        git(fixture,"add","-A")
        git(fixture,"commit","-qm","Over file ceiling")
        over=git(fixture,"rev-parse","HEAD").decode().strip()
        try:
            snap.capture(fixture,over)
        except snap.SnapshotError as exc:
            assert str(exc)=="Repository file count exceeds bound.",str(exc)
        else:
            raise AssertionError("Over-limit repository unexpectedly accepted")
    return {"status":"PASS","kind":"M01.4-resource-envelope","python":sys.version.split()[0],
            "git":git(root,"--version").decode().strip(),"platform":sys.platform,
            "actual":actual,"synthetic_exact_limits":maximum,
            "over_limit":"REJECTED_FILE_COUNT","scope":"single CI machine; synthetic compressible fixture, not a performance benchmark",
            "model_inference":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path.cwd())
    parser.add_argument("--commit",required=True)
    parser.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    if sys.platform!="linux":
        raise SystemExit("Linux resource measurement required")
    value=worker(args.root,args.commit) if args.worker else measure(args.root,args.commit)
    print(json.dumps(value,sort_keys=True))


if __name__=="__main__":
    main()
