"""M01.2: private, content-addressed repository artifacts on local Linux.

No second workflow ledger. A future checkpoint stores the manifest SHA-256,
and resolves it through load(). Only cooperating local processes under the
operator UID are supported; this is not isolation from that UID. The store
must reside on a local filesystem supporting directory fsync and flock.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import shutil
import stat
import time
import uuid

import sofie_git_snapshot as snap

DIR_FLAGS=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
FILE_FLAGS=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
STAGE=re.compile(r"\.stage-[a-f0-9]{32}")
DIGEST=re.compile(r"[a-f0-9]{64}")
TIMEOUT=120


def check(ok,message):
    snap.require(ok,message)


def artifact_name(digest):
    check(type(digest) is str and bool(DIGEST.fullmatch(digest)),"Invalid artifact identity.")
    return "repo-"+digest


def private_dir(fd):
    s=os.fstat(fd)
    check(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077,
          "Artifact directory must be private and operator-owned.")


@contextmanager
def directory(path,*,parent=None):
    fd=os.open(path,DIR_FLAGS,dir_fd=parent)
    try:
        private_dir(fd)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def store(parent):
    with directory(parent) as fd:
        deadline=time.monotonic()+TIMEOUT
        while True:
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except BlockingIOError:
                check(time.monotonic()<deadline,"Artifact store lock timed out.")
                time.sleep(.05)
        try:
            yield fd
        finally:
            fcntl.flock(fd,fcntl.LOCK_UN)


def names(fd,limit):
    result=[]
    with os.scandir(fd) as entries:
        for entry in entries:
            check(len(result)<limit,"Artifact directory inventory exceeds bound.")
            result.append(entry.name)
    return sorted(result)


def identity(st):
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_nlink,
            st.st_size,st.st_mtime_ns,st.st_ctime_ns)


def read_file(fd,name,limit,*,metadata=False):
    handle=os.open(name,FILE_FLAGS,dir_fd=fd)
    try:
        before=os.fstat(handle)
        mode=stat.S_IMODE(before.st_mode)
        check(stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid()
              and before.st_nlink==1 and mode in ((0o600,) if metadata else (0o600,0o700))
              and 0<=before.st_size<=limit,"Unsafe or oversized artifact file.")
        with os.fdopen(os.dup(handle),"rb") as stream:
            data=stream.read(limit+1)
        after=os.fstat(handle)
        check(len(data)==before.st_size and identity(before)==identity(after),
              "Artifact file changed during read.")
        return data,mode
    finally:
        os.close(handle)


def read_artifact(fd,digest):
    check(names(fd,4)==["commit.object","manifest.json","source"],
          "Unexpected artifact top-level inventory.")
    manifest,_=read_file(fd,"manifest.json",snap.MAX_MANIFEST,metadata=True)
    proof,_=read_file(fd,"commit.object",snap.MAX_COMMIT,metadata=True)
    files={}
    modes={}
    dirs=set()
    total=0
    deadline=time.monotonic()+TIMEOUT

    def visit(node,prefix):
        nonlocal total
        check(time.monotonic()<deadline,"Artifact read timed out.")
        for name in names(node,snap.MAX_FILES+snap.MAX_DIRS):
            check(time.monotonic()<deadline,"Artifact read timed out.")
            path=snap.valid_path(prefix+name)
            info=os.stat(name,dir_fd=node,follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                check(len(dirs)<snap.MAX_DIRS-1 and len(path.split("/"))<snap.MAX_DEPTH,
                      "Artifact directory bound exceeded.")
                dirs.add(path)
                with directory(name,parent=node) as child:
                    visit(child,path+"/")
            else:
                check(len(files)<snap.MAX_FILES,"Artifact file count exceeds bound.")
                data,mode=read_file(node,name,min(snap.MAX_FILE,snap.MAX_BYTES-total))
                total+=len(data)
                files[path]=data
                modes[path]="100755" if mode==0o700 else "100644"
    with directory("source",parent=fd) as src:
        visit(src,"")
    result=snap.restore(manifest,proof,files,digest)
    expected_dirs=set()
    for entry in result.entries:
        check(modes[entry.path]==entry.mode,"Artifact executable mode mismatch.")
        parts=entry.path.split("/")
        expected_dirs.update("/".join(parts[:i]) for i in range(1,len(parts)))
    check(dirs==expected_dirs,"Artifact directory inventory mismatch.")
    return result


def load(parent,digest):
    """Resolve an immutable ledger pointer; reverify every byte on every load."""
    name=artifact_name(digest)
    try:
        with store(parent) as root, directory(name,parent=root) as artifact:
            return read_artifact(artifact,digest)
    except OSError as exc:
        raise snap.SnapshotError("Artifact unavailable or unsafe.") from exc


def cleanup_staging(root):
    # Called only under the exclusive store lock. No other cooperating publisher
    # can be writing a staging directory. Never remove a committed artifact.
    check(shutil.rmtree.avoids_symlink_attacks,"Safe staging cleanup unavailable.")
    for name in names(root,100000):
        if STAGE.fullmatch(name):
            with directory(name,parent=root):
                pass
            shutil.rmtree(name,dir_fd=root)
    os.fsync(root)


def write_file(fd,name,data,mode):
    handle=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode,dir_fd=fd)
    with os.fdopen(handle,"wb") as out:
        os.fchmod(out.fileno(),mode)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def write_stage(fd,snapshot,manifest):
    os.mkdir("source",0o700,dir_fd=fd)

    def place(node,parts,entry):
        if len(parts)==1:
            write_file(node,parts[0],entry.data,0o700 if entry.mode=="100755" else 0o600)
            return
        try:
            os.mkdir(parts[0],0o700,dir_fd=node)
        except FileExistsError:
            pass
        with directory(parts[0],parent=node) as child:
            place(child,parts[1:],entry)
            os.fsync(child)
    with directory("source",parent=fd) as src:
        for entry in snapshot.entries:
            place(src,entry.path.split("/"),entry)
        os.fsync(src)
    write_file(fd,"manifest.json",snap.canonical(manifest)+b"\n",0o600)
    write_file(fd,"commit.object",snapshot.commit_object,0o600)
    os.fsync(fd)


def publish(snapshot,parent,approved_digest):
    """Atomically publish after full readback; reuse only verified identical data."""
    snap.validate_snapshot(snapshot)
    name=artifact_name(approved_digest)
    manifest=snapshot.manifest()
    check(snapshot.digest()==approved_digest,"Exact snapshot manifest approval required.")
    parent=Path(parent).absolute()
    stage=".stage-"+uuid.uuid4().hex
    reused=False
    try:
        with store(parent) as root:
            cleanup_staging(root)
            try:
                existing=os.stat(name,dir_fd=root,follow_symlinks=False)
            except FileNotFoundError:
                existing=None
            if existing is not None:
                # Do not replace or delete a conflicting/corrupted artifact.
                with directory(name,parent=root) as artifact:
                    check(read_artifact(artifact,approved_digest)==snapshot,"Artifact identity conflict.")
                reused=True
                os.fsync(root)
            else:
                os.mkdir(stage,0o700,dir_fd=root)
                try:
                    with directory(stage,parent=root) as fd:
                        write_stage(fd,snapshot,manifest)
                        check(read_artifact(fd,approved_digest)==snapshot,"Artifact readback mismatch.")
                    os.rename(stage,name,src_dir_fd=root,dst_dir_fd=root)
                    os.fsync(root)
                except BaseException:
                    # A failed parent fsync after rename is not success. Leave
                    # the fully written final artifact for verified retry.
                    try:
                        shutil.rmtree(stage,dir_fd=root)
                    except FileNotFoundError:
                        pass
                    raise
        folder=parent/name
        return {"status":"EXPORTED","directory":str(folder),"source":str(folder/"source"),
                "manifest_sha256":approved_digest,"artifact_id":approved_digest,
                "reused":reused,"files":manifest["files"],"bytes":manifest["bytes"],
                "commit":snapshot.commit,"tree":snapshot.tree,"project_modified":False,
                "disclosure_authorized":False}
    except OSError as exc:
        raise snap.SnapshotError("Artifact publication failed; retry only after verification.") from exc
