"""Revision-bound private context retrieval and offline native prompt hints.

No cache of model memory, automatic source disclosure or permissions.
A retained observation is local evidence of exact bytes, not proof that the
model has those bytes in context. All reads resolve against the current
verified immutable snapshot; a change of revision requires explicit approval.
"""
import json
import re
from types import MappingProxyType

import sofie_git_snapshot as snap
from runtime.context_selection import approved_inventory,plan,HintBudget,require
from runtime.repository_policy import RepositoryPolicy

SAFE_PATH=re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
MAX_PROMPT_BYTES=16384

class RevisionContext:
    def __init__(self,snapshot,approved_digest,policy,task,targets,mandatory,budget):
        _,entries=approved_inventory(snapshot,approved_digest,policy)
        self._snapshot=snapshot
        self._digest=approved_digest
        # Detach from caller-owned policy; do not permit mutable external scope.
        self._policy=RepositoryPolicy(sorted(policy.files),sorted(policy.writable),sorted(policy.commands))
        self._task=task
        self._targets=tuple(targets)
        self._mandatory=tuple(mandatory)
        self._budget=budget
        self._hint=plan(snapshot,approved_digest,self._policy,task,self._targets,self._mandatory,budget)
        self._inventory=MappingProxyType({p:(snap.sha(e.data),e.mode,len(e.data)) for p,e in entries.items()})
        self._entries=MappingProxyType(dict(entries))
        self._observed={}
    def hint(self):
        # A caller cannot mutate the internal plan.
        return json.loads(json.dumps(self._hint))
    def read(self,path,expected_sha256):
        require(type(path) is str and path in self._inventory,"retrieval outside approved scope")
        data=self._entries[path].data
        actual=snap.sha(data)
        require(actual==expected_sha256==self._inventory[path][0],"stale retrieval evidence")
        self._observed[path]=actual
        return data
    def observation(self):
        return {"manifest_sha256":self._digest,"locally_read":len(self._observed),
                "model_context_retention":"UNPROVEN","provider_token_savings":None}
    def advance(self,snapshot,approved_digest,policy):
        """Create a new revision session; the previous session is unchanged."""
        require(isinstance(policy,RepositoryPolicy),"explicit read policy required")
        require((policy.files,policy.writable,policy.commands)==
                (self._policy.files,self._policy.writable,self._policy.commands),
                "scope change requires new context session")
        newer=RevisionContext(snapshot,approved_digest,policy,self._task,self._targets,self._mandatory,self._budget)
        changed={p for p,v in self._inventory.items() if newer._inventory[p]!=v}
        for p,digest in self._observed.items():
            if p not in changed:
                newer._observed[p]=digest
        return newer,{"schema":"context-revision-transition/v1","previous_manifest_sha256":self._digest,
                      "manifest_sha256":newer._digest,"changed_files":len(changed),
                      "reused_local_observations":len(newer._observed),
                      "invalidated_local_observations":len(self._observed)-len(newer._observed),
                      "selection_recomputed":True,"model_context_retention":"UNPROVEN",
                      "provider_token_savings":None}
    def native_prompt(self):
        """Only bounded retrieval hints, no source injection or policy changes."""
        status=self._hint["status"]
        require(status in ("SELECTED_HINT","VERBATIM_SCOPE_FALLBACK","NEEDS_EXPANSION"),
                "context planning blocked")
        paths=[r["path"] for r in self._hint["selected"]]
        prompt=self._task
        applied=False
        if status=="SELECTED_HINT" and paths and all(SAFE_PATH.fullmatch(p) for p in paths):
            suffix=("\n\nSOFIE offline retrieval hint (advisory only; no change to instructions or permissions). "
                    "Use native read on relevant files first: "+json.dumps(paths,ensure_ascii=True,separators=(",",":"))+
                    ". Other approved files remain retrievable using native tools. "
                    "Do not assume the list is complete; inspect additional approved evidence as needed.")
            if len((prompt+suffix).encode())<=MAX_PROMPT_BYTES:
                prompt+=suffix;applied=True
        return prompt,{"schema":"native-context-hint/v1","manifest_sha256":self._digest,
                       "scope_sha256":self._hint["scope_sha256"],"task_sha256":self._hint["task_sha256"],
                       "status":status,"hint_applied":applied,"hint_files":len(paths) if applied else 0,
                       "original_prompt_bytes":len(self._task.encode()),"prompt_bytes":len(prompt.encode()),
                       "prompt_sha256":snap.sha(prompt.encode()),"permission_change":False,
                       "native_read_required":True,"model_inference":False,"provider_token_savings":None}
