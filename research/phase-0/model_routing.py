"""EC-05 experimental admission and routing policy. No network or live quota API.

All profile facts must come from an approved inventory. The test runner uses
explicitly synthetic profiles; neither alias is assumed better at engineering.
"""
from dataclasses import dataclass
from threading import Lock

ALIASES = frozenset({"sofie-code-0", "sofie-think-0"})
CAPABILITIES = frozenset({"text", "stream", "tools"})


@dataclass(frozen=True)
class Profile:
    alias: str
    enabled: bool
    available: bool
    capabilities: frozenset
    context_limit: int | None
    remaining_requests: int | None
    evidence_scope: str


@dataclass(frozen=True)
class Task:
    required_capabilities: frozenset
    context_tokens: int
    request_budget: int
    allowed_models: frozenset
    preferred: tuple = ()
    pinned: str | None = None


def positive(value):
    return type(value) is int and value > 0


def valid_task(task):
    if (not isinstance(task, Task) or not positive(task.context_tokens)
            or not positive(task.request_budget)
            or not isinstance(task.required_capabilities, frozenset)
            or not task.required_capabilities or not task.required_capabilities <= CAPABILITIES
            or not isinstance(task.allowed_models, frozenset)
            or not task.allowed_models or not task.allowed_models <= ALIASES
            or not isinstance(task.preferred, tuple)
            or any(not isinstance(a, str) or a not in task.allowed_models for a in task.preferred)
            or len(set(task.preferred)) != len(task.preferred)
            or (task.pinned is not None and task.pinned not in task.allowed_models)):
        raise ValueError("invalid task policy")


def select(task, profiles, scope="fixture"):
    valid_task(task)
    if scope != "fixture":
        raise ValueError("live routing not approved")
    eligible, rejected = [], {}
    seen = set()
    for profile in profiles:
        if not isinstance(profile, Profile) or profile.alias not in ALIASES or profile.alias in seen:
            raise ValueError("invalid or duplicate model profile")
        alias = profile.alias
        seen.add(alias)
        reasons = []
        if alias not in task.allowed_models:
            reasons.append("NOT_ALLOWED")
        if task.pinned is not None and alias != task.pinned:
            reasons.append("PINNED_OTHER_MODEL")
        if profile.evidence_scope != scope:
            reasons.append("EVIDENCE_SCOPE_MISMATCH")
        if profile.enabled is not True or profile.available is not True:
            reasons.append("UNAVAILABLE")
        if (not isinstance(profile.capabilities, frozenset)
                or not task.required_capabilities <= profile.capabilities):
            reasons.append("CAPABILITY_MISSING")
        if not positive(profile.context_limit) or profile.context_limit < task.context_tokens:
            reasons.append("CONTEXT_UNKNOWN_OR_INSUFFICIENT")
        if (type(profile.remaining_requests) is not int
                or profile.remaining_requests < task.request_budget):
            reasons.append("REQUEST_BUDGET_UNKNOWN_OR_INSUFFICIENT")
        if reasons:
            rejected[alias] = reasons
        else:
            eligible.append(profile)
    for alias in sorted(task.allowed_models - seen):
        rejected[alias] = ["PROFILE_MISSING"]
    if not eligible:
        return {"status": "BLOCKED", "selected": None,
                "reason": "PINNED_MODEL_INELIGIBLE" if task.pinned else "NO_ELIGIBLE_MODEL",
                "rejected": rejected}
    order = {alias: i for i, alias in enumerate(task.preferred)}
    chosen = min(eligible, key=lambda p: (order.get(p.alias, len(order)),
                                           -p.remaining_requests, p.alias))
    return {"status": "SELECTED", "selected": chosen.alias,
            "reason": "PINNED_MODEL" if task.pinned else "ELIGIBLE_PREFERENCE_THEN_HEADROOM",
            "rejected": rejected}


class FixtureAllocator:
    """Atomic whole-task reservations over synthetic request allowances.

    Reservations are conservative and never refunded automatically. This is
    NOT a provider quota reservation or distributed production scheduler.
    """
    def __init__(self, profiles):
        self.profiles = tuple(profiles)
        self.lock = Lock()
        self.allocations = {}
        if any(not isinstance(p, Profile) or p.evidence_scope != "fixture" for p in self.profiles):
            raise ValueError("fixture profiles required")
        if len({p.alias for p in self.profiles}) != len(self.profiles):
            raise ValueError("duplicate profiles")

    def admit(self, task_id, task):
        if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
            raise ValueError("invalid task id")
        with self.lock:
            if task_id in self.allocations:
                raise ValueError("duplicate task reservation")
            decision = select(task, self.profiles)
            if decision["status"] == "SELECTED":
                from dataclasses import replace
                alias = decision["selected"]
                self.profiles = tuple(replace(p, remaining_requests=p.remaining_requests - task.request_budget)
                                      if p.alias == alias else p for p in self.profiles)
                self.allocations[task_id] = (alias, task.request_budget)
                decision["reserved_requests"] = task.request_budget
            return decision
