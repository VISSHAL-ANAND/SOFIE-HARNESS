"""RE-01: read a bounded, exact committed Git tree, never a working tree.

Local operator-owned Git repositories only. Git object access is read-only,
with replacement objects and lazy remote fetch disabled. No checkout, filters,
hooks, index changes, model calls, or automatic disclosure.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import tempfile
import time

MAX_FILES=10000
MAX_DIRS=10000
MAX_FILE=2*1024**2
MAX_BYTES=64*1024**2
MAX_TREE=4*1024**2
MAX_TREE_BYTES=16*1024**2
MAX_COMMIT=4*1024**2
MAX_MANIFEST=12*1024**2
MAX_DEPTH=32
MAX_PATH=512
TIMEOUT=120
MODES={"100644","100755"}
RESERVED={".git",".sofie",".ssh",".gnupg",".aws",".gitmodules",".gitconfig",
          ".netrc",".npmrc",".pypirc",".docker","credentials","secrets","private_keys"}
SECRET=re.compile(r"(?:^|[_.-])(?:secret|credential|password|api[_-]?key|private[_-]?key)s?(?:[_.-]|$)",re.I)


class SnapshotError(ValueError):
    pass


def require(ok,message):
    if not ok:
        raise SnapshotError(message)


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def valid_component(part):
    require(type(part) is str and part not in ("",".","..")
            and len(part.encode())<=255 and part.isascii()
            and all(32<=ord(c)<127 for c in part)
            and "/" not in part and "\\" not in part
            and part==part.strip() and not part.endswith("."),
            "Unsupported committed path component.")
    low=part.lower()
    require(low not in RESERVED and not (low==".env" or low.startswith(".env."))
            and not SECRET.search(part) and not low.endswith((".pem",".key",".p12",".pfx"))
            and low not in ("id_rsa","id_ed25519","id_ecdsa","id_dsa"),
            "Committed path requires exclusion or separate security review.")
    return part


def valid_path(path):
    require(type(path) is str and path.isascii() and len(path)<=MAX_PATH,"Committed path exceeds bound.")
    parts=path.split("/")
    require(len(parts)<=MAX_DEPTH,"Committed path depth exceeds bound.")
    for part in parts:
        valid_component(part)
    return path


def git_environment():
    # Do not inherit GIT_DIR, alternates, config injection, credentials, proxies,
    # SSH commands or repository-specific process environment.
    return {"PATH":os.defpath,"HOME":"/nonexistent","LANG":"C.UTF-8",
            "GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null",
            "GIT_CONFIG_SYSTEM":"/dev/null","GIT_OPTIONAL_LOCKS":"0",
            "GIT_NO_REPLACE_OBJECTS":"1","GIT_NO_LAZY_FETCH":"1",
            "GIT_ALLOW_PROTOCOL":"","GIT_TERMINAL_PROMPT":"0"}


def git_command(root,*args):
    return ["git","--no-replace-objects","-C",str(root),
            "-c","core.hooksPath=/dev/null","-c","core.fsmonitor=false",
            "-c","credential.helper=",*args]


def git_metadata(root,*args):
    try:
        return subprocess.check_output(git_command(root,*args),env=git_environment(),
                                       stderr=subprocess.DEVNULL,timeout=10).strip()
    except (OSError,subprocess.SubprocessError) as exc:
        raise SnapshotError("Local Git metadata unavailable.") from exc


def oid_ok(oid,algorithm):
    return algorithm in ("sha1","sha256") and type(oid) is str and bool(re.fullmatch(
        r"[a-f0-9]{40}" if algorithm=="sha1" else r"[a-f0-9]{64}",oid))


def object_id(kind,data,algorithm):
    return hashlib.new(algorithm,kind.encode()+b" "+str(len(data)).encode()+b"\0"+data).hexdigest()


def commit_tree(commit,raw,algorithm):
    """Validate the exact commit object and extract its immutable root tree."""
    require(oid_ok(commit,algorithm) and type(raw) is bytes and 0<len(raw)<=MAX_COMMIT,
            "Invalid commit proof.")
    require(object_id("commit",raw,algorithm)==commit,"Commit object identity mismatch.")
    first,separator,_=raw.partition(b"\n")
    require(bool(separator) and first.startswith(b"tree "),"Commit has no root tree.")
    try:
        tree=first[5:].decode("ascii")
    except UnicodeError as exc:
        raise SnapshotError("Invalid commit tree identity.") from exc
    require(oid_ok(tree,algorithm),"Invalid commit tree identity.")
    return tree


class ObjectReader:
    """One bounded cat-file batch process, verifying object bytes independently."""
    def __init__(self,root,algorithm):
        self.root,self.algorithm=root,algorithm
        self.buffer=bytearray()
        self.proc=None

    def __enter__(self):
        self.deadline=time.monotonic()+TIMEOUT
        try:
            self.proc=subprocess.Popen(git_command(self.root,"cat-file","--batch"),
                env=git_environment(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,bufsize=0)
        except OSError as exc:
            raise SnapshotError("Cannot start local Git object reader.") from exc
        return self

    def __exit__(self,exc_type,exc,tb):
        if self.proc is None:
            return
        p=self.proc
        try:
            p.stdin.close()
            if exc_type is not None:
                p.kill()
            try:
                code=p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
                if exc_type is None:
                    raise SnapshotError("Git object reader did not exit.")
            else:
                if exc_type is None:
                    require(code==0 and not self.buffer,"Git object reader ended unexpectedly.")
        finally:
            p.stdout.close()

    def fill(self):
        left=self.deadline-time.monotonic()
        require(left>0,"Git object reading deadline exceeded.")
        ready,_,_=select.select([self.proc.stdout],[],[],left)
        require(bool(ready),"Git object reading deadline exceeded.")
        chunk=os.read(self.proc.stdout.fileno(),65536)
        require(bool(chunk),"Incomplete Git object response.")
        self.buffer.extend(chunk)

    def line(self):
        while True:
            pos=self.buffer.find(b"\n")
            if pos>=0:
                require(pos<=256,"Invalid Git object header.")
                value=bytes(self.buffer[:pos])
                del self.buffer[:pos+1]
                return value
            require(len(self.buffer)<=256,"Invalid Git object header.")
            self.fill()

    def read_exact(self,n):
        while len(self.buffer)<n:
            self.fill()
        value=bytes(self.buffer[:n])
        del self.buffer[:n]
        return value

    def object(self,oid,kind,limit):
        require(oid_ok(oid,self.algorithm),"Invalid object identity.")
        require(time.monotonic()<self.deadline,"Git object reading deadline exceeded.")
        try:
            self.proc.stdin.write(oid.encode()+b"\n")
        except OSError as exc:
            raise SnapshotError("Git object request failed.") from exc
        header=self.line().split(b" ")
        require(len(header)==3 and header[0]==oid.encode() and header[1]==kind.encode()
                and bool(re.fullmatch(rb"0|[1-9][0-9]{0,8}",header[2])),
                "Missing object or unexpected Git object type.")
        size=int(header[2])
        require(size<=limit,"Git object exceeds approved byte bound.")
        data=self.read_exact(size)
        require(self.read_exact(1)==b"\n","Invalid Git batch framing.")
        actual=object_id(kind,data,self.algorithm)
        require(actual==oid,"Git object content hash mismatch.")
        return data


def tree_records(raw,algorithm):
    """Parse Git's exact tree object; never interpret paths as command arguments."""
    width=20 if algorithm=="sha1" else 32
    pos=0
    seen=set()
    while pos<len(raw):
        space=raw.find(b" ",pos)
        end=raw.find(b"\0",space+1) if space>=0 else -1
        require(space>pos and end>space+1 and end+1+width<=len(raw),"Malformed Git tree object.")
        try:
            mode=raw[pos:space].decode("ascii")
            name=valid_component(raw[space+1:end].decode("ascii"))
        except UnicodeError as exc:
            raise SnapshotError("Non-ASCII committed path unsupported in V1.") from exc
        require(name not in seen,"Duplicate Git tree path.")
        seen.add(name)
        require(mode in MODES or mode=="40000","Unsupported Git tree entry (link, submodule or special mode).")
        oid=raw[end+1:end+1+width].hex()
        pos=end+1+width
        yield mode,name,oid


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str
    oid: str
    data: bytes

    def record(self):
        return {"path":self.path,"mode":self.mode,"oid":self.oid,
                "bytes":len(self.data),"sha256":sha(self.data)}


