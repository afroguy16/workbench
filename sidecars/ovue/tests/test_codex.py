import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from ovue import codex

SESSION = "12345678-1234-7123-8123-123456789abc"
OTHER = "12345678-1234-7123-8123-123456789def"

FAKE = r'''
import json, os, sys, time
mode = os.environ.get("FAKE_MODE", "")
for line in sys.stdin:
    request = json.loads(line)
    method = request.get("method")
    with open(os.environ["FAKE_RECORD"], "a") as out:
        out.write(json.dumps({"method": method, "params": request.get("params"),
                              "cwd": os.getcwd(), "argv": sys.argv[1:]}) + "\n")
    if method == "initialized":
        continue
    if mode == "timeout":
        time.sleep(5)
    params = request.get("params") or {}
    sid = params.get("threadId")
    thread = {"id": sid, "cwd": os.getcwd(), "status": {"type": "notLoaded"}}
    if method == "thread/read":
        if mode == "missing":
            print(json.dumps({"id": request["id"], "error": {"code": -1}}), flush=True)
            continue
        if mode == "wrong-id":
            thread["id"] = "wrong"
        if mode == "wrong-cwd":
            thread["cwd"] = "/"
        if mode == "active":
            thread["status"]["type"] = "active"
        result = {"thread": thread}
    elif method == "thread/resume":
        if mode == "writer-conflict":
            print(json.dumps({"id": request["id"], "error": {"code": -32600,
                "message": "thread " + str(sid) + " already has an active writer"}}), flush=True)
            continue
        if mode == "wrong-resume":
            thread["id"] = "wrong"
        result = {"thread": thread, "cwd": os.getcwd()}
    elif method == "turn/start":
        if mode == "reject":
            print(json.dumps({"id": request["id"], "error": {"code": -1}}), flush=True)
            continue
        result = {"turn": {"id": "turn-1"}}
    else:
        result = {}
    print(json.dumps({"id": request["id"], "result": result}), flush=True)
    if method == "turn/start":
        print(json.dumps({"method": "turn/completed", "params": {
            "threadId": sid, "turn": {"id": "turn-1", "status": "completed"}}}), flush=True)
'''


class CodexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.binary = self.root / "fake-codex"
        self.binary.write_text("#!" + sys.executable + "\n" + FAKE, encoding="utf-8")
        self.binary.chmod(0o700)
        self.record = self.root / "record"
        self.env = patch.dict(os.environ, {"FAKE_RECORD": str(self.record), "FAKE_MODE": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def send(self, mode="", **kwargs):
        with patch.dict(os.environ, {"FAKE_MODE": mode}):
            return codex.send_message(SESSION, str(self.root), "private prompt",
                                      str(self.binary), **kwargs)

    def test_explicit_session_and_workspace_are_used(self):
        result = self.send()
        self.assertTrue(result.ok, result.error)
        for _ in range(100):
            if SESSION not in codex._active:
                break
            time.sleep(0.01)
        calls = [json.loads(line) for line in self.record.read_text().splitlines()]
        self.assertEqual([x["method"] for x in calls],
                         ["initialize", "initialized", "thread/read", "thread/resume", "turn/start"])
        self.assertTrue(all(x["cwd"] == str(self.root) for x in calls))
        self.assertTrue(all(x["argv"] == ["app-server"] for x in calls))
        self.assertEqual(calls[-1]["params"], {
            "threadId": SESSION, "cwd": str(self.root),
            "input": [{"type": "text", "text": "private prompt"}],
        })

    def test_rejects_wrong_session_workspace_active_or_failed_rpc(self):
        for mode, error in [
            ("missing", "thread/read"), ("wrong-id", "different session"),
            ("wrong-cwd", "workspace does not match"), ("active", "already active"),
            ("wrong-resume", "different session or workspace"), ("reject", "turn/start"),
        ]:
            with self.subTest(mode=mode):
                result = self.send(mode)
                self.assertFalse(result.ok)
                self.assertIn(error, result.error)

    def test_invalid_inputs_and_missing_executable(self):
        self.assertFalse(codex.send_message("last", str(self.root), "hi").ok)
        self.assertFalse(codex.send_message(SESSION, ".", "hi").ok)
        self.assertFalse(codex.send_message(SESSION, "/does-not-exist", "hi").ok)
        self.assertIn("Could not start", codex.send_message(
            SESSION, str(self.root), "hi", "/does-not-exist").error)

    def test_writer_conflict_is_actionable_and_does_not_start_a_turn(self):
        result = self.send("writer-conflict")
        self.assertFalse(result.ok)
        self.assertIn("open in another client", result.error)
        self.assertNotIn(SESSION, result.error)
        calls = [json.loads(line)["method"] for line in self.record.read_text().splitlines()]
        self.assertNotIn("turn/start", calls)

    def test_timeout_does_not_leave_a_live_delivery(self):
        result = self.send("timeout", timeout=0.1)
        self.assertFalse(result.ok)
        self.assertIn("timed out", result.error)
        for _ in range(100):
            if SESSION not in codex._active:
                break
            time.sleep(0.01)
        self.assertNotIn(SESSION, codex._active)

    def test_duplicate_in_flight_is_rejected(self):
        with patch.dict(os.environ, {"FAKE_MODE": "timeout"}):
            import threading
            thread = threading.Thread(target=lambda: codex.send_message(
                SESSION, str(self.root), "hi", str(self.binary), timeout=0.3))
            thread.start()
            for _ in range(100):
                if SESSION in codex._active:
                    break
                time.sleep(0.005)
            result = codex.send_message(SESSION, str(self.root), "hi", str(self.binary))
            self.assertIn("active delivery", result.error)
            thread.join(5)
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
