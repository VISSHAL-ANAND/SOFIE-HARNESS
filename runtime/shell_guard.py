"""Host-owned shell deadline; completion requires structured SDK event.

Only explicitly approved commands are eligible. This is not an arbitrary
shell sandbox. Deadline starts before the tool response is released.
"""
import json
import secrets
import threading
import time

class ShellGuard:
    def __init__(self,controller):
        self.controller=controller
        self.pending=None
        self.timer=None
        self.admitted=0
        self.completed=0
        self.reason=None
        self.lock=threading.RLock()

    def stop(self,reason):
        with self.lock:
            if self.reason is None:
                self.reason=reason
            if self.timer is not None:
                self.timer.cancel()
            with self.controller.lock:
                if self.controller.stop_reason is None:
                    self.controller.stop_reason=reason
                self.controller.stop_requested.set()

    def expire(self,token):
        with self.lock:
            if self.pending and self.pending[0]==token:
                self.stop("SHELL_DEADLINE")

    def ready(self):
        with self.lock:
            return self.pending is None and self.reason is None and not self.controller.stop_requested.is_set()

    def arm(self,calls):
        shell=[c for c in calls if c["name"]=="shell"]
        with self.lock:
            if not self.ready():
                self.stop("SHELL_OVERLAP")
                raise ValueError("shell unresolved")
            if not shell:
                return None
            if len(shell)!=1:
                self.stop("SHELL_OVERLAP")
                raise ValueError("shell overlap")
            call=shell[0]
            args=json.loads(call["arguments"])
            ms=args["timeout"]
            if type(ms) is not int or not 1<=ms<=30000 or args["background"] is not False:
                self.stop("SHELL_ARGUMENTS")
                raise ValueError("shell arguments")
            token=secrets.token_hex(24)
            self.pending=(token,call["id"],time.monotonic()+ms/1000)
            self.admitted+=1
            self.timer=threading.Timer(ms/1000,self.expire,args=(token,))
            self.timer.daemon=True
            self.timer.start()
            return token

    def complete(self,body):
        with self.lock:
            if not self.pending or self.reason or self.controller.stop_requested.is_set():
                self.stop("SHELL_UNEXPECTED_COMPLETION")
                raise ValueError("unexpected shell completion")
            token,call_id,deadline=self.pending
            if time.monotonic()>=deadline:
                self.stop("SHELL_DEADLINE")
                raise ValueError("shell deadline")
            if (type(body) is not dict or set(body)!={"token","id","status"} or
                    body["token"]!=token or body["id"]!=call_id or body["status"]!="completed"):
                self.stop("SHELL_NOT_COMPLETED")
                raise ValueError("shell completion not established")
            self.timer.cancel()
            self.pending=None
            self.completed+=1

    def assert_clear(self):
        with self.lock:
            if not self.ready() or self.admitted!=self.completed:
                self.stop("SHELL_UNRESOLVED")
                raise ValueError("shell safety evidence incomplete")

    def close(self):
        with self.lock:
            if self.timer is not None:
                self.timer.cancel()

    def snapshot(self):
        with self.lock:
            return {"admitted":self.admitted,"completed":self.completed,
                    "pending":self.pending is not None,"stop_reason":self.reason}
