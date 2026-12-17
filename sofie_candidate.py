"""M02.3: stopped-worker archive validation and immutable candidate delta.

The candidate references the existing committed snapshot artifact, not a
fabricated Git commit. All candidate bytes are untrusted; no host extraction.
"""
import difflib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import uuid

import sofie_artifacts as store
import sofie_git_snapshot as snap

MAX_ARCHIVE=96*1024**2
MAX_DIFF=8*1024**2
HEX=re.compile(r"[a-f0-9]{64}")
ATTEMPT=re.compile(r"[a-f0-9]{32}")

def check(ok,label):
    snap.require(ok,label)

def directories(base):
    return {"/".join(e.path.split("/")[:i]) for e in base.entries
            for i in range(1,len(e.path.split("/")))}

def archive_files(raw,base,writable):
    snap.validate_snapshot(base)
    entries={e.path:e for e in base.entries}
    writable=set(writable)
    check(bool(writable) and writable<=entries.keys(),"Invalid approved change scope.")
    check(type(raw) is bytes and 0<len(raw)<=MAX_ARCHIVE and len(raw)%512==0,
          "Candidate archive bound.")
    expected_dirs=directories(base)
    files={}
    dirs=set()
    seen=set()
    total=0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as archive:
            for m in archive:
                path=m.name
                if path.startswith("./"):
                    path=path[2:]
                if path=="." and m.isdir():
                    check("." not in seen,"Duplicate archive root.")
                    seen.add(".")
                    continue
                snap.valid_path(path)
                check(path not in seen,"Duplicate archive path.")
                seen.add(path)
                check(len(seen)<=snap.MAX_FILES+snap.MAX_DIRS+1,"Archive inventory bound.")
                check(not m.sparse and set(m.pax_headers)<={"path"},"Unexpected archive metadata.")
                if m.isdir():
                    check(path in expected_dirs and m.mode==0o755 and m.size==0,"Directory inventory or mode mismatch.")
                    dirs.add(path)
                    continue
                check(m.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and path in entries,
                      "Unexpected file, link or special entry.")
                entry=entries[path]
                check(m.mode==int(entry.mode,8)%4096 and 0<=m.size<=snap.MAX_FILE,
                      "Candidate mode or file size mismatch.")
                total+=m.size
                check(total<=snap.MAX_BYTES,"Candidate aggregate byte bound.")
                with archive.extractfile(m) as source:
                    data=source.read(m.size+1)
                check(len(data)==m.size,"Truncated candidate data.")
                check(path in writable or data==entry.data,"Unauthorized mutation.")
                files[path]=data
            check(len(raw)-archive.offset>=1024 and not any(raw[archive.offset:]),"Archive terminator or trailing data.")
    except (tarfile.TarError,UnicodeError,OSError) as exc:
        raise snap.SnapshotError("Invalid candidate archive.") from exc
    check(set(files)==entries.keys() and dirs==expected_dirs,"Candidate inventory mismatch.")
    return files

def candidate_manifest(base,files,writable,attempt,worker,image):
    snap.validate_snapshot(base)
    entries={e.path:e for e in base.entries}
    writable=set(writable)
    check(type(attempt) is str and ATTEMPT.fullmatch(attempt) and
          type(worker) is str and HEX.fullmatch(worker) and
          type(image) is str and image.startswith("sha256:") and HEX.fullmatch(image[7:]),
          "Invalid attempt binding.")
    check(set(files)==entries.keys() and bool(writable) and writable<=entries.keys(),"Candidate scope mismatch.")
    changed=[]
    rows=[]
    total=0
    diff=[]
    diff_bytes=0
    for path,entry in entries.items():
        data=files[path]
        check(type(data) is bytes and len(data)<=snap.MAX_FILE,"Candidate byte bound.")
        total+=len(data)
        check(total<=snap.MAX_BYTES,"Candidate aggregate byte bound.")
        rows.append({"path":path,"mode":entry.mode,"bytes":len(data),"sha256":snap.sha(data)})
        if data==entry.data:
            continue
        check(path in writable,"Unauthorized mutation.")
        check(b"\0" not in data and b"\0" not in entry.data,"Binary mutation unsupported.")
        try:
            before=entry.data.decode("utf-8")
            after=data.decode("utf-8")
        except UnicodeError as exc:
            raise snap.SnapshotError("Binary mutation unsupported.") from exc
        changed.append(path)
        for line in difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),
                                         fromfile="a/"+path,tofile="b/"+path):
            line=line if line.endswith("\n") else line+"\n\\ No newline at end of file\n"
            encoded=line.encode()
            diff_bytes+=len(encoded)
            check(diff_bytes<=MAX_DIFF,"Review diff byte bound.")
            diff.append(encoded)
    review=b"".join(diff)
    manifest={"schema":"repository-candidate/v1","base_manifest_sha256":base.digest(),
              "base_commit":base.commit,"attempt_id":attempt,"worker_id":worker,"image_id":image,
              "writable":sorted(writable),"changed":changed,"entries":rows,
              "review_sha256":snap.sha(review),"correctness":"UNKNOWN"}
    return manifest,review