@dataclass(frozen=True)
class Snapshot:
    commit: str
    tree: str
    algorithm: str
    entries: tuple
    commit_object: bytes

    def manifest(self):
        return {"schema":"git-committed-snapshot/v2","commit":self.commit,"tree":self.tree,
                "commit_proof":{"bytes":len(self.commit_object),"sha256":sha(self.commit_object)},
                "object_format":self.algorithm,"files":len(self.entries),
                "bytes":sum(len(e.data) for e in self.entries),
                "entries":[e.record() for e in self.entries]}

    def digest(self):
        return sha(canonical(self.manifest()))


def capture(root,commit):
    """Capture exactly a full committed object ID; dirty/untracked files ignored."""
    root=Path(root).resolve(strict=True)
    require(root.is_dir(),"Select a local Git repository root.")
    top=Path(os.fsdecode(git_metadata(root,"rev-parse","--show-toplevel"))).resolve()
    require(top==root,"Select the exact Git repository root (non-bare).")
    algorithm=git_metadata(root,"rev-parse","--show-object-format").decode("ascii")
    require(algorithm in ("sha1","sha256") and oid_ok(commit,algorithm),
            "An exact full commit object ID is required.")
    entries=[]
    directories=0
    tree_bytes=0
    total=0
    with ObjectReader(root,algorithm) as reader:
        raw=reader.object(commit,"commit",MAX_COMMIT)
        tree=commit_tree(commit,raw,algorithm)

        def visit(oid,prefix):
            nonlocal directories,tree_bytes,total
            directories+=1
            require(directories<=MAX_DIRS,"Repository directory count exceeds bound.")
            data=reader.object(oid,"tree",min(MAX_TREE,MAX_TREE_BYTES-tree_bytes))
            tree_bytes+=len(data)
            require(bool(data),"Empty Git trees unsupported in V1.")
            for mode,name,child in tree_records(data,algorithm):
                path=valid_path(prefix+name)
                if mode=="40000":
                    require(len(path.split("/"))<MAX_DEPTH,"Repository depth exceeds bound.")
                    visit(child,path+"/")
                else:
                    require(len(entries)<MAX_FILES,"Repository file count exceeds bound.")
                    blob=reader.object(child,"blob",min(MAX_FILE,MAX_BYTES-total))
                    total+=len(blob)
                    entries.append(Entry(path,mode,child,blob))
        visit(tree,"")
    require(bool(entries),"No supported committed files.")
    snapshot=Snapshot(commit,tree,algorithm,tuple(sorted(entries,key=lambda e:e.path)),raw)
    validate_snapshot(snapshot)
    return snapshot


