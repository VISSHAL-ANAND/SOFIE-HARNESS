"""Offline product builder tests; no Docker or API invocation."""
import io
import base64
import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from urllib.request import Request

import sofie_runtime as runtime


def archive(name, data, link=False):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tf:
        member = tarfile.TarInfo(name)
        if link:
            member.type = tarfile.SYMTYPE
            member.linkname = "/etc/passwd"
            tf.addfile(member)
        else:
            member.size = len(data)
            tf.addfile(member, io.BytesIO(data))
    return output.getvalue()


class RuntimeTests(unittest.TestCase):
    def test_file_scope(self):
        self.assertEqual(runtime.approved_files(["app.py", "test_app.py"]), ["app.py", "test_app.py"])
        for files in ([], ["../app.py"], ["/app.py"], ["app.py", "app.py"], [".env"], ["key.txt"]):
            with self.assertRaises(ValueError):
                runtime.approved_files(files)

    def test_regular_candidate(self):
        self.assertEqual(runtime.output_file(archive("app.py", b"x = 1\n"), "app.py"), b"x = 1\n")

    def test_archive_escape_and_links(self):
        for raw in (archive("../app.py", b"x"), archive("app.py", b"", True),
                    archive("app.py", b"\0"), archive("app.py", b"x" * 8193)):
            with self.assertRaises(ValueError):
                runtime.output_file(raw, "app.py")

    def envelope(self, name="app.py", payload=b"x = 1\n"):
        return {"kind": "sofie_candidate_export_v1", "files": [{
            "name": name, "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
            "base64": base64.b64encode(payload).decode("ascii")}]}

    def test_candidate_envelope(self):
        row = self.envelope()
        self.assertEqual(runtime.decode_candidates([row], ["app.py"]), {"app.py": b"x = 1\n"})
        empty = self.envelope(payload=b"")
        self.assertEqual(runtime.decode_candidates([empty], ["app.py"]), {"app.py": b""})

    def test_candidate_envelope_rejects_tampering(self):
        cases = [[], [self.envelope(), self.envelope()], [self.envelope("../app.py")],
                 [self.envelope(payload=b"\0")], [self.envelope(payload=b"x" * 8193)],
                 [self.envelope(payload=b"\xff")]]
        for key, value in (("sha256", "0" * 64), ("size", True), ("base64", "not valid!")):
            row = self.envelope()
            row["files"][0][key] = value
            cases.append([row])
        for rows in cases:
            with self.assertRaises(ValueError):
                runtime.decode_candidates(rows, ["app.py"])
        row = self.envelope()
        row["files"].append(row["files"][0].copy())
        with self.assertRaises(ValueError):
            runtime.decode_candidates([row], ["app.py", "test_app.py"])

    def test_worker_export_wrapper_compiles(self):
        compile(runtime.BOOT, "<worker-bootstrap>", "exec")
        self.assertIn("os.O_NOFOLLOW", runtime.BOOT)
        self.assertIn("stat.S_ISREG", runtime.BOOT)
        self.assertIn("meta.st_nlink != 1", runtime.BOOT)
        self.assertIn("if result.returncode != 0:", runtime.BOOT)

    def test_mock_native_sequence(self):
        fixture = runtime.Mock("sofie-code-0", "app.py")
        messages = [{"role": "user", "content": "fixture"}]
        for step in range(4):
            request = Request("https://llm.karunya.edu/v1/chat/completions", json.dumps({
                "model": "sofie-code-0", "messages": messages, "stream": True}).encode())
            with fixture.open(request) as response:
                raw = response.read()
            self.assertTrue(runtime.transport.response_identity(raw, True, "sofie-code-0"))
            self.assertEqual(runtime.protocol.validate_response(raw, True, Path(runtime.WORKSPACE), ["app.py"]),
                             int(step < 3))
            messages += [{"role": "assistant", "content": ""}, {"role": "tool", "content": runtime.MARKER}]
        self.assertEqual(fixture.step, 4)

    def test_live_gate_requires_matching_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / ".sofie" / "builds"
            state.mkdir(parents=True, mode=0o700)
            self.assertFalse(runtime.mock_qualified(root, "session", ["app.py"]))
            run = state / "run"
            run.mkdir()
            row = {"session_id": "session", "mode": "MOCK", "status": "MOCK_PASS",
                   "image": runtime.IMAGE, "files": ["app.py"], "container_removed": True,
                   "source_hashes": runtime.source_identity(), "actual_upstream_attempts": 0}
            (run / "receipt.json").write_text(json.dumps(row))
            self.assertTrue(runtime.mock_qualified(root, "session", ["app.py"]))
            self.assertFalse(runtime.mock_qualified(root, "other", ["app.py"]))
            self.assertFalse(runtime.mock_qualified(root, "session", ["test_app.py"]))

    def test_scoped_read_and_mutation_in_stream_and_nonstream(self):
        names=["src/core.py","src/helper.py"]
        writes=["src/core.py"]
        for path in ("src/helper.py","./src/helper.py",runtime.WORKSPACE+"/src/helper.py"):
            for tool in ("read","write","edit"):
                args={"path":path}
                if tool=="write":
                    args["content"]="x"
                elif tool=="edit":
                    args.update(oldString="x",newString="y")
                fn={"name":tool,"arguments":json.dumps(args)}
                item={"id":"call1","function":fn}
                nonstream=json.dumps({"choices":[{"message":{"tool_calls":[item]}}]}).encode()
                a,b=fn["arguments"][:5],fn["arguments"][5:]
                chunks=[{"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call1",
                         "function":{"name":tool,"arguments":a}}]}}]},
                        {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":b}}]}}]}]
                stream=b"".join(b"data: "+json.dumps(c).encode()+b"\n\n" for c in chunks)+b"data: [DONE]\n\n"
                for payload,mode in ((nonstream,False),(stream,True)):
                    if tool=="read":
                        self.assertEqual(runtime.validate_scoped_response(payload,mode,names,writes),1)
                    else:
                        with self.assertRaises(ValueError):
                            runtime.validate_scoped_response(payload,mode,names,writes)

    def test_export_rechecks_read_only_bytes_and_aggregate(self):
        names=["app.py","helper.py"]
        before={"app.py":"a","helper.py":"b"}
        runtime.assert_preserved({"app.py":b"c","helper.py":b"b"},before,names,["app.py"])
        with self.assertRaises(ValueError):
            runtime.assert_preserved({"app.py":b"c","helper.py":b"d"},before,names,["app.py"])
        with self.assertRaises(ValueError):
            runtime.write_scope(names,["other.py"])
        many=["f"+str(i)+".py" for i in range(9)]
        with self.assertRaises(ValueError):
            runtime.assert_preserved({f:b"x"*8192 for f in many},{f:"" for f in many},many,many)

    def test_mock_qualification_distinguishes_write_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            state=root/".sofie"/"builds"
            state.mkdir(parents=True,mode=0o700)
            run=state/"run"
            run.mkdir()
            names=["app.py","helper.py"]
            row={"session_id":"session","mode":"MOCK","status":"MOCK_PASS","image":runtime.IMAGE,
                 "files":names,"write_files":["app.py"],"container_removed":True,
                 "source_hashes":runtime.source_identity(),"actual_upstream_attempts":0}
            (run/"receipt.json").write_text(json.dumps(row))
            self.assertTrue(runtime.mock_qualified(root,"session",names,["app.py"]))
            self.assertFalse(runtime.mock_qualified(root,"session",names,["helper.py"]))
            self.assertFalse(runtime.mock_qualified(root,"session",names))

    def test_relay_rejects_unapproved_path(self):
        raw = json.dumps({"choices": [{"message": {"tool_calls": [{"id": "x",
            "function": {"name": "write", "arguments": json.dumps({"path": "../app.py", "content": "x"})}}]}}]}).encode()
        with self.assertRaises(ValueError):
            runtime.protocol.validate_response(raw, False, Path(runtime.WORKSPACE), ["app.py"])


if __name__ == "__main__":
    unittest.main()
