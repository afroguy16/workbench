"""The queue status endpoint is authenticated and never returns prompts."""

import json
from pathlib import Path
import tempfile
import unittest

from ovue.config import Config
from ovue.delivery.antigravity_queue import AntigravityQueue
from ovue.http import make_handler


class MessageStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = str(Path(self.temp.name) / "queue.sqlite3")
        config = Config("127.0.0.1", 0, "test-secret", "", "", "", "", "", "", queue_path=path)
        self.queue = AntigravityQueue(config)
        self.message_id = self.queue.enqueue("recipient", "private prompt", "2026-01-02T03:04:05.000Z")
        handler_type = make_handler(config, self.queue)
        self.handler = handler_type.__new__(handler_type)
        self.responses = []
        self.handler._send = lambda code, body: self.responses.append((code, body))

    def request(self, path, headers):
        self.responses.clear()
        self.handler.path = path
        self.handler.headers = headers
        self.handler.do_GET()
        return self.responses[0]

    def test_requires_authentication_and_returns_only_safe_metadata(self):
        path = "/messages/" + self.message_id
        self.assertEqual(self.request(path, {})[0], 401)
        code, body = self.request(path, {"X-Ovue-Secret": "test-secret"})
        self.assertEqual(code, 200)
        self.assertEqual(body["state"], "pending")
        self.assertEqual(body["id"], self.message_id)
        self.assertNotIn("prompt", body)
        self.assertNotIn("private prompt", json.dumps(body))

    def test_unknown_and_malformed_ids_are_not_found(self):
        auth = {"Authorization": "Bearer test-secret"}
        for path in ("/messages/not-a-uuid", "/messages/00000000-0000-0000-0000-000000000000"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path, auth)[0], 404)
