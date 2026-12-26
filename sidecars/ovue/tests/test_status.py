import json
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue import antigravity_remote
from ovue.config import Config
from ovue.http import make_handler

SID = "12345678-1234-7123-8123-123456789abc"
REMOTE_SID = "44444444-4444-4444-8444-444444444444"


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.inbox_dir = str(root / "inbox")
        self.roster = root / "roster.json"
        self.roster.write_text(json.dumps({"agents": [
            {"name": "Codex", "conversation_id": SID, "harness": "codex"},
            {"name": "Cloud", "conversation_id": REMOTE_SID, "harness": "antigravity-remote"},
            {"name": "Legacy", "conversation_id": "legacy"},
        ]}))
        config = Config("127.0.0.1", 0, "test", str(self.roster),
                        str(root / "roles"), str(root), str(root), "", "",
                        inbox_dir=self.inbox_dir)
        self.handler = make_handler(config).__new__(make_handler(config))
        self.handler._authorized = lambda: True
        self.responses = []
        self.handler._send = lambda status, body: self.responses.append((status, body))

    def tearDown(self):
        self.tmp.cleanup()

    def test_codex_status_is_explicitly_unsupported_without_legacy_lookup(self):
        with patch("ovue.harnesses.antigravity.conversations.status") as legacy:
            self.handler._get_status(SID)
        legacy.assert_not_called()
        status, body = self.responses[0]
        self.assertEqual(status, 501)
        self.assertFalse(body["status_supported"])
        self.assertIsNone(body["run_state"])
        self.assertIsNone(body["latest_reply"])

    def test_antigravity_remote_status_is_explicitly_unsupported_with_pending_count(self):
        with patch("ovue.delivery.status.conversations.status") as legacy:
            self.handler._get_status(REMOTE_SID)
            antigravity_remote.send_message(REMOTE_SID, "queued prompt", self.inbox_dir)
            self.handler._get_status(REMOTE_SID)
        legacy.assert_not_called()
        status0, body0 = self.responses[0]
        self.assertEqual(status0, 501)
        self.assertEqual(body0["harness"], "antigravity-remote")
        self.assertFalse(body0["status_supported"])
        self.assertIsNone(body0["run_state"])
        self.assertIsNone(body0["latest_reply"])
        self.assertEqual(body0["pending_inbox_count"], 0)
        status1, body1 = self.responses[1]
        self.assertEqual(status1, 501)
        self.assertEqual(body1["pending_inbox_count"], 1)

    def test_legacy_status_still_uses_conversation_service(self):
        with patch("ovue.harnesses.antigravity.conversations.status", return_value={"ok": True}) as legacy:
            self.handler._get_status("legacy")
        legacy.assert_called_once()
        self.assertEqual(self.responses, [(200, {"ok": True})])

    def test_invalid_roster_fails_closed(self):
        self.roster.write_text("{bad")
        with patch("ovue.harnesses.antigravity.conversations.status") as legacy:
            self.handler._get_status(SID)
        legacy.assert_not_called()
        self.assertEqual(self.responses[0][0], 503)

    def test_missing_roster_blocks_routing_but_allows_legacy_new_conversation(self):
        self.roster.unlink()
        self.handler.path = "/ovue"
        for body, expected in [(b'{"message":{"to":"@codex","prompt":"hi"}}', 503),
                               (b'{"message":{"prompt":"hi"}}', 200)]:
            self.responses.clear()
            self.handler.headers = {"Content-Length": str(len(body)), "Content-Type": "application/json"}
            self.handler.rfile = BytesIO(body)
            with patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
                self.handler.do_POST()
            self.assertEqual(self.responses[0][0], expected)
            self.assertEqual(deliver.called, expected == 200)


if __name__ == "__main__":
    unittest.main()
