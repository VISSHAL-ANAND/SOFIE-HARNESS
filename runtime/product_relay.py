"""Product SOFIE relay with bounded admission, stage diagnostics and stop control.

Reuse the frozen Phase 0 protocol guard and execution controller; never modify
their source or relax tool/path validation. No raw response, argument or key logs.
"""
import json
import socketserver
import ssl
import threading
import time
from runtime.resource_limits import ResourceLimits
from runtime import context_audit
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPSHandler, ProxyHandler

import coding_pilot as protocol
import execution_control as ec
import context_projection as projection
import live_sdk_relay as baseline
from qualify_sofie import BASE, NoRedirect

OUTPUT_CAP = 4096
TRANSPORT_TIMEOUT = 90
MAX_CONSECUTIVE_FAILURES = 2


def prepare(raw, model, context_mode="verbatim"):
    body = protocol.prepare(raw, model)
    original = json.loads(raw)
    requested = original.get("max_tokens", original.get("max_completion_tokens", OUTPUT_CAP))
    body["max_tokens"] = min(requested, OUTPUT_CAP) if type(requested) is int and requested > 0 else OUTPUT_CAP
    return body


def project_request(body, mode):
    if mode == "audited":
        return context_audit.project(body,projection)
    if mode == "compact":
        return projection.project(body)
    if mode != "verbatim":
        raise ValueError("unknown context policy")
    size = len(projection.encoded(body))
    return body, {"before_bytes": size, "after_bytes": size, "duplicates": 0, "saved_bytes": 0}


def inspect_response(raw, stream, model, validator):
    """Return sanitized metadata and fixed rejection label (or None).

    Frame JSON and assembled tool-argument JSON are separate stages. Never
    repair a malformed tool call or execute an incomplete response.
    """
    metadata = ec.response_metadata(raw, stream, model)
    if not raw or len(raw) > baseline.MAX_RESPONSE:
        return metadata, "RESPONSE_SIZE"
    try:
        if stream:
            items = []
            done = False
            for line in raw.splitlines():
                if not line.startswith(b"data:"):
                    continue
                value = line[5:].strip()
                if value == b"[DONE]":
                    done = True
                    break
                if value:
                    items.append(json.loads(value))
            if not done:
                return metadata, "SSE_MISSING_DONE"
        else:
            items = [json.loads(raw)]
    except (ValueError, UnicodeError):
        return metadata, "SSE_FRAME_JSON" if stream else "RESPONSE_JSON"
    if not items or any(not isinstance(item, dict) for item in items):
        return metadata, "RESPONSE_SHAPE"
    if not metadata["identity_matches"]:
        return metadata, "MODEL_IDENTITY"
    try:
        validator(raw, stream)
    except json.JSONDecodeError:
        return metadata, "TOOL_ARGUMENT_JSON"
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return metadata, "TOOL_PROTOCOL_OR_POLICY"
    if "length" in metadata["finish_reasons"]:
        return metadata, "OUTPUT_LIMIT"
    if "content_filter" in metadata["finish_reasons"]:
        return metadata, "CONTENT_FILTER"
    return metadata, None


