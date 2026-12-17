"""Offline repository context planning over a verified committed snapshot.

This is a deterministic retrieval hint, not a permission grant, semantic
dependency proof, model context limit, or automatic disclosure. Keep the full
approved inventory available for native retrieval. No filesystem writes.
"""
import ast
from pathlib import PurePosixPath
import re
import sys
from dataclasses import dataclass

import sofie_git_snapshot as snap
from runtime.repository_policy import RepositoryPolicy

MAX_INDEX_FILES=512
MAX_INDEX_BYTES=8*1024*1024
MAX_PARSE_FILE=256*1024
MAX_TASK_BYTES=16384
MAX_HINT_BYTES=131072
MAX_HINT_FILES=128
POLICY_NAMES={"AGENTS.md","CLAUDE.md","README.md","CONTRIBUTING.md",
              "requirements.md","design.md","tasks.md","verification.md",
              "pyproject.toml","setup.cfg","setup.py"}

def require(ok,message):
    if not ok: raise ValueError(message)

def words(s):
    return set(re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,63}",s.lower()))

@dataclass(frozen=True)
class HintBudget:
    source_bytes:int
    files:int
    def __post_init__(self):
        require(type(self.source_bytes) is int and 1<=self.source_bytes<=MAX_HINT_BYTES
                and type(self.files) is int and 1<=self.files<=MAX_HINT_FILES,"hint budget")

def module_name(path):
    parts=path.split("/")
    if len(parts)>1 and parts[0]=="src": parts=parts[1:]
    if not parts[-1].endswith(".py"): return None
    parts[-1]=parts[-1][:-3]
    if parts[-1]=="__init__": parts.pop()
    return ".".join(parts) if parts and all(p.isidentifier() for p in parts) else None

def parse_source(entry):
    if len(entry.data)>MAX_PARSE_FILE:
        return None
    try:
        data=entry.data.decode("utf-8")
        if "\0" in data: return None
        return ast.parse(data)
    except (UnicodeError,SyntaxError,ValueError,RecursionError):
        return None

def symbols(tree):
    if tree is None: return set()
    return {n.name.lower() for n in ast.walk(tree)
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}

def imports(path,tree):
    """Python root/src-layout static hints; not an import resolver."""
    if tree is None: return [],{"SOURCE_UNPARSED"}
    module=module_name(path)
    package=(module or "").split(".")
    if not path.endswith("/__init__.py"): package=package[:-1]
    names=[];issues=set()
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):
            names.extend((a.name,False) for a in node.names)
        elif isinstance(node,ast.ImportFrom):
            if node.level:
                if not module or node.level>len(package):
                    issues.add("RELATIVE_IMPORT_UNRESOLVED");continue
                root=package[:len(package)-node.level+1]
                base=".".join(root+([node.module] if node.module else []))
            else: base=node.module or ""
            if not base:
                issues.add("RELATIVE_IMPORT_UNRESOLVED");continue
            names.append((base,False))
            # from pkg import name may refer to a module or an exported symbol.
            names.extend((base+"."+a.name,True) for a in node.names if a.name!="*")
            if any(a.name=="*" for a in node.names): issues.add("STAR_IMPORT")
        elif isinstance(node,ast.Call):
            fn=node.func
            if ((isinstance(fn,ast.Name) and fn.id in {"__import__","exec","eval","import_module"})
                or (isinstance(fn,ast.Attribute) and fn.attr in {"import_module","exec_module","load_module"})):
                issues.add("DYNAMIC_IMPORT_OR_EXEC")
    return names,issues

def approved_inventory(snapshot,approved_digest,policy):
    snap.validate_snapshot(snapshot)
    require(snapshot.digest()==approved_digest,"snapshot approval mismatch")
    require(isinstance(policy,RepositoryPolicy),"existing repository read policy required")
    all_entries={e.path:e for e in snapshot.entries}
    require(policy.files<=all_entries.keys(),"policy inventory differs from committed snapshot")
    return all_entries,{p:all_entries[p] for p in sorted(policy.files)}

