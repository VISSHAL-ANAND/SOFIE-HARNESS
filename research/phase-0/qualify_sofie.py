"""Bounded SOFIE API smoke qualification. No repository or external tools are accessed."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import time
import unittest
import warnings
from urllib.error import HTTPError, URLError
from urllib.request import (Request, build_opener, HTTPSHandler, HTTPRedirectHandler,
                            ProxyHandler)

BASE = "https://llm.karunya.edu/v1"
MODELS = ("sofie-code-0", "sofie-think-0")
TOOL = {"type": "function", "function": {"name": "probe_add",
        "description": "Add two integers in a synthetic test.", "parameters": {
            "type": "object", "properties": {"a": {"type": "integer"},
            "b": {"type": "integer"}}, "required": ["a", "b"],
            "additionalProperties": False}}}
LIMIT = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def exact_call(message):
    try:
        calls = message["tool_calls"]
        if not isinstance(calls, list) or len(calls) != 1:
            return None
        call = calls[0]
        args = json.loads(call["function"]["arguments"])
        if (call.get("type") == "function" and call["function"]["name"] == "probe_add"
                and isinstance(call["id"], str) and call["id"]
                and isinstance(args, dict) and set(args) == {"a", "b"}
                and all(type(args[k]) is int for k in args) and args == {"a": 17, "b": 25}):
            return call
    except (KeyError, TypeError, ValueError):
        pass
    return None


def usage_of(body):
    usage = body.get("usage") or {}
    return {k: usage.get(k) if type(usage.get(k)) is int and usage[k] >= 0 else None
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")}


def parse_stream(lines, start, model):
    text, finish, first, usage, done, identities = [], None, None, usage_of({}), False, []
    size = 0
    for line in lines:
        size += len(line)
        if size > LIMIT or time.monotonic() - start > 90:
            raise TimeoutError("stream limit")
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            done = True
            break
        chunk = json.loads(data)
        if isinstance(chunk.get("model"), str):
            identities.append(chunk["model"] == model)
        if chunk.get("usage"):
            usage = usage_of(chunk)
        for choice in chunk.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or {}
            part = delta.get("content")
            if isinstance(part, str) and part:
                if first is None:
                    first = round((time.monotonic() - start) * 1000, 2)
                text.append(part)
            if choice.get("finish_reason") is not None:
                finish = choice["finish_reason"]
    return "".join(text), {"done_marker": done, "finish_stop": finish == "stop",
        "first_visible_content_ms": first, "usage": usage,
        "response_model_matches": all(identities) if identities else None}


class Client:
    def __init__(self, model, key, max_tokens):
        self.model, self.key, self.max_tokens = model, key, max_tokens
        self.opener = build_opener(ProxyHandler({}), NoRedirect(),
                                   HTTPSHandler(context=ssl.create_default_context()))

    def request(self, messages, *, stream=False, tools=None):
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": self.max_tokens, "stream": stream}
        if tools is not None:
            payload["tools"] = tools
        req = Request(BASE + "/chat/completions", json.dumps(payload).encode(),
                      {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
        start = time.monotonic()
        with self.opener.open(req, timeout=45) as response:
            if stream:
                text, meta = parse_stream(iter(lambda: response.readline(65536), b""), start, self.model)
                value = {"content": text}
            else:
                raw = response.read(LIMIT + 1)
                if len(raw) > LIMIT:
                    raise ValueError("oversize response")
                body = json.loads(raw)
                choice = body["choices"][0]
                value = choice["message"]
                meta = {"finish_stop": choice.get("finish_reason") == "stop",
                        "finish_tool_calls": choice.get("finish_reason") == "tool_calls",
                        "usage": usage_of(body), "response_model_matches":
                        body["model"] == self.model if isinstance(body.get("model"), str) else None}
        meta["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
        return value, meta


def run(client, record, repeats):
    for repeat in range(1, repeats + 1):
        def probe(name, messages, check, **kw):
            started = time.monotonic()
            try:
                message, meta = client.request(messages, **kw)
                passed = bool(check(message, meta)) and meta["response_model_matches"] is not False
                record({"case": name, "repeat": repeat, "status": "PASS" if passed else "FAIL", **meta})
                return message if passed else None
            except HTTPError as exc:
                code = exc.code
                exc.close()
                record({"case": name, "repeat": repeat, "status": "UNKNOWN", "http_status": code,
                        "elapsed_ms": round((time.monotonic() - started) * 1000, 2)})
                if code in (400, 404, 405, 422):
                    return None
                raise RuntimeError("HTTP request halted") from None
            except (URLError, OSError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
                record({"case": name, "repeat": repeat, "status": "UNKNOWN", "error": "transport_or_protocol",
                        "elapsed_ms": round((time.monotonic() - started) * 1000, 2)})
                raise RuntimeError("request halted") from None
        plain = [{"role": "user", "content": "Reply with exactly SOFIE_READY and nothing else."}]
        is_ready = lambda m, meta: str(m.get("content", "")).strip() == "SOFIE_READY" and meta["finish_stop"]
        if probe("Q01-text", plain, is_ready) is None:
            # Do not spend further requests if basic connectivity/behavior is unverified.
            return False
        probe("Q02-stream", plain, lambda m, meta: is_ready(m, meta) and meta["done_marker"], stream=True)
        task = [{"role": "user", "content": "Call probe_add with a=17 and b=25. After the tool result, reply exactly 42."}]
        message = probe("Q03-tool", task, lambda m, meta: exact_call(m) is not None and meta["finish_tool_calls"], tools=[TOOL])
        if message is not None:
            call = exact_call(message)
            history = task + [{"role": "assistant", "content": message.get("content"), "tool_calls": [call]},
                              {"role": "tool", "tool_call_id": call["id"], "content": "42"}]
            probe("Q04-feedback", history, lambda m, meta: str(m.get("content", "")).strip() == "42" and meta["finish_stop"], tools=[TOOL])
        else:
            record({"case": "Q04-feedback", "repeat": repeat, "status": "UNKNOWN", "reason": "tool prerequisite failed"})
    return True


class Tests(unittest.TestCase):
    def test_tool(self):
        call = {"id": "x", "type": "function", "function": {"name": "probe_add", "arguments": '{"a":17,"b":25}'}}
        self.assertEqual(exact_call({"tool_calls": [call]}), call)
        self.assertIsNone(exact_call({"tool_calls": [call, call]}))
        call["function"]["arguments"] = '{"a":true,"b":25}'
        self.assertIsNone(exact_call({"tool_calls": [call]}))
    def test_stream(self):
        frames = [b'data: {"model":"sofie-code-0","choices":[{"delta":{"content":"SOFIE_"}}]}',
                  b'data: {"choices":[{"delta":{"content":"READY"},"finish_reason":"stop"}]}', b'data: [DONE]']
        value, meta = parse_stream(frames, time.monotonic(), MODELS[0])
        self.assertEqual(value, "SOFIE_READY")
        self.assertTrue(meta["done_marker"] and meta["finish_stop"] and meta["response_model_matches"])
        self.assertIsNotNone(meta["first_visible_content_ms"])
        self.assertFalse(parse_stream(frames[:-1], time.monotonic(), MODELS[0])[1]["done_marker"])
    def test_usage(self):
        self.assertIsNone(usage_of({})["total_tokens"])
        self.assertEqual(usage_of({"usage": {"total_tokens": 0}})["total_tokens"], 0)
        self.assertIsNone(usage_of({"usage": {"total_tokens": True}})["total_tokens"])
    def test_redirect(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--max-tokens", type=int, choices=(256, 512, 1024), default=512)
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
        return 0
    if not args.model:
        parser.error("--model is required for live qualification")
    if not sys.stdin.isatty():
        parser.error("live qualification requires a local interactive terminal")
    print(f"Approved endpoint: {BASE}; selected model: {args.model}; at most {4 * args.repeats} requests, {args.max_tokens} output tokens each.")
    if input("Confirm authorized access and quota for this test [type YES]: ") != "YES":
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("SOFIE API key (hidden): ").strip()
    if not key or any(c in key for c in "\r\n"):
        parser.error("invalid key")
    # New private file outside the project by default; no prompts, headers or raw responses.
    fd, name = tempfile.mkstemp(prefix="sofie-qualification-", suffix=".jsonl", dir=Path.home())
    records = []
    with os.fdopen(fd, "w", encoding="utf-8") as report:
        def record(row):
            report.write(json.dumps(row) + "\n")
            report.flush()
            records.append(row)
            print(json.dumps(row), flush=True)
        record({"kind": "manifest", "model": args.model, "endpoint": BASE, "repeats": args.repeats,
                "max_tokens": args.max_tokens, "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "identity_revision": None, "quantization": None, "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        try:
            completed = run(Client(args.model, key, args.max_tokens), record, args.repeats)
        except (RuntimeError, KeyboardInterrupt):
            completed = False
        finally:
            del key
        cases = [r for r in records if "case" in r]
        ok = completed and len(cases) == 4 * args.repeats and all(r["status"] == "PASS" for r in cases)
        record({"kind": "summary", "status": "PASS" if ok else "INCOMPLETE_OR_FAILED", "planned": 4 * args.repeats,
                "observed_cases": len(cases), "passed": sum(r["status"] == "PASS" for r in cases)})
    print("Private sanitized report:", name)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