class ProductController(ec.Controller):
    """Phase 0 EC-01 reservation/settlement plus product failure circuit."""
    def __init__(self, max_requests, *, serial=False, limits=None, clock=time.monotonic):
        if limits is not None and (not isinstance(limits,ResourceLimits) or not serial):
            raise ValueError("resource profile requires serial admission")
        super().__init__(max_requests,clock=clock)
        self.limits=limits
        self.tool_slots=0
        self.released_responses=set()
        self.consecutive_failures = 0
        self.lock = threading.RLock()
        self.sealed = False
        self.serial = serial

    def reserve(self):
        with self.lock:
            if self.sealed:
                return None
            if self.limits is not None:
                code=self.resource_stop()
                if code is None and len(self.reservations)>=self.limits.model_steps:
                    code="MODEL_STEP_BUDGET_EXHAUSTED"
                if code is not None:
                    self.denied+=1
                    self.stop_resource(code)
                    return None
            if self.serial and len(self.reservations)!=len(self.receipts):
                self.denied+=1
                self.stop_reason="CONCURRENT_REQUEST_DENIED"
                self.stop_requested.set()
                return None
            return super().reserve()

    def resource_stop(self):
        if self.limits is not None and (self.clock()-self.started)*1000>=self.limits.elapsed_ms:
            return "RESOURCE_DEADLINE"
        return None

    def stop_resource(self,code):
        # Caller owns controller lock; preserve any earlier stop reason.
        if self.stop_reason is None: self.stop_reason=code
        self.stop_requested.set()

    def poll_resource_deadline(self):
        with self.lock:
            code=self.resource_stop()
            if code is not None: self.stop_resource(code)
            return code is not None

    def transport_timeout(self,maximum):
        with self.lock:
            if self.limits is None: return maximum
            remaining=self.limits.elapsed_ms/1000-(self.clock()-self.started)
            if remaining<=0:
                self.stop_resource("RESOURCE_DEADLINE")
                raise ValueError("resource deadline")
            return min(maximum,remaining)

    def authorize_response(self,index,validated_calls):
        """Charge validated slots at response admission, not tool completion.

        The caller must use the exact count from the existing protocol guard.
        Rejected/uncertain responses never grant additional execution capacity.
        """
        with self.lock:
            if self.limits is None: return None
            code=self.resource_stop()
            if code is None and (self.sealed or self.stop_requested.is_set()):
                code="CONTROLLER_STOPPED"
            if code is None and (index not in self.reservations or index in self.receipts
                    or index in self.released_responses or type(validated_calls) is not int
                    or not 0<=validated_calls<=8):
                code="RESOURCE_RESPONSE_INVALID"
            if code is None and self.tool_slots+validated_calls>self.limits.tool_slots:
                code="TOOL_SLOT_BUDGET_EXHAUSTED"
            if code is not None:
                self.stop_resource(code)
                return code
            self.tool_slots+=validated_calls
            self.released_responses.add(index)
            return None

    def snapshot(self):
        with self.lock:
            result=super().snapshot()
            if self.limits is not None:
                result["resource_profile"]={"limits":self.limits.receipt(),
                    "model_steps_admitted":len(self.reservations),
                    "tool_slots_admitted":self.tool_slots,
                    "response_admissions":len(self.released_responses),
                    "provider_hard_token_limit":"UNQUALIFIED"}
            return result

    def seal(self):
        # Closing a successful worker is not a budget exhaustion or circuit stop.
        # No late handler can reserve after the final accounting boundary.
        with self.lock:
            self.sealed = True

    def settle(self, index, outcome, metadata=None, reason=None, http_status=None):
        with self.lock:
            self.finish(index, outcome, metadata, reason, http_status)
            self.consecutive_failures = 0 if outcome == "accepted" else self.consecutive_failures + 1
            if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES and not self.stop_requested.is_set():
                self.stop_reason = "REPEATED_UPSTREAM_FAILURE"
                self.stop_requested.set()


