import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue.harnesses.result import Delivery
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.messaging.models import Message
from ovue.registry.identity import registered_agent, target_harness
from ovue.registry.store import load_registry
from ovue.messaging.models import Route

SID = "12345678-1234-7123-8123-123456789abc"


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roster = root / "roster.json"
        self.agents = [
            {"name": "Legacy", "conversation_id": "old-1", "role_id": "role-dev", "project_id": "p"},
            {"name": "Codex", "session_id": SID, "harness": "codex",
             "workspace_path": str(root), "role_id": "role-dev", "project_id": "p"},
        ]
        self.roster.write_text(json.dumps({"agents": self.agents}))
        (root / "roles").write_text(json.dumps({"roles": [{"id": "role-dev", "name": "dev"}]}))
        self.config = Config("127.0.0.1", 0, "test", str(self.roster),
                             str(root / "roles"), str(root), str(root), "", "")

    def tearDown(self):
        self.tmp.cleanup()

    def test_mixed_routing_preserves_legacy_and_selects_codex_session(self):
        registry = load_registry(self.config)
        self.assertEqual(registry.agent_handles["codex"], SID)
        with patch("ovue.delivery.dispatch.conversations.exists", return_value=True) as exists, \
             patch("ovue.delivery.dispatch.agentapi.send_message", return_value=Delivery(True)) as ag, \
             patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(True)) as cx:
            status, body = deliver(Message("hi", Route(roles=("role-dev",))), registry, self.config)
        self.assertEqual((status, body["sent"]), (200, 2))
        exists.assert_called_once_with("old-1", self.config)
        ag.assert_called_once_with("old-1", "To: @Dev\n\nhi")
        cx.assert_called_once_with(SID, self.agents[1]["workspace_path"], "To: @Dev\n\nhi", executable="codex")

    def test_codex_success_reports_queued_state(self):
        registry = load_registry(self.config)
        with patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(True, SID)):
            status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 200)
        self.assertEqual(body["results"][0]["delivery_state"], "queued")

    def test_failures_are_reported_without_falling_back(self):
        registry = load_registry(self.config)
        with patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(False, SID, "rejected")), \
             patch("ovue.delivery.dispatch.agentapi.send_message") as ag:
            status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 502)
        self.assertEqual(body["results"][0]["error"], "rejected")
        ag.assert_not_called()

    def test_unknown_harness_and_ambiguous_sessions_fail(self):
        self.agents[1]["harness"] = "unknown"
        self.roster.write_text(json.dumps({"agents": self.agents}))
        registry = load_registry(self.config)
        status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 502)
        self.assertIn("Unsupported", body["results"][0]["error"])
        self.agents.append({"name": "Duplicate", "conversation_id": SID})
        self.roster.write_text(json.dumps({"agents": self.agents}))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            registered_agent(load_registry(self.config), SID)

    def test_conflicting_session_fields_fail(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            target_harness({"conversation_id": "a", "session_id": "b"})

    def test_unlisted_legacy_id_still_checks_existence(self):
        with patch("ovue.delivery.dispatch.conversations.exists", return_value=False) as exists:
            status, body = deliver(Message("hi", Route(conversations=("missing",))),
                                   load_registry(self.config), self.config)
        self.assertEqual(status, 502)
        self.assertIn("not found", body["results"][0]["error"])
        exists.assert_called_once_with("missing", self.config)


if __name__ == "__main__":
    unittest.main()
