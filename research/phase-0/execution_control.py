"""Experimental execution control; independent of frozen baseline worker.

No live endpoint or credentials in this module. The caller supplies a transport.
"""
from collections import Counter
import json
import threading
import time

COUNTERS = ("prompt_tokens", "completion_tokens", "total_tokens")
FINISH = {"stop", "length", "tool_calls", "function_call", "content_filter"}
TOOLS = {"read", "edit", "write", "glob", "grep", "shell"}
OUTCOMES = {"accepted", "response_rejected", "transport_error"}


def unknown_usage():
    return dict.fromkeys(COUNTERS)


def usage_from(value):
    if not isinstance(value, dict):
        return unknown_usage()
    return {k: value[k] if type(value.get(k)) is int and value[k] >= 0 else None
            for k in COUNTERS}


def response_metadata(raw, stream, model, limit=2_000_000):
    """Read only bounded, sanitized metadata, never log messages or arguments.

    Counters are observations, not billing or tokenizer measurements. If
    identity or JSON framing is invalid, do not attribute usage to this model.
    """
    empty = {"identity_matches": False, "usage": unknown_usage(),
             "finish_reasons": [], "tool_names": [], "unknown_tool_names": 0}
    if not raw or len(raw) > limit:
        return empty
    try:
        if stream:
            items = []
            for line in raw.splitlines():
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                if data:
                    items.append(json.loads(data))
        else:
            items = [json.loads(raw)]
        if not all(isinstance(item, dict) for item in items):
            return empty
        aliases = [item["model"] for item in items if isinstance(item.get("model"), str)]
        if not aliases or any(alias != model for alias in aliases):
            return empty
        usage = unknown_usage()
        reasons = set()
        names = {}
        for item in items:
            if isinstance(item.get("usage"), dict):
                latest = usage_from(item["usage"])
                # Last reported usage object is authoritative; no invented sums.
                usage = latest
            for choice in item.get("choices") or []:
                if choice.get("finish_reason") is not None:
                    reason = choice["finish_reason"]
                    reasons.add(reason if isinstance(reason, str) and reason in FINISH else "other")
                msg = choice.get("delta" if stream else "message") or {}
                for pos, call in enumerate(msg.get("tool_calls") or []):
                    index = call.get("index", pos)
                    if type(index) is not int or not 0 <= index < 8:
                        continue
                    name = (call.get("function") or {}).get("name") or ""
                    if isinstance(name, str):
                        key = (choice.get("index", 0), index)
                        names[key] = (names.get(key, "") + name)[:128]
        return {"identity_matches": True, "usage": usage,
                "finish_reasons": sorted(reasons),
                "tool_names": sorted(name for name in names.values() if name in TOOLS),
                "unknown_tool_names": sum(name not in TOOLS for name in names.values())}
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return empty


class Controller:
    """Atomic request reservations; terminal event on first over-budget attempt.

    A reservation counts even if transport or validation fails. In-flight
    requests can finish after stop; no new reservation is admitted. A supervisor,
    not an HTTP retry status, must act on stop_requested.
    """
    def __init__(self, max_requests, clock=time.monotonic):
        if type(max_requests) is not int or not 1 <= max_requests <= 1000:
            raise ValueError("invalid request budget")
        self.max_requests = max_requests
        self.clock = clock
        self.started = clock()
        self.lock = threading.Lock()
        self.stop_requested = threading.Event()
        self.stop_reason = None
        self.denied = 0
        self.reservations = {}
        self.receipts = {}

    def reserve(self):
        with self.lock:
            if self.stop_requested.is_set() or len(self.reservations) >= self.max_requests:
                self.denied += 1
                if self.stop_reason is None:
                    self.stop_reason = "REQUEST_BUDGET_EXHAUSTED"
                    self.stop_requested.set()
                return None
            index = len(self.reservations) + 1
            self.reservations[index] = self.clock()
            return index

    def finish(self, index, outcome, metadata=None, reason=None, http_status=None):
        if outcome not in OUTCOMES:
            raise ValueError("invalid outcome")
        with self.lock:
            if index not in self.reservations or index in self.receipts:
                raise ValueError("invalid or duplicate settlement")
            meta = metadata or {}
            # Callers pass only response_metadata output and fixed reason labels.
            self.receipts[index] = {
                "request": index, "outcome": outcome,
                "usage": usage_from(meta.get("usage")),
                "finish_reasons": list(meta.get("finish_reasons", [])),
                "tool_names": list(meta.get("tool_names", [])),
                "unknown_tool_names": meta.get("unknown_tool_names", 0),
                "identity_matches": meta.get("identity_matches", False),
                "reason": reason, "http_status": http_status,
                "elapsed_ms": round((self.clock() - self.reservations[index]) * 1000, 2),
            }

    def snapshot(self):
        with self.lock:
            rows = [dict(self.receipts[i]) for i in sorted(self.receipts)]
            attempts = len(self.reservations)
            known, complete, missing = {}, {}, {}
            for field in COUNTERS:
                values = [r["usage"][field] for r in rows if r["usage"][field] is not None]
                known[field] = sum(values)
                missing[field] = attempts - len(values)
                complete[field] = sum(values) if attempts and not missing[field] else None
            return {
                "max_requests": self.max_requests,
                "attempts": attempts, "settled": len(rows),
                "in_flight": attempts - len(rows),
                "accepted": sum(r["outcome"] == "accepted" for r in rows),
                "response_rejected": sum(r["outcome"] == "response_rejected" for r in rows),
                "transport_errors": sum(r["outcome"] == "transport_error" for r in rows),
                "denied": self.denied,
                "stop_reason": self.stop_reason,
                "known_usage": known, "complete_usage": complete,
                "missing_usage": missing,
                "request_elapsed_sum_ms": round(sum(r["elapsed_ms"] for r in rows), 2),
                "elapsed_ms": round((self.clock() - self.started) * 1000, 2),
                "requests": rows,
            }


def execution_and_correctness(execution_status, official_verdict=None):
    """Independent axes: successful execution never implies resolved code."""
    allowed = {"COMPLETED", "BUDGET_STOPPED", "TIMED_OUT", "FAILED", "UNKNOWN"}
    if execution_status not in allowed:
        raise ValueError("invalid execution status")
    if official_verdict not in (None, "RESOLVED", "UNRESOLVED", "UNKNOWN"):
        raise ValueError("invalid official verdict")
    return {"execution_status": execution_status,
            "correctness_status": official_verdict or "UNKNOWN"}