class Handler(baseline.Handler):
    def answer(self,status,payload,content_type="application/json"):
        # Late settlement may outlive the native worker's socket.
        try:
            token=getattr(self,"shell_token",None)
            if not token:
                return super().answer(status,payload,content_type)
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Connection","close")
            self.send_header("X-Sofie-Shell-Token",token)
            self.end_headers()
            try:
                self.wfile.write(payload)
            except OSError:
                pass
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            self.close_connection=True

    def local_reject(self, status, label):
        self.answer(status, json.dumps({"error":{"message":label}}).encode())

    def do_GET(self):
        self.local_reject(403, "ROUTE_BLOCKED")

    def do_POST(self):
        guard=self.server.shell_guard
        if self.path=="/sofie/shell-completion" and guard is not None:
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=1024 or self.headers.get("Transfer-Encoding"):
                    raise ValueError("completion size")
                raw=self.rfile.read(size)
                if len(raw)!=size:
                    raise ValueError("completion size")
                from runtime.repository_policy import strict_json
                guard.complete(strict_json(raw))
                return self.answer(200,b'{"status":"accepted"}')
            except (ValueError,TypeError,OSError,KeyError):
                guard.stop("SHELL_INVALID_COMPLETION")
                return self.local_reject(403,"SHELL_COMPLETION_REJECTED")
        if guard is not None and not guard.ready():
            guard.stop("SHELL_UNRESOLVED")
            return self.local_reject(403,"SHELL_UNRESOLVED")
        if self.path != baseline.PATH or self.headers.get("Transfer-Encoding"):
            return self.local_reject(403, "ROUTE_BLOCKED")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= baseline.MAX_INPUT:
                raise ValueError("size")
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError("size")
            body = self.server.prepare_request(raw, self.server.model)
            body, context_receipt = project_request(body, self.server.context_mode)
        except (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError):
            with self.server.controller.lock:
                self.server.invalid_requests += 1
            return self.local_reject(400, "REQUEST_INVALID")
        controller = self.server.controller
        index = controller.reserve()
        if index is None:
            return self.local_reject(429, "REQUEST_BUDGET_OR_CIRCUIT_STOP")
        with controller.lock:
            self.server.context_receipts[index] = context_receipt
        metadata = None
        outcome, reason, status = "transport_error", "UPSTREAM_TRANSPORT", None
        try:
            request = Request(BASE + "/chat/completions", json.dumps(body).encode(),
                              {"Authorization":"Bearer "+self.server.key,
                               "Content-Type":"application/json","Accept-Encoding":"identity"})
            with self.server.opener.open(request, timeout=controller.transport_timeout(TRANSPORT_TIMEOUT)) as response:
                status = getattr(response, "status", 200)
                mime = response.headers.get_content_type()
                payload = response.read(baseline.MAX_RESPONSE + 1)
            outcome = "response_rejected"
            validated_calls=None
            def validate_count(raw,stream):
                nonlocal validated_calls
                validated_calls=self.server.validator(raw,stream)
                return validated_calls
            metadata, reason = inspect_response(payload, body["stream"], self.server.model, validate_count)
            if status != 200:
                reason = "UPSTREAM_HTTP"
            elif mime != ("text/event-stream" if body["stream"] else "application/json"):
                reason = "CONTENT_TYPE"
            if reason is None and controller.stop_requested.is_set():
                reason="CONTROLLER_STOPPED"
            if reason is None:
                reason=controller.authorize_response(index,validated_calls)
            if reason is None:
                if guard is not None:
                    self.shell_token=guard.arm(self.server.repository_policy.calls(payload,body["stream"]))
                outcome = "accepted"
        except HTTPError as exc:
            status = exc.code
            exc.close()
            reason = "UPSTREAM_HTTP"
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            reason = "UPSTREAM_TRANSPORT" if outcome == "transport_error" else "RESPONSE_PROTOCOL"
        finally:
            controller.settle(index, outcome, metadata, reason, status)
        # Publish fixed metadata only, including usage for valid framing even
        # when assembled tool arguments were rejected.
        with controller.lock:
            receipt = dict(controller.receipts[index])
        receipt["max_tokens"] = body["max_tokens"]
        receipt["context"] = context_receipt
        print(json.dumps({"relay":"mock" if self.server.mock else "upstream",**receipt}),flush=True)
        if outcome == "accepted":
            return self.answer(200,payload,mime)
        self.local_reject(502,reason)


class Relay(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self,path,model,key,controller,validator,mock_opener=None,context_mode="verbatim",repository_policy=None,shell_guard=None,bounded_repository=False):
        if model not in protocol.MODELS:
            raise ValueError("unapproved model")
        self.model,self.key = model,key
        self.controller,self.validator = controller,validator
        self.prepare_request = prepare
        self.repository_policy=repository_policy
        self.shell_guard=shell_guard
        if shell_guard is not None and (repository_policy is None or shell_guard.controller is not controller):
            raise ValueError("shell guard must bind repository controller")
        if bounded_repository and (repository_policy is None or shell_guard is None or
                                   not controller.serial or controller.max_requests>6):
            raise ValueError("bounded repository relay requires guarded serial budget")
        if controller.limits is not None and mock_opener is None:
            raise ValueError("resource profile is offline-only until qualification")
        if repository_policy is not None:
            if (mock_opener is None and not bounded_repository) or context_mode != "verbatim":
                raise ValueError("repository relay profile is offline-only")
            self.prepare_request = repository_policy.prepare
            self.validator = repository_policy.validate
        if context_mode not in ("verbatim", "compact", "audited"):
            raise ValueError("unsupported context policy")
        if context_mode=="audited" and mock_opener is None:
            raise ValueError("audited context mode is offline-only")
        self.context_mode = context_mode
        self.context_receipts = {}
        self.invalid_requests = 0
        self.mock = mock_opener is not None
        self.opener = mock_opener if self.mock else build_opener(
            ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
        super().__init__(path,Handler)