def load_at(fd,base,digest):
    encoded,_=store.read_file(fd,"manifest.json",snap.MAX_MANIFEST,metadata=True)
    check(encoded.endswith(b"\n") and snap.sha(encoded[:-1])==digest,"Candidate manifest digest mismatch.")
    doc=json.loads(encoded)
    check(type(doc) is dict and doc.get("schema")=="repository-candidate/v1" and
          doc.get("base_manifest_sha256")==base.digest(),"Candidate base mismatch.")
    check(store.names(fd,4)==["changes","manifest.json","review.diff"],"Candidate artifact inventory.")
    files={e.path:e.data for e in base.entries}
    changed=doc.get("changed")
    check(type(changed) is list and len(changed)<=len(files) and len(set(changed))==len(changed)
          and set(changed)<=files.keys(),"Candidate change inventory.")
    with store.directory("changes",parent=fd) as child:
        check(store.names(child,len(changed)+1)==[f"{i:05d}" for i in range(len(changed))],"Candidate blob inventory.")
        for i,path in enumerate(changed):
            files[path],_=store.read_file(child,f"{i:05d}",snap.MAX_FILE,metadata=True)
    manifest,review=candidate_manifest(base,files,doc["writable"],doc["attempt_id"],doc["worker_id"],doc["image_id"])
    saved,_=store.read_file(fd,"review.diff",MAX_DIFF,metadata=True)
    check(snap.canonical(manifest)+b"\n"==encoded and review==saved,"Candidate readback mismatch.")
    return manifest,files,review

def load(parent,base,digest):
    check(type(digest) is str and HEX.fullmatch(digest),"Invalid candidate identity.")
    with store.store(parent) as root,store.directory("candidate-"+digest,parent=root) as fd:
        return load_at(fd,base,digest)

def publish(parent,base,files,writable,attempt,worker,image):
    manifest,review=candidate_manifest(base,files,writable,attempt,worker,image)
    encoded=snap.canonical(manifest)
    check(len(encoded)<=snap.MAX_MANIFEST,"Candidate manifest exceeds bound.")
    digest=snap.sha(encoded)
    name="candidate-"+digest
    stage=".stage-"+uuid.uuid4().hex
    with store.store(parent) as root:
        store.cleanup_staging(root)
        try:
            existing=os.stat(name,dir_fd=root,follow_symlinks=False)
        except FileNotFoundError:
            existing=None
        if existing is None:
            os.mkdir(stage,0o700,dir_fd=root)
            try:
                with store.directory(stage,parent=root) as fd:
                    os.mkdir("changes",0o700,dir_fd=fd)
                    with store.directory("changes",parent=fd) as child:
                        for i,path in enumerate(manifest["changed"]):
                            store.write_file(child,f"{i:05d}",files[path],0o600)
                        os.fsync(child)
                    store.write_file(fd,"manifest.json",encoded+b"\n",0o600)
                    store.write_file(fd,"review.diff",review,0o600)
                    os.fsync(fd)
                    check(load_at(fd,base,digest)==(manifest,files,review),"Candidate readback failed.")
                os.rename(stage,name,src_dir_fd=root,dst_dir_fd=root)
                os.fsync(root)
            finally:
                try:
                    shutil.rmtree(stage,dir_fd=root)
                except FileNotFoundError:
                    pass
        else:
            with store.directory(name,parent=root) as fd:
                check(load_at(fd,base,digest)==(manifest,files,review),"Candidate identity conflict.")
    return {"status":"REVIEW_READY" if manifest["changed"] else "NO_CHANGE",
            "candidate_sha256":digest,"base_manifest_sha256":base.digest(),
            "attempt_id":attempt,"changed_files":manifest["changed"],"review_sha256":manifest["review_sha256"],
            "review_path":str(Path(parent)/name/"review.diff"),"project_modified":False,"correctness":"UNKNOWN"}