def validate_snapshot(snapshot):
    """Rebuild the canonical Git tree identity from bounded exact file bytes.

    This also checks path conflicts and regular modes before private export.
    Revalidate the stored commit proof as well as the reconstructed tree.
    """
    require(isinstance(snapshot,Snapshot) and snapshot.algorithm in ("sha1","sha256")
            and oid_ok(snapshot.commit,snapshot.algorithm) and oid_ok(snapshot.tree,snapshot.algorithm),
            "Invalid snapshot identity.")
    require(commit_tree(snapshot.commit,snapshot.commit_object,snapshot.algorithm)==snapshot.tree,
            "Commit-to-tree binding mismatch.")
    require(isinstance(snapshot.entries,tuple) and 0<len(snapshot.entries)<=MAX_FILES,
            "Snapshot inventory exceeds bound.")
    tree={}
    seen=set()
    total=0
    for entry in snapshot.entries:
        require(isinstance(entry,Entry),"Invalid snapshot entry.")
        valid_path(entry.path)
        require(entry.path not in seen and type(entry.mode) is str and entry.mode in MODES and type(entry.data) is bytes
                and len(entry.data)<=MAX_FILE and oid_ok(entry.oid,snapshot.algorithm),"Invalid snapshot entry.")
        total+=len(entry.data)
        require(total<=MAX_BYTES,"Snapshot byte bound.")
        seen.add(entry.path)
        actual=object_id("blob",entry.data,snapshot.algorithm)
        require(actual==entry.oid,"Snapshot blob identity mismatch.")
        node=tree
        parts=entry.path.split("/")
        for part in parts[:-1]:
            node=node.setdefault(part,{})
            require(isinstance(node,dict),"Snapshot file/directory conflict.")
        require(parts[-1] not in node,"Snapshot file/directory conflict.")
        node[parts[-1]]=entry
    require(list(e.path for e in snapshot.entries)==sorted(seen),"Snapshot inventory order mismatch.")
    dirs=0
    tree_bytes=0
    def rebuild(node):
        nonlocal dirs,tree_bytes
        dirs+=1
        require(dirs<=MAX_DIRS,"Repository directory count exceeds bound.")
        records=[]
        for name,item in sorted(node.items(),key=lambda x:x[0]+("/" if isinstance(x[1],dict) else "")):
            mode,oid=("40000",rebuild(item)) if isinstance(item,dict) else (item.mode,item.oid)
            records.append(mode.encode()+b" "+name.encode()+b"\0"+bytes.fromhex(oid))
        raw=b"".join(records)
        tree_bytes+=len(raw)
        require(len(raw)<=MAX_TREE and tree_bytes<=MAX_TREE_BYTES,"Snapshot tree exceeds bound.")
        return object_id("tree",raw,snapshot.algorithm)
    require(rebuild(tree)==snapshot.tree,"Snapshot tree identity mismatch.")


