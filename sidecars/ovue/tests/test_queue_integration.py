"""Run the queue through HTTP with a local fake language server and agentapi."""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from ovue.config import Config
from ovue.delivery.antigravity_queue import AntigravityQueue
from ovue.http import _Server, make_handler
from ovue.http import server as http_server


class QueueIntegrationTests(unittest.TestCase):
    def test_busy_message_waits_then_reaches_agentapi_once(self):
        state = {"value": "RUN_STATE_RUNNING"}
        class LanguageServer(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.dumps({"conversation": {"state": {"runState": state["value"]}}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            roster = root / "roster.json"
            roster.write_text(json.dumps({"agents": [{"name": "Legacy", "conversation_id": "legacy-id"}]}))
            binary = root / "agentapi"
            record = root / "record"
            binary.write_text("#!" + sys.executable + "\nimport json, os, sys\n"
                              "with open(os.environ['FAKE_RECORD'], 'a') as f:\n"
                              "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n")
            binary.chmod(0o700)
            with ThreadingHTTPServer(("127.0.0.1", 0), LanguageServer) as language:
                language_thread = threading.Thread(target=language.serve_forever, daemon=True)
                language_thread.start()
                config = Config("127.0.0.1", 0, "test", str(roster), str(root / "roles"),
                                str(root / "projects"), directory, f"127.0.0.1:{language.server_port}",
                                "test-csrf", queue_path=str(root / "queue.sqlite3"))
                try:
                    with patch.dict(os.environ, {"PATH": str(root) + os.pathsep + os.environ.get("PATH", ""),
                                                 "FAKE_RECORD": str(record)}):
                        with AntigravityQueue(config) as queue:
                            with _Server(("127.0.0.1", 0), make_handler(config, queue)) as server:
                                thread = threading.Thread(target=server.serve_forever, daemon=True)
                                thread.start()
                                try:
                                    def request(method, path, body=None):
                                        connection = http.client.HTTPConnection(
                                            "127.0.0.1", server.server_port, timeout=5)
                                        try:
                                            connection.request(method, path, body, {
                                                "X-Ovue-Secret": "test", "Content-Type": "application/json"})
                                            response = connection.getresponse()
                                            return response.status, json.load(response)
                                        finally:
                                            connection.close()

                                    code, response = request("POST", "/ovue", json.dumps({
                                        "message": {"to": "@Legacy", "prompt": "hello"}}))
                                    self.assertEqual(code, 200)
                                    entry = response["results"][0]
                                    self.assertEqual(entry["delivery_state"], "queued")
                                    code, pending = request("GET", entry["message_url"])
                                    self.assertEqual((code, pending["state"]), (200, "pending"))
                                    self.assertFalse(record.exists())
                                    state["value"] = "RUN_STATE_IDLE"
                                    queue.wake.set()
                                    deadline = time.monotonic() + 6
                                    while time.monotonic() < deadline:
                                        _, status = request("GET", entry["message_url"])
                                        if status["state"] == "delivered":
                                            break
                                        time.sleep(0.05)
                                    self.assertEqual(status["state"], "delivered")
                                    calls = [json.loads(line) for line in record.read_text().splitlines()]
                                    self.assertEqual(len(calls), 1)
                                    self.assertEqual(calls[0][:3], ["send-message", "legacy-id", "--"])
                                    self.assertIn("Sent: " + status["sent_at"], calls[0][3])
                                    self.assertNotIn("prompt", status)
                                finally:
                                    server.shutdown()
                                    thread.join(timeout=5)
                finally:
                    language.shutdown()
                    language_thread.join(timeout=5)

    def test_serve_wires_queue_and_schedules(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            roster = root / "roster.json"
            roster.write_text(json.dumps({"agents": [{"name": "Legacy", "conversation_id": "legacy-id"}]}))
            queue_dir = root / "queue"
            queue_dir.mkdir(mode=0o700)
            config = Config(
                "127.0.0.1", 0, "test", str(roster), "", "", "", "", "",
                schedules_path=str(root / "schedules.json"),
                queue_path=str(queue_dir / "queue.sqlite3"),
            )
            started = threading.Event()
            holder = {}

            class _CapturedServer(_Server):
                def __init__(self, addr, handler_cls):
                    super().__init__(addr, handler_cls)
                    holder["server"] = self
                    started.set()

            with patch.object(http_server, "_Server", _CapturedServer):
                thread = threading.Thread(target=http_server.serve, args=(config,), daemon=True)
                thread.start()
                self.assertTrue(started.wait(timeout=5))
                server = holder["server"]
                try:
                    def request(method, path, body=None):
                        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        try:
                            conn.request(method, path, body, {
                                "X-Ovue-Secret": "test", "Content-Type": "application/json",
                            })
                            resp = conn.getresponse()
                            return resp.status, json.load(resp)
                        finally:
                            conn.close()

                    code, delivery = request("POST", "/ovue", json.dumps({
                        "message": {"to": "@Legacy", "prompt": "hello"},
                    }))
                    self.assertEqual(code, 200)
                    msg_url = delivery["results"][0]["message_url"]
                    code, msg_status = request("GET", msg_url)
                    self.assertEqual((code, msg_status["state"]), (200, "pending"))

                    code, created = request("POST", "/schedules", json.dumps({
                        "target": "@Legacy",
                        "prompt": "tick",
                        "interval_seconds": 60,
                    }))
                    self.assertEqual(code, 201)
                    self.assertTrue(created["ok"])
                    code, listed = request("GET", "/schedules")
                    self.assertEqual(code, 200)
                    self.assertEqual(len(listed["schedules"]), 1)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
