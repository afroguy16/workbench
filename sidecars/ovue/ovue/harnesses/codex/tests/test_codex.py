import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from ovue.harnesses.codex import adapter as codex
from ovue.harnesses.codex import process as codex_process

SESSION = "12345678-1234-7123-8123-123456789abc"

FAKE = r'''
import json, os, sys, time
mode = os.environ.get("FAKE_MODE", "")
if sys.argv[1] == "queue":
    with open(os.environ["FAKE_RECORD"], "a") as out:
        out.write(json.dumps({"method": "queue", "argv": sys.argv[1:], "cwd": os.getcwd()}) + "\n")
    if mode == "queue-timeout":
        time.sleep(5)
    if mode == "queue-warning":
        print("Queued message test")
        print("Warning: message was queued, but could not resume thread", file=sys.stderr)
    elif mode == "queue-fail":
        print("failed", file=sys.stderr)
        sys.exit(1)
    elif mode == "queue-unknown":
        print("unexpected output")
    else:
        print("Queued message test")
    sys.exit(0)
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
    thread = {"id": params.get("threadId"), "cwd": os.getcwd(), "status": {"type": "notLoaded"}}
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
        if mode == "unknown-status":
            thread["status"]["type"] = "unknown"
        result = {"thread": thread}
    else:
        result = {}
    print(json.dumps({"id": request["id"], "result": result}), flush=True)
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

    def calls(self):
        return [json.loads(line) for line in self.record.read_text().splitlines()]

    def test_exact_session_and_workspace_are_queued(self):
        result = self.send()
        self.assertTrue(result.ok, result.error)
        calls = self.calls()
        self.assertEqual([x["method"] for x in calls],
                         ["initialize", "initialized", "thread/read", "queue"])
        self.assertTrue(all(x["cwd"] == str(self.root) for x in calls))
        self.assertEqual(calls[-1]["argv"], [
            "queue", "--thread", SESSION, "--message=private prompt", "--resume"])
        self.assertEqual(calls[2]["params"], {"threadId": SESSION, "includeTurns": False})

    def test_active_thread_can_be_queued(self):
        result = self.send("active")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.calls()[-1]["method"], "queue")

    def test_rejects_wrong_session_workspace_or_unavailable_status_before_queue(self):
        for mode, error in [
            ("missing", "thread/read"), ("wrong-id", "different session"),
            ("wrong-cwd", "workspace does not match"), ("unknown-status", "status is unavailable"),
        ]:
            with self.subTest(mode=mode):
                self.record.unlink(missing_ok=True)
                result = self.send(mode)
                self.assertFalse(result.ok)
                self.assertIn(error, result.error)
                self.assertNotIn("queue", [x["method"] for x in self.calls()])

    def test_queue_warning_and_unknown_output_are_not_success(self):
        for mode, error in [
            ("queue-warning", "queued the message"),
            ("queue-fail", "uncertain"),
            ("queue-unknown", "uncertain"),
        ]:
            with self.subTest(mode=mode):
                self.record.unlink(missing_ok=True)
                result = self.send(mode)
                self.assertFalse(result.ok)
                self.assertIn(error, result.error)
                self.assertEqual([x["method"] for x in self.calls()].count("queue"), 1)
                self.assertNotIn("private prompt", result.error)

    def test_invalid_inputs_and_missing_executable(self):
        self.assertFalse(codex.send_message("last", str(self.root), "hi").ok)
        self.assertFalse(codex.send_message(SESSION, ".", "hi").ok)
        self.assertFalse(codex.send_message(SESSION, "/does-not-exist", "hi").ok)
        self.assertIn("Could not start", codex.send_message(
            SESSION, str(self.root), "hi", "/does-not-exist").error)

    def test_timeout_does_not_leave_a_live_delivery_or_retry(self):
        result = self.send("queue-timeout", timeout=0.3)
        self.assertFalse(result.ok)
        self.assertTrue("timed out" in result.error or "uncertain" in result.error)
        for _ in range(100):
            if SESSION not in codex_process.active_sessions():
                break
            time.sleep(0.01)
        self.assertNotIn(SESSION, codex_process.active_sessions())
        self.assertLessEqual([x["method"] for x in self.calls()].count("queue"), 1)

    def test_duplicate_in_flight_is_rejected(self):
        with patch.dict(os.environ, {"FAKE_MODE": "timeout"}):
            thread = threading.Thread(target=lambda: codex.send_message(
                SESSION, str(self.root), "hi", str(self.binary), timeout=0.3))
            thread.start()
            for _ in range(100):
                if SESSION in codex_process.active_sessions():
                    break
                time.sleep(0.005)
            result = codex.send_message(SESSION, str(self.root), "hi", str(self.binary))
            self.assertIn("active delivery", result.error)
            thread.join(5)
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