def restore(manifest_bytes,commit_object,files,approved_digest):
    """Revalidate serialized snapshot evidence without trusting a mutable ref.

    The caller supplies bounded raw file bytes by path (no filesystem traversal
    here). M01.2 owns the safe disk reader and durable publication. Raw commit
    proof is private provenance, never part of the agent workspace.
    """
    require(type(manifest_bytes) is bytes and 0<len(manifest_bytes)<=MAX_MANIFEST,
            "Manifest exceeds byte bound.")
    require(type(approved_digest) is str and bool(re.fullmatch(r"[a-f0-9]{64}",approved_digest)),
            "Invalid approved manifest identity.")
    # The on-disk encoding permits exactly one trailing LF. Hash the canonical
    # representation, not a reserialized attacker-controlled JSON object.
    encoded=manifest_bytes[:-1] if manifest_bytes.endswith(b"\n") else manifest_bytes
    require(sha(encoded)==approved_digest,"Manifest approval mismatch.")
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,"Duplicate manifest field.")
            result[key]=value
        return result
    def reject_constant(_):
        raise SnapshotError("Nonfinite manifest value.")
    try:
        doc=json.loads(encoded.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject_constant)
    except (UnicodeError,ValueError,RecursionError) as exc:
        raise SnapshotError("Malformed snapshot manifest.") from exc
    require(type(doc) is dict and set(doc)=={"schema","commit","tree","object_format","commit_proof",
            "files","bytes","entries"} and doc["schema"]=="git-committed-snapshot/v2",
            "Unsupported snapshot manifest schema; recapture older snapshots.")
    require(type(files) is dict and type(doc["entries"]) is list
            and 0<len(doc["entries"])<=MAX_FILES and len(files)==len(doc["entries"]),
            "Manifest file inventory mismatch.")
    require(type(doc["files"]) is int and doc["files"]==len(files)
            and type(doc["bytes"]) is int and 0<=doc["bytes"]<=MAX_BYTES,
            "Invalid manifest totals.")
    require(type(commit_object) is bytes and 0<len(commit_object)<=MAX_COMMIT,
            "Invalid commit proof.")
    require(doc["commit_proof"]=={"bytes":len(commit_object),"sha256":sha(commit_object)},
            "Commit proof digest mismatch.")
    entries=[]
    seen=set()
    total=0
    for record in doc["entries"]:
        require(type(record) is dict and set(record)=={"path","mode","oid","bytes","sha256"},
                "Invalid manifest entry.")
        path=valid_path(record["path"])
        require(path not in seen and path in files,"Manifest file inventory mismatch.")
        seen.add(path)
        data=files[path]
        require(type(data) is bytes and len(data)<=MAX_FILE
                and type(record["bytes"]) is int and record["bytes"]==len(data)
                and record["sha256"]==sha(data),"Manifest file content mismatch.")
        total+=len(data)
        require(total<=MAX_BYTES,"Manifest source byte bound exceeded.")
        entries.append(Entry(path,record["mode"],record["oid"],data))
    require(total==doc["bytes"],"Manifest source total mismatch.")
    snapshot=Snapshot(doc["commit"],doc["tree"],doc["object_format"],tuple(entries),commit_object)
    validate_snapshot(snapshot)
    # Strict round trip rejects extra types (including bool-as-int), whitespace,
    # ordering and alternate encodings even if a caller hashes them afresh.
    require(canonical(snapshot.manifest())==encoded and snapshot.digest()==approved_digest,
            "Noncanonical snapshot manifest.")
    return snapshot


def export(snapshot,parent,approved_digest):
    """Materialize a private source-only snapshot after exact manifest approval.

    Parent must be operator-owned and private. Only a newly created directory is
    written. This is preparation, not a live runtime or workflow checkpoint.
    """
    validate_snapshot(snapshot)
    require(approved_digest==snapshot.digest(),"Exact snapshot manifest approval required.")
    parent=Path(parent)
    st=parent.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077,
            "Export parent must be a private operator-owned directory.")
    folder=Path(tempfile.mkdtemp(prefix="repo-",dir=parent))
    try:
        source=folder/"source"
        source.mkdir(mode=0o700)
        for entry in snapshot.entries:
            dest=source/entry.path
            dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(entry.data)
            dest.chmod(0o700 if entry.mode=="100755" else 0o600)
        manifest=snapshot.manifest()
        (folder/"manifest.json").write_bytes(canonical(manifest)+b"\n")
        (folder/"manifest.json").chmod(0o600)
        # Keep commit metadata outside the source-only worker input.
        (folder/"commit.object").write_bytes(snapshot.commit_object)
        (folder/"commit.object").chmod(0o600)
        return {"status":"EXPORTED","directory":str(folder),"source":str(source),
                "manifest_sha256":approved_digest,"files":manifest["files"],"bytes":manifest["bytes"],
                "commit":snapshot.commit,"tree":snapshot.tree,"project_modified":False}
    except BaseException:
        # New private directory only; never remove the source repository.
        import shutil
        shutil.rmtree(folder)
        raise