def plan(snapshot,approved_digest,policy,task,targets,mandatory,budget):
    all_entries,entries=approved_inventory(snapshot,approved_digest,policy)
    require(isinstance(budget,HintBudget),"explicit byte budget required")
    require(type(task) is str and 0<len(task.encode())<=MAX_TASK_BYTES,"task bound")
    require(type(targets) in (list,tuple) and bool(targets)
            and type(mandatory) in (list,tuple),"explicit task and mandatory files")
    require(all(type(p) is str and p in entries for p in (*targets,*mandatory)),"unapproved context path")
    require(set(targets)<=policy.writable,"task targets outside write scope")
    required=set(targets)|set(mandatory)|{p for p in entries if PurePosixPath(p).name in POLICY_NAMES}
    reasons={p:{"TARGET" if p in targets else "MANDATORY"} for p in required}
    issues=set()
    # Index path metadata for the entire committed tree, but parse content
    # only inside the approved scope. Outside-scope dependencies block.
    index={}
    for p in all_entries:
        name=module_name(p)
        if name: index.setdefault(name,set()).add(p)
    parsed={}
    scanned=0
    for p,e in entries.items():
        if not p.endswith(".py"): continue
        if len(parsed)>=MAX_INDEX_FILES or scanned+len(e.data)>MAX_INDEX_BYTES:
            issues.add("INDEX_BOUND");break
        scanned+=len(e.data);parsed[p]=parse_source(e)
    todo=sorted(required);done=set();outside=False
    while todo:
        p=todo.pop()
        if p in done: continue
        done.add(p)
        if not p.endswith(".py"):
            if p in targets: issues.add("UNSUPPORTED_TARGET_LANGUAGE")
            continue
        names,flags=imports(p,parsed.get(p));issues.update(flags)
        for name,optional in names:
            # Include local package initializers and any exact module.
            prefixes=name.split(".")
            exact=index.get(name,set())
            matches=set(exact)
            for i in range(1,len(prefixes)):
                matches.update(q for q in index.get(".".join(prefixes[:i]),set()) if q.endswith("/__init__.py"))
            if not exact and not optional and prefixes[0] not in sys.stdlib_module_names:
                issues.add("IMPORT_UNRESOLVED")
            if len(exact)>1: issues.add("IMPORT_AMBIGUOUS")
            if matches-entries.keys():
                outside=True;issues.add("DEPENDENCY_OUTSIDE_SCOPE")
            for q in matches & entries.keys():
                reasons.setdefault(q,set()).add("STATIC_IMPORT")
                if q not in required: required.add(q);todo.append(q)
    def fits(paths):
        return len(paths)<=budget.files and sum(len(entries[p].data) for p in paths)<=budget.source_bytes
    selected=set()
    if outside:
        status="BLOCKED_SCOPE"
    elif not fits(required):
        status="BLOCKED_REQUIRED_BUDGET";issues.add("REQUIRED_CONTENT_EXCEEDS_HINT_BUDGET")
    elif issues:
        if fits(entries): selected=set(entries);status="VERBATIM_SCOPE_FALLBACK"
        else: status="NEEDS_EXPANSION"
    else:
        selected=set(required)
        query=words(task)|set().union(*(words(p) for p in targets))
        ranked=[]
        for p in entries.keys()-required:
            path_hits=len(words(p)&query)
            symbol_hits=len(symbols(parsed.get(p))&query)
            score=3*path_hits+5*symbol_hits
            if score: ranked.append((-score,p,path_hits,symbol_hits))
        for _,p,path_hits,symbol_hits in sorted(ranked):
            if fits(selected|{p}):
                selected.add(p)
                reasons[p]=set()
                if path_hits: reasons[p].add("PATH_MATCH")
                if symbol_hits: reasons[p].add("SYMBOL_MATCH")
        status="SELECTED_HINT"
    rows=[{"path":p,"sha256":snap.sha(entries[p].data),"bytes":len(entries[p].data),
           "reasons":sorted(reasons.get(p,{"FALLBACK"}))} for p in sorted(selected)]
    return {"schema":"repository-context-hint/v1","status":status,"manifest_sha256":approved_digest,
        "scope_sha256":snap.sha(snap.canonical({"read":sorted(policy.files),"write":sorted(policy.writable)})),
        "task_sha256":snap.sha(task.encode()),"required_files":sorted(required),
        "selected":rows,"deferred_files":sorted(entries.keys()-selected),
        "approved_files":len(entries),"approved_source_bytes":sum(len(e.data) for e in entries.values()),
        "selected_source_bytes":sum(x["bytes"] for x in rows),"issues":sorted(issues),
        "hint_budget":{"source_bytes":budget.source_bytes,"files":budget.files},
        "provider_token_savings":None,"model_inference":False,"disclosure_authorized":False,
        "permission_change":False,"dependency_completeness":"UNPROVEN"}

def retrieve(snapshot,approved_digest,policy,path,expected_sha256):
    """A fresh local scoped read, including deferred files. No plan grants access."""
    _,entries=approved_inventory(snapshot,approved_digest,policy)
    require(type(path) is str and path in entries,"retrieval outside approved scope")
    entry=entries[path]
    require(snap.sha(entry.data)==expected_sha256,"stale retrieval evidence")
    return entry.data
