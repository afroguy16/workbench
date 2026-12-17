"""Exercise the HTTP service through routing with both harnesses mocked."""

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import ANY, Mock, patch

from ovue.config import Config
from ovue.harnesses.result import Delivery
from ovue.http import _Server, make_handler


class HttpDeliveryTests(unittest.TestCase):
    def test_authenticated_mixed_route_preserves_labels_and_excludes_sender(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            roster = root / "roster.json"
            roles = root / "roles.json"
            roster.write_text(json.dumps({"agents": [
                {"name": "Sender", "conversation_id": "sender", "role_id": "role-dev"},
                {"name": "Legacy", "conversation_id": "legacy", "role_id": "role-dev"},
                {"name": "Codex", "conversation_id": "codex-id", "role_id": "role-dev",
                 "harness": "codex", "workspace_path": directory},
            ]}), encoding="utf-8")
            roles.write_text(json.dumps({"roles": [{"id": "role-dev", "name": "dev"}]}), encoding="utf-8")
            config = Config("127.0.0.1", 0, "test", str(roster), str(roles),
                            str(root / "projects"), directory, "", "")
            queue = Mock()
            queue.enqueue.return_value = "12345678-1234-7123-8123-123456789abc"
            with _Server(("127.0.0.1", 0), make_handler(config, queue)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with patch("ovue.harnesses.codex.adapter.send_message",
                               return_value=Delivery(True)) as codex:
                        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        try:
                            connection.request("POST", "/ovue", json.dumps({
                                "message": {"from": "@Sender", "to": {"roles": ["@dev"]},
                                            "prompt": "review"}
                            }), {"Content-Type": "application/json", "X-Ovue-Secret": "test"})
                            response = connection.getresponse()
                            body = json.load(response)
                        finally:
                            connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(body["sent"], 2)
                    recipient, prompt, sent_at = queue.enqueue.call_args.args
                    self.assertEqual(recipient, "legacy")
                    self.assertEqual(prompt, f"From: @Sender (Dev)\nTo: @Dev\nExcept: sender @Sender\nSent: {sent_at}\n\nreview")
                    codex.assert_called_once_with("codex-id", directory, prompt, executable="codex")
                    self.assertEqual(body["results"][0]["message_url"], "/messages/" + queue.enqueue.return_value)

                finally:
                    server.shutdown()
                    thread.join(timeout=5)
                    self.assertFalse(thread.is_alive())
