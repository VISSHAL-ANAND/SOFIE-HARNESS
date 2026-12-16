"""EC-03: conservative experimental projection of duplicate read results.

Original SDK history remains untouched. This is not a semantic compressor.
"""
import copy
import hashlib
import json
import re

ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
READ_HEADER = re.compile(r"Read file [^\r\n]+, lines? [0-9]+(?:-[0-9]+)?(?: \([^\r\n]*\))?\n")
MIN_BYTES = 512


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def text_content(message):
    value = message.get("content")
    if isinstance(value, str):
        return value
    if (isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict)
            and set(value[0]) == {"type", "text"} and value[0]["type"] == "text"
            and isinstance(value[0]["text"], str)):
        return value[0]["text"]
    return None


def replace_text(message, text):
    if isinstance(message["content"], str):
        message["content"] = text
    else:
        message["content"] = [{"type": "text", "text": text}]


def reference(call_id, text):
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return ("[SOFIE duplicate read result: identical to earlier tool result "
            + call_id + "; SHA-256 " + digest
            + ". Use the earlier full result. No new content.]")


def project(body):
    """Only identical, large, plain-text native read outputs in one read epoch.

    No semantic rewriting, no truncation, no removal of message or call IDs.
    Exact arguments and output must match. Non-read tools, user/developer/system
    messages and ambiguous tool relationships reset the deduplication epoch.
    A read output must have the pinned native successful file-page header.
    """
    original = encoded(body)
    output = copy.deepcopy(body)
    messages = output.get("messages")
    count = 0
    if not isinstance(messages, list):
        return output, {"before_bytes": len(original), "after_bytes": len(original), "duplicates": 0, "saved_bytes": 0}
    anchors = {}
    calls = {}
    used = set()
    valid = True
    for msg in messages:
        if not isinstance(msg, dict):
            valid = False
            break
        role = msg.get("role")
        if role in ("system", "developer", "user"):
            anchors.clear()
        elif role == "assistant":
            if set(calls) != used:
                valid = False
                break
            items = msg.get("tool_calls") or []
            if not isinstance(items, list):
                valid = False
                break
            if not items:
                continue
            batch = []
            for item in items:
                if not isinstance(item, dict):
                    valid = False
                    break
                ident = item.get("id")
                fn = item.get("function")
                if not isinstance(ident, str) or not ID.fullmatch(ident) or ident in calls or not isinstance(fn, dict):
                    valid = False
                    break
                name, args = fn.get("name"), fn.get("arguments")
                batch.append((ident, name, args))
            if not valid or len({x[0] for x in batch}) != len(batch):
                valid = False
                break
            read_only = all(name == "read" and isinstance(args, str) for _, name, args in batch)
            if not read_only:
                anchors.clear()
                # A mixed batch can execute concurrently: never compress it.
            for ident, name, args in batch:
                calls[ident] = (name, args, read_only)
        elif role == "tool":
            ident = msg.get("tool_call_id")
            if not isinstance(ident, str) or ident not in calls or ident in used:
                valid = False
                break
            used.add(ident)
            name, args, eligible = calls[ident]
            text = text_content(msg)
            if not eligible or name != "read" or not isinstance(text, str):
                anchors.clear()
                continue
            if not READ_HEADER.match(text) or len(text.encode("utf-8")) < MIN_BYTES:
                # Errors, directories, media and small results remain verbatim.
                anchors.clear()
                continue
            key = (args, text)
            if key not in anchors:
                anchors[key] = ident
                continue
            ref = reference(anchors[key], text)
            if len(encoded(ref)) < len(encoded(text)):
                replace_text(msg, ref)
                count += 1
        else:
            valid = False
            break
    if not valid or set(calls) != used:
        output = copy.deepcopy(body)
        count = 0
    after = len(encoded(output))
    if after > len(original):
        raise RuntimeError("projection expanded request")
    return output, {"before_bytes": len(original), "after_bytes": after,
                    "duplicates": count, "saved_bytes": len(original) - after}
